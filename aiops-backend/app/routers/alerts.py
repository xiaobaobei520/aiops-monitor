from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import schemas
from ..auth import apply_group_filter, get_authorized_group_ids, require_permission
from ..database import get_db
from ..models import AlertEvent, AlertRule, BusinessGroup, MetricRecord, NotificationChannel, Server
from ..services.alert_engine import run_heal

router = APIRouter(tags=["alerts"])


def _now():
    return datetime.now(timezone.utc)


def _event_out(ev: AlertEvent, server: Server, group_code: str, latest: MetricRecord | None) -> dict:
    return {
        "id": ev.id,
        "rule_id": ev.rule_id,
        "server_id": ev.server_id,
        "server_hostname": server.hostname if server else "",
        "server_ip": server.ip if server else "",
        "group_code": group_code,
        "title": ev.title,
        "metric": ev.metric,
        "current_value": ev.current_value,
        "threshold": ev.threshold,
        "severity": ev.severity,
        "status": ev.status,
        "start_at": ev.start_at,
        "last_at": ev.last_at,
        "acked_by": ev.acked_by,
        "resolve_reason": ev.resolve_reason,
        "consecutive_count": ev.consecutive_count,
        "ai_diagnosis": ev.ai_diagnosis,
        "heal_logs": ev.heal_logs or [],
        "notify_logs": ev.notify_logs or [],
        "top_processes": (latest.top_processes or []) if latest else [],
        "error_logs": (latest.error_logs or "") if latest else "",
    }


@router.get("/alerts")
async def list_alerts(
    status: str = "",
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """告警事件列表 —— 行级数据权限过滤（按主机归属业务组）"""
    servers = (
        await db.execute(apply_group_filter(select(Server), Server, allowed))
    ).scalars().all()
    id2server = {s.id: s for s in servers}
    query = select(AlertEvent).order_by(AlertEvent.id.desc()).limit(300)
    if status and status != "all":
        query = query.where(AlertEvent.status == status)
    events = (
        await db.execute(query.where(AlertEvent.server_id.in_(list(id2server.keys()) or [-999999])))
    ).scalars().all()

    out = []
    for ev in events:
        server = id2server.get(ev.server_id)
        group_code = ""
        if server:
            g = await db.get(BusinessGroup, server.group_id)
            group_code = g.code if g else ""
        latest = (
            await db.execute(
                select(MetricRecord)
                .where(MetricRecord.server_id == ev.server_id)
                .order_by(MetricRecord.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        out.append(_event_out(ev, server, group_code, latest))
    return out


@router.get("/alerts/rules")
async def list_rules(
    _: object = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    rules = (await db.execute(select(AlertRule).order_by(AlertRule.id))).scalars().all()
    out = []
    for r in rules:
        g = await db.get(BusinessGroup, r.group_id) if r.group_id else None
        out.append({
            "id": r.id, "name": r.name, "metric": r.metric, "op": r.op,
            "threshold": r.threshold, "consecutive": r.consecutive,
            "severity": r.severity, "group_id": r.group_id,
            "group": {"id": g.id, "code": g.code, "name": g.name} if g else None,
            "match_tags": r.match_tags or [], "enabled": r.enabled,
            "heal_command": r.heal_command or "", "heal_description": r.heal_description or "",
        })
    return out


@router.post("/alerts/rules")
async def create_rule(
    body: schemas.AlertRuleCreate,
    _: object = Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    if body.metric not in ("cpu_usage", "mem_usage", "disk_usage"):
        raise HTTPException(status_code=400, detail="metric 必须是 cpu_usage/mem_usage/disk_usage")
    rule = AlertRule(
        name=body.name, metric=body.metric, op=body.op, threshold=body.threshold,
        consecutive=body.consecutive, severity=body.severity, group_id=body.group_id,
        match_tags=body.match_tags, enabled=body.enabled,
        heal_command=body.heal_command, heal_description=body.heal_description,
    )
    db.add(rule)
    await db.flush()
    return {"id": rule.id, "message": "告警规则已创建"}


@router.put("/alerts/rules/{rule_id}")
async def update_rule(
    rule_id: int,
    body: schemas.AlertRuleUpdate,
    _: object = Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    rule = await db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="规则不存在")
    for field in ("name", "metric", "op", "threshold", "consecutive", "severity",
                  "group_id", "match_tags", "heal_command", "heal_description", "enabled"):
        if getattr(body, field) is not None:
            setattr(rule, field, getattr(body, field))
    return {"message": "规则已更新"}


@router.delete("/alerts/rules/{rule_id}")
async def delete_rule(
    rule_id: int,
    _: object = Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    rule = await db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="规则不存在")
    if rule.metric == "offline":
        raise HTTPException(status_code=400, detail="系统内置离线检测规则不可删除")
    await db.delete(rule)
    return {"message": "规则已删除"}


@router.post("/alerts/{event_id}/ack", response_model=schemas.AlertActionResponse)
async def ack_alert(
    event_id: int,
    current_user=Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    """一键认领：firing -> acked，记录认领人"""
    ev = await db.get(AlertEvent, event_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="告警不存在")
    if ev.status == "resolved":
        raise HTTPException(status_code=400, detail="告警已恢复，无需认领")
    ev.status = "acked"
    ev.acked_by = current_user.username
    ev.acked_at = _now()
    await db.flush()
    return {"ok": True, "message": f"已认领（{current_user.username}）"}


@router.post("/alerts/{event_id}/resolve", response_model=schemas.AlertActionResponse)
async def resolve_alert(
    event_id: int,
    current_user=Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    """手动恢复"""
    ev = await db.get(AlertEvent, event_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="告警不存在")
    ev.status = "resolved"
    ev.resolved_at = _now()
    ev.resolve_reason = f"手动恢复（操作人 {current_user.username}）"
    await db.flush()
    return {"ok": True, "message": "告警已手动恢复"}


@router.post("/alerts/{event_id}/heal", response_model=schemas.AlertActionResponse)
async def heal_alert(
    event_id: int,
    current_user=Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    """执行自愈预案：远程/本地执行绑定的自愈命令，记录输出日志"""
    ev = await db.get(AlertEvent, event_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="告警不存在")
    result = await run_heal(db, ev, current_user.username)
    if not result["ok"] and not (result.get("output") or "").startswith("该告警未绑定"):
        ev.status = "acked"
        ev.acked_by = current_user.username
    await db.flush()
    msg = "自愈预案执行成功，告警已恢复" if result["ok"] else f"自愈执行失败: {result['output'][:120]}"
    return {"ok": result["ok"], "message": msg}


@router.post("/alerts/{event_id}/diagnose", response_model=schemas.AlertActionResponse)
async def re_diagnose(
    event_id: int,
    _: object = Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    """手动触发/重新触发 AI 根因诊断"""
    from ..services import ai_diagnosis

    ev = await db.get(AlertEvent, event_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="告警不存在")
    latest = (
        await db.execute(
            select(MetricRecord)
            .where(MetricRecord.server_id == ev.server_id)
            .order_by(MetricRecord.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    result = await ai_diagnosis.diagnose(
        ev.metric, ev.current_value, ev.threshold,
        latest.top_processes if latest else [], latest.error_logs if latest else "",
    )
    ev.ai_diagnosis = result
    await db.flush()
    return {"ok": True, "message": "AI 根因诊断完成", "event": {"ai_diagnosis": result}}


# ---------- 通知渠道 ----------
@router.get("/alerts/notify-channels")
async def list_channels(
    _: object = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    channels = (await db.execute(select(NotificationChannel).order_by(NotificationChannel.id))).scalars().all()
    return [
        {
            "id": c.id, "name": c.name, "channel_type": c.channel_type,
            "webhook_url": c.webhook_url, "enabled": c.enabled,
            "message_template": c.message_template,
        }
        for c in channels
    ]


@router.post("/alerts/notify-channels")
async def create_channel(
    body: schemas.NotificationChannelCreate,
    _: object = Depends(require_permission("alerts:manage")),
    db: AsyncSession = Depends(get_db),
):
    ch = NotificationChannel(
        name=body.name, channel_type=body.channel_type,
        webhook_url=body.webhook_url, enabled=body.enabled,
        message_template=body.message_template or
        "[{{severity}}] {{title}} | 主机 {{hostname}} 当前值 {{value}} 超过阈值 {{threshold}}",
    )
    db.add(ch)
    await db.flush()
    return {"id": ch.id, "message": "通知渠道已创建"}


@router.post("/alerts/notify-channels/test")
async def test_channel(
    body: dict,
    _: object = Depends(require_permission("alerts:manage")),
):
    """测试 Webhook 通知发送"""
    import httpx

    url = body.get("webhook_url", "")
    text = body.get("message", "【AIOps】这是一条测试通知")
    if not url:
        return {"ok": False, "message": "Webhook URL 为空，仅记录不发送"}
    channel_type = body.get("channel_type", "feishu")
    payload = {"msg_type": "text", "content": {"text": text}}
    if channel_type == "dingtalk":
        payload = {"msgtype": "text", "text": {"content": text}}
    elif channel_type == "wecom":
        payload = {"msgtype": "text", "text": {"content": text}}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.post(url, json=payload)
        return {"ok": r.status_code < 300, "message": f"HTTP {r.status_code}: {r.text[:200]}"}
    except Exception as e:
        return {"ok": False, "message": f"发送失败: {e}"}
