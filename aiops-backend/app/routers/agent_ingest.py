"""
Agent 接入路由：注册、心跳指标上报、一键安装脚本下载
心跳处理链路：写指标 -> 更新主机状态 -> 告警引擎评估 -> 离线检测
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, schemas
from ..database import get_db
from ..models import MetricRecord, ProcessSnapshot, Server
from ..services.alert_engine import evaluate_metric_record

router = APIRouter(prefix="/agent", tags=["agent-ingest"])


def _now():
    return datetime.now(timezone.utc)


async def _get_server_by_token(db: AsyncSession, token: str, hostname: str, ip: str) -> Server:
    server = (
        await db.execute(select(Server).where(Server.agent_token == token))
    ).scalar_one_or_none()
    if server is None:
        server = (
            await db.execute(select(Server).where(Server.hostname == hostname))
        ).scalar_one_or_none()
    if server is None:
        # 未找到对应主机：拒绝自动创建（自动注册走 /register 接口）
        server = (
            await db.execute(select(Server).where(Server.ip == ip, Server.hostname == hostname))
        ).scalar_one_or_none()
    return server


@router.post("/register")
async def register(body: schemas.AgentRegisterRequest, db: AsyncSession = Depends(get_db)):
    """Agent 首次携带 Token 启动时自动注册/更新主机记录"""
    from ..models import AgentInstallToken, BusinessGroup

    server = (
        await db.execute(select(Server).where(Server.agent_token == body.token))
    ).scalar_one_or_none()
    created = False
    if server is None:
        # Token 不是主机级 token 时，尝试安装 Token（绑定业务组）自动建机
        install_token = (
            await db.execute(
                select(AgentInstallToken).where(AgentInstallToken.token == body.token)
            )
        ).scalar_one_or_none()
        group_id = install_token.group_id if install_token else None
        if group_id is None:
            from fastapi import HTTPException

            raise HTTPException(status_code=401, detail="无效的注册 Token")
        server = Server(
            hostname=body.hostname,
            ip=body.ip,
            group_id=group_id,
            agent_token=f"ag_{secrets.token_hex(20)}",
            tags=["auto-registered"],
        )
        if install_token:
            install_token.used_by_server_id = None
        db.add(server)
        created = True
    server.ip = body.ip
    server.os_info = body.os_info or server.os_info
    server.cpu_cores = body.cpu_cores or server.cpu_cores
    server.total_mem_mb = body.total_mem_mb or server.total_mem_mb
    server.last_heartbeat_at = _now()
    server.status = "online"
    await db.flush()
    # 返回主机级稳定 token，Agent 持久化后用新 token 心跳
    return {"ok": True, "server_id": server.id, "agent_token": server.agent_token, "created": created}


@router.post("/heartbeat", response_model=schemas.AgentHeartbeatResponse)
async def heartbeat(body: schemas.AgentHeartbeatRequest, db: AsyncSession = Depends(get_db)):
    """Agent 每 10 秒上报指标；触发告警引擎评估"""
    server = await _get_server_by_token(db, body.token, body.hostname, body.ip)
    if server is None:
        # 自动注册模式：合法 token 不存在时创建主机（归属组默认第一个）
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="未知 Agent，请先调用 /agent/register 注册")

    record = MetricRecord(
        server_id=server.id,
        ts=_now(),
        cpu_usage=body.cpu_usage,
        mem_usage=body.mem_usage,
        net_in_kbps=body.net_in_kbps,
        net_out_kbps=body.net_out_kbps,
        disk_usage_max=max((d.usage for d in body.disks), default=0),
        load1=body.load1,
        disks=[d.model_dump() for d in body.disks],
        top_processes=[p.model_dump() for p in body.top_processes],
        error_logs=body.error_logs,
    )
    db.add(record)

    # 更新最新进程快照
    existing = (
        await db.execute(select(ProcessSnapshot).where(ProcessSnapshot.server_id == server.id))
    ).scalars().all()
    for p in existing:
        await db.delete(p)
    for p in body.top_processes:
        db.add(ProcessSnapshot(
            server_id=server.id, pid=p.pid, name=p.name, cmdline=p.cmdline,
            cpu_percent=p.cpu_percent, mem_percent=p.mem_percent, status=p.status,
            updated_at=_now(),
        ))

    # 更新主机在线状态
    server.status = "online"
    server.last_heartbeat_at = _now()
    server.os_info = body.os_info or server.os_info
    server.cpu_cores = body.cpu_cores or server.cpu_cores
    server.total_mem_mb = body.total_mem_mb or server.total_mem_mb

    # 结构化日志入库（判重：同主机+来源+时间+内容 视为同一条，防止重复上报堆积）
    if body.logs:
        from ..models import LogEntry
        from datetime import datetime as _dt

        existing_keys = set((await db.execute(
            select(LogEntry.source, LogEntry.ts, LogEntry.message)
            .where(LogEntry.server_id == server.id)
            .order_by(LogEntry.id.desc())
            .limit(300)
        )).all())
        existing_keys = {(src, ts, msg) for src, ts, msg in existing_keys}
        new_logs = 0
        for lg in body.logs[:100]:
            ts = _now()
            if lg.ts:
                try:
                    ts = _dt.fromisoformat(lg.ts.replace("Z", "+00:00"))
                except ValueError:
                    pass
            key = (lg.file, ts, lg.message)
            if key in existing_keys:
                continue
            existing_keys.add(key)
            db.add(LogEntry(
                server_id=server.id, ts=ts, collected_at=_now(),
                level=(lg.level or "INFO").upper()[:8],
                category=(lg.category or "未分类").strip()[:64] or "未分类",
                source=lg.file[:256],
                message=lg.message[:4000],
            ))
            new_logs += 1
        _ = new_logs

    await db.flush()
    result = await evaluate_metric_record(db, server, record)

    # 若引擎为该主机派发了自愈命令且配置了 SSH，则不做（自愈走后端主动执行）
    return schemas.AgentHeartbeatResponse(server_id=server.id, pending_heal_command=None)


@router.get("/install.sh", response_class=PlainTextResponse)
async def install_script(request: Request, token: str):
    """动态生成 Agent 安装脚本：curl -sSL 'http://<server>/api/v1/agent/install.sh?token=xxx' | bash"""
    base = str(request.base_url).rstrip("/")
    script = f"""#!/usr/bin/env bash
set -e
echo "==> AIOps Smart Monitor Agent 安装开始 (token={token})"
mkdir -p /opt/aiops-agent
curl -sSL {base}/api/v1/agent/agent.py?token={token} -o /opt/aiops-agent/monitor_agent.py
pip3 install -q psutil requests || pip3 install -q --break-system-packages psutil requests
cat > /etc/systemd/system/aiops-agent.service <<'EOF'
[Unit]
Description=AIOps Smart Monitor Agent
After=network.target
[Service]
ExecStart=/usr/bin/python3 /opt/aiops-agent/monitor_agent.py --daemon
Restart=always
Environment=AGENT_SERVER_URL={base}
Environment=AGENT_TOKEN={token}
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload && systemctl enable --now aiops-agent
echo "==> 安装完成，Agent 已启动并注册上报"
"""
    return PlainTextResponse(script, media_type="text/x-shellscript")


@router.get("/agent.py", response_class=PlainTextResponse)
async def agent_source(token: str):
    """下发 Agent 源码（安装脚本使用）"""
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent.parent / "agent" / "monitor_agent.py"
    if path.exists():
        return PlainTextResponse(path.read_text(encoding="utf-8"))
    return PlainTextResponse("# agent source not found", media_type="text/plain")


# ---------- 离线检测（独立可调用，也由定时任务触发） ----------
def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite 读出的 datetime 是 naive UTC，统一转换为 aware UTC"""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def mark_offline_servers(db: AsyncSession) -> list[str]:
    """超过 HEARTBEAT_OFFLINE_SECONDS 未心跳的主机标记 offline 并触发离线告警"""
    from ..models import AlertEvent, AlertRule

    cutoff = _now() - timedelta(seconds=config.HEARTBEAT_OFFLINE_SECONDS)
    servers = (
        await db.execute(
            select(Server).where(
                Server.status == "online",
                Server.is_simulated == False,  # 预置演示主机不做离线判定
            )
        )
    ).scalars().all()
    offline = []
    for s in servers:
        last = _aware(s.last_heartbeat_at)
        if last is None or last < cutoff:
            s.status = "offline"
            offline.append(s.hostname)
            rule = (
                await db.execute(
                    select(AlertRule).where(
                        AlertRule.metric == "offline", AlertRule.enabled == True
                    )
                )
            ).scalar_one_or_none()
            if rule is None:
                rule = AlertRule(
                    name="主机离线检测", metric="offline", op=">", threshold=0,
                    consecutive=1, severity="P1", enabled=True,
                    heal_description="主机超过 30 秒未心跳时触发 P1 离线告警",
                )
                db.add(rule)
                await db.flush()
            active = (
                await db.execute(
                    select(AlertEvent).where(
                        AlertEvent.server_id == s.id,
                        AlertEvent.rule_id == rule.id,
                        AlertEvent.status.in_(("firing", "acked")),
                    )
                )
            ).scalar_one_or_none()
            if active is None:
                ev = AlertEvent(
                    rule_id=rule.id, server_id=s.id,
                    title=f"[离线] {s.hostname}({s.ip}) 超过 {config.HEARTBEAT_OFFLINE_SECONDS}s 无心跳",
                    metric="offline", current_value=1, threshold=0, severity="P1",
                    status="firing", start_at=_now(), last_at=_now(),
                )
                db.add(ev)
                await db.flush()
    await db.flush()
    return offline
