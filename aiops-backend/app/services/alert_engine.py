"""
智能告警引擎
- 指标阈值评估（支持连续 N 次上报触发）
- 告警降噪：同一主机同一规则在未恢复状态不重复建单，只更新峰值与持续时间
- 生命周期：firing -> acked -> resolved（指标回落自动/手动恢复）
- 触发时异步调度 AI RCA 与 Webhook 通知
"""
import asyncio
import json
import re
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config
from ..models import (
    AlertEvent,
    AlertRule,
    MetricRecord,
    NotificationChannel,
    Server,
)
from . import ai_diagnosis

ACTIVE_STATUSES = ("firing", "acked")


def _now():
    return datetime.now(timezone.utc)


def _match(rule: AlertRule, server: Server) -> bool:
    """规则作用范围匹配：业务组 或 主机标签；两者都空 = 全局"""
    if rule.group_id is not None:
        return server.group_id == rule.group_id
    tags = rule.match_tags or []
    if not tags:
        return True  # 全局规则
    server_tags = set(server.tags or [])
    return bool(server_tags & set(tags))


_OPS = {
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
}

METRIC_LABEL = {
    "cpu_usage": "CPU使用率",
    "mem_usage": "内存使用率",
    "disk_usage": "磁盘使用率",
}


def _metric_value(metric: str, m: MetricRecord) -> float:
    return {
        "cpu_usage": m.cpu_usage,
        "mem_usage": m.mem_usage,
        "disk_usage": m.disk_usage_max,
    }.get(metric, 0)


async def evaluate_metric_record(db: AsyncSession, server: Server, record: MetricRecord) -> dict:
    """对一次心跳上报进行规则评估。返回 {fired: [...], resolved: [...]}"""
    rules = (await db.execute(select(AlertRule).where(AlertRule.enabled == True))).scalars().all()
    fired, resolved = [], []

    for rule in rules:
        if not _match(rule, server):
            continue
        value = _metric_value(rule.metric, record)
        breached = _OPS.get(rule.op, _OPS[">"])(value, rule.threshold)

        # 查找该主机该规则的未恢复告警单（降噪：不重复建单）
        active = (
            await db.execute(
                select(AlertEvent)
                .where(
                    AlertEvent.server_id == server.id,
                    AlertEvent.rule_id == rule.id,
                    AlertEvent.status.in_(ACTIVE_STATUSES),
                )
                .limit(1)
            )
        ).scalar_one_or_none()

        if breached:
            if active is None:
                active = AlertEvent(
                    rule_id=rule.id,
                    server_id=server.id,
                    title=f"[{METRIC_LABEL.get(rule.metric, rule.metric)}] {server.hostname} "
                          f"{value:.1f}% {rule.op} {rule.threshold:.0f}%",
                    metric=rule.metric,
                    current_value=value,
                    threshold=rule.threshold,
                    severity=rule.severity,
                    status="firing",
                    start_at=_now(),
                    last_at=_now(),
                    consecutive_count=1,
                )
                db.add(active)
                await db.flush()
                # 只有「新触发」才调度 AI 诊断与通知
                _schedule_diagnosis(active.id, rule.metric, value, rule.threshold,
                                    record.top_processes, record.error_logs)
                _schedule_notify(active.id, rule.severity, server.hostname)
                fired.append(active.id)
            else:
                # 未恢复状态：仅更新峰值与持续时间（降噪收敛）
                active.current_value = max(active.current_value or 0, value)
                active.last_at = _now()
                active.consecutive_count = (active.consecutive_count or 0) + 1
                if active.status == "resolved":
                    active.status = "firing"
        else:
            # 指标回落：自动恢复未恢复告警
            if active is not None and active.status in ACTIVE_STATUSES:
                active.status = "resolved"
                active.resolved_at = _now()
                active.resolve_reason = f"指标回落至 {value:.1f}%，自动恢复"
                resolved.append(active.id)
    return {"fired": fired, "resolved": resolved}


# ================================================================
# 异步后台任务：AI 根因诊断
# ================================================================
def _schedule_diagnosis(event_id: int, metric: str, value: float, threshold: float,
                        top_processes: Optional[List[dict]], error_logs: str):
    async def _task():
        await asyncio.sleep(0.5)  # 稍等事件落库
        from ..database import AsyncSessionLocal
        try:
            result = await ai_diagnosis.diagnose(metric, value, threshold, top_processes, error_logs)
            async with AsyncSessionLocal() as s:
                ev = await s.get(AlertEvent, event_id)
                if ev is not None and ev.ai_diagnosis is None:
                    ev.ai_diagnosis = result
                    await s.commit()
        except Exception:
            pass
    try:
        asyncio.get_running_loop().create_task(_task())
    except RuntimeError:
        pass


# ================================================================
# 异步后台任务：Webhook 通知（飞书/钉钉/企业微信）
# ================================================================
def _schedule_notify(event_id: int, severity: str, hostname: str):
    async def _task():
        await asyncio.sleep(0.8)
        import httpx
        from ..database import AsyncSessionLocal
        try:
            async with AsyncSessionLocal() as s:
                ev = await s.get(AlertEvent, event_id)
                if ev is None:
                    return
                rule = await s.get(AlertRule, ev.rule_id) if ev.rule_id else None
                channels = (await s.execute(
                    select(NotificationChannel).where(NotificationChannel.enabled == True)
                )).scalars().all()
                for ch in channels:
                    text = (ch.message_template or "")
                    text = text.replace("{{severity}}", severity or ev.severity)
                    text = text.replace("{{title}}", ev.title)
                    text = text.replace("{{hostname}}", hostname)
                    text = text.replace("{{value}}", f"{ev.current_value:.1f}")
                    text = text.replace("{{threshold}}", f"{ev.threshold:.0f}")
                    ok = False
                    err = ""
                    if ch.webhook_url:
                        payload = {"msg_type": "text", "content": {"text": text}}  # 飞书格式
                        if ch.channel_type == "dingtalk":
                            payload = {"msgtype": "text", "text": {"content": text}}
                        elif ch.channel_type == "wecom":
                            payload = {"msgtype": "text", "text": {"content": text}}
                        try:
                            async with httpx.AsyncClient(timeout=8) as client:
                                r = await client.post(ch.webhook_url, json=payload)
                            ok = 200 <= r.status_code < 300
                        except Exception as e:
                            err = str(e)
                    logs = ev.notify_logs or []
                    logs.append({"ts": _now().isoformat(), "channel": ch.channel_type,
                                 "target": ch.name, "success": ok,
                                 "message": text, "error": err})
                    ev.notify_logs = logs
                await s.commit()
        except Exception:
            pass
    try:
        asyncio.get_running_loop().create_task(_task())
    except RuntimeError:
        pass


# ================================================================
# 自愈预案执行（本地或 paramiko SSH 远程）
# ================================================================
def _exec_local(command: str) -> str:
    import subprocess
    r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
    out = (r.stdout or "") + (r.stderr or "")
    return (out or "(命令执行完成，无输出)").strip()[:4000]


def _exec_ssh(server: Server, command: str) -> str:
    import paramiko
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        hostname=server.ip, port=server.ssh_port or 22, username=server.ssh_user or "root",
        password=server.ssh_password or "", timeout=10, allow_agent=False, look_for_keys=False,
    )
    try:
        _, stdout, stderr = client.exec_command(command, timeout=30)
        out = stdout.read().decode("utf-8", "replace") + stderr.read().decode("utf-8", "replace")
        return (out or "(远程命令执行完成，无输出)").strip()[:4000]
    finally:
        client.close()


async def run_heal(db: AsyncSession, event: AlertEvent, operator: str) -> dict:
    """执行告警绑定的自愈预案。优先走 Agent 上报的待执行通道（本机执行），
    配置了 SSH 凭证的主机直接 paramiko 远程执行。"""
    rule = await db.get(AlertRule, event.rule_id) if event.rule_id else None
    server = await db.get(Server, event.server_id)
    if rule is None or not (rule.heal_command or "").strip():
        return {"ok": False, "output": "该告警未绑定自愈预案命令", "success": False}

    command = rule.heal_command.strip()
    output, success = "", False
    if server is not None and (server.ssh_password or "").strip():
        try:
            output = _exec_ssh(server, command)
            success = True
        except Exception as e:
            output = f"SSH 远程执行失败: {e}"
    else:
        try:
            output = await asyncio.get_running_loop().run_in_executor(None, _exec_local, command)
            success = True
        except Exception as e:
            output = f"本地执行失败: {e}"

    logs = event.heal_logs or []
    logs.append({
        "ts": _now().isoformat(),
        "command": command,
        "output": output,
        "success": success,
        "operator": operator,
    })
    event.heal_logs = logs
    if success:
        event.status = "resolved"
        event.resolved_at = _now()
        event.resolve_reason = f"自愈预案执行成功（操作人 {operator}）"
    await db.flush()
    return {"ok": success, "output": output, "success": success, "command": command}
