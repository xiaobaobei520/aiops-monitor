from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import schemas
from ..auth import apply_group_filter, get_authorized_group_ids
from ..database import get_db
from ..models import AlertEvent, BusinessGroup, MetricRecord, ProcessSnapshot, Server

router = APIRouter(tags=["metrics"])


@router.get("/metrics/overview", response_model=schemas.OverviewStats)
async def overview(
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """全局概览 KPI —— 行级数据权限过滤"""
    servers = (
        await db.execute(apply_group_filter(select(Server), Server, allowed))
    ).scalars().all()
    server_ids = [s.id for s in servers]

    firing_alerts = []
    if server_ids:
        firing_alerts = (
            await db.execute(
                select(AlertEvent).where(
                    AlertEvent.server_id.in_(server_ids),
                    AlertEvent.status.in_(("firing", "acked")),
                )
            )
        ).scalars().all()

    online = [s for s in servers if s.status == "online"]
    latest_metrics = []
    for s in online:
        m = (
            await db.execute(
                select(MetricRecord)
                .where(MetricRecord.server_id == s.id)
                .order_by(MetricRecord.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if m:
            latest_metrics.append(m)

    n = len(latest_metrics) or 1
    return schemas.OverviewStats(
        total_servers=len(servers),
        online_servers=len(online),
        offline_servers=len(servers) - len(online),
        firing_alerts=len(firing_alerts),
        p1_alerts=sum(1 for a in firing_alerts if a.severity == "P1"),
        p2_alerts=sum(1 for a in firing_alerts if a.severity == "P2"),
        p3_alerts=sum(1 for a in firing_alerts if a.severity == "P3"),
        avg_cpu=round(sum(m.cpu_usage for m in latest_metrics) / n, 1),
        avg_mem=round(sum(m.mem_usage for m in latest_metrics) / n, 1),
        avg_disk=round(sum(m.disk_usage_max for m in latest_metrics) / n, 1),
    )


@router.get("/metrics/server/{server_id}", response_model=schemas.ServerDetailOut)
async def server_detail(
    server_id: int,
    hours: int = Query(1, ge=1, le=24),
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """单机详情：基础信息 + 时序指标 + Top 进程快照（行级权限过滤）"""
    server = (
        await db.execute(
            apply_group_filter(select(Server), Server, allowed).where(Server.id == server_id)
        )
    ).scalar_one_or_none()
    if server is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="主机不存在或无权访问")
    await db.refresh(server, ["group"])

    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    metrics = (
        await db.execute(
            select(MetricRecord)
            .where(MetricRecord.server_id == server.id, MetricRecord.ts >= since)
            .order_by(MetricRecord.ts)
        )
    ).scalars().all()

    processes = (
        await db.execute(
            select(ProcessSnapshot)
            .where(ProcessSnapshot.server_id == server.id)
            .order_by(ProcessSnapshot.cpu_percent.desc())
            .limit(5)
        )
    ).scalars().all()

    latest = (
        await db.execute(
            select(MetricRecord)
            .where(MetricRecord.server_id == server.id)
            .order_by(MetricRecord.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    return {
        "id": server.id,
        "hostname": server.hostname,
        "ip": server.ip,
        "group_id": server.group_id,
        "group": {"id": server.group.id, "code": server.group.code, "name": server.group.name,
                  "description": server.group.description} if server.group else None,
        "tags": server.tags or [],
        "ssh_port": server.ssh_port,
        "ssh_user": server.ssh_user,
        "agent_token": server.agent_token,
        "status": server.status,
        "os_info": server.os_info,
        "cpu_cores": server.cpu_cores,
        "total_mem_mb": server.total_mem_mb,
        "last_heartbeat_at": server.last_heartbeat_at,
        "latest_cpu": latest.cpu_usage if latest else None,
        "latest_mem": latest.mem_usage if latest else None,
        "latest_disk": latest.disk_usage_max if latest else None,
        "metrics": [
            {
                "ts": m.ts, "cpu_usage": m.cpu_usage, "mem_usage": m.mem_usage,
                "net_in_kbps": m.net_in_kbps, "net_out_kbps": m.net_out_kbps,
                "disk_usage_max": m.disk_usage_max, "load1": m.load1,
            }
            for m in metrics
        ],
        "top_processes": [
            {
                "pid": p.pid, "name": p.name, "cmdline": p.cmdline,
                "cpu_percent": p.cpu_percent, "mem_percent": p.mem_percent, "status": p.status,
            }
            for p in processes
        ],
    }


@router.get("/metrics/all-servers-trend")
async def all_servers_trend(
    minutes: int = Query(30, ge=5, le=1440),
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """大盘：所有可见主机近 N 分钟的聚合时序（平均 CPU/内存）"""
    servers = (
        await db.execute(apply_group_filter(select(Server), Server, allowed))
    ).scalars().all()
    ids = [s.id for s in servers]
    since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    if not ids:
        return {"points": []}
    metrics = (
        await db.execute(
            select(MetricRecord)
            .where(MetricRecord.server_id.in_(ids), MetricRecord.ts >= since)
            .order_by(MetricRecord.ts)
        )
    ).scalars().all()
    # 按分钟桶聚合
    buckets: dict[str, dict] = {}
    for m in metrics:
        key = m.ts.strftime("%H:%M") if m.ts else ""
        b = buckets.setdefault(key, {"cpu": [], "mem": []})
        b["cpu"].append(m.cpu_usage)
        b["mem"].append(m.mem_usage)
    points = [
        {
            "ts": k,
            "cpu": round(sum(v["cpu"]) / len(v["cpu"]), 1),
            "mem": round(sum(v["mem"]) / len(v["mem"]), 1),
        }
        for k, v in sorted(buckets.items())
    ]
    return {"points": points}


@router.get("/metrics/server/{server_id}/disks")
async def server_disks(
    server_id: int,
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """磁盘分区水位进度条数据"""
    server = (
        await db.execute(
            apply_group_filter(select(Server), Server, allowed).where(Server.id == server_id)
        )
    ).scalar_one_or_none()
    if server is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="主机不存在或无权访问")
    latest = (
        await db.execute(
            select(MetricRecord)
            .where(MetricRecord.server_id == server.id)
            .order_by(MetricRecord.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return {"disks": latest.disks if latest else []}


# ================================================================
# 日志收集（Agent 增量收集的结构化日志：多文件 / ERROR·WARN·INFO 多级别）
# ================================================================
@router.get("/logs")
async def collected_logs(
    keyword: str = Query("", max_length=64, description="日志内容关键字过滤"),
    level: str = Query("ALL", description="级别过滤: ALL / ERROR / WARN / INFO"),
    category: str = Query("ALL", max_length=64, description="服务分类过滤: ALL / 前端 / 后端 / 未分类…"),
    server_id: int = Query(0, description="指定主机 ID，0 为全部可见主机"),
    limit: int = Query(100, ge=1, le=500, description="日志条数上限"),
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """日志中心：行级数据权限过滤，按「主机 → 服务分类 → 级别」归类返回"""
    from ..models import LogEntry

    level = (level or "ALL").upper()
    if level not in ("ALL", "ERROR", "WARN", "INFO"):
        level = "ALL"
    category = (category or "ALL").strip()

    q_servers = apply_group_filter(select(Server), Server, allowed).order_by(Server.id)
    if server_id:
        q_servers = q_servers.where(Server.id == server_id)
    servers = (await db.execute(q_servers)).scalars().all()

    out = []
    for s in servers:
        # 级别统计
        count_rows = (await db.execute(
            select(LogEntry.level, func.count(LogEntry.id))
            .where(LogEntry.server_id == s.id)
            .group_by(LogEntry.level)
        )).all()
        counts = {lv: 0 for lv in ("ERROR", "WARN", "INFO")}
        for lv, cnt in count_rows:
            if lv in counts:
                counts[lv] = cnt

        # 服务分类统计（前端/后端/数据库/未分类…）
        cat_rows = (await db.execute(
            select(LogEntry.category, func.count(LogEntry.id))
            .where(LogEntry.server_id == s.id)
            .group_by(LogEntry.category)
        )).all()
        category_counts = {cat: cnt for cat, cnt in cat_rows}

        # 日志明细（级别 + 分类 + 关键字过滤，倒序）
        log_query = select(LogEntry).where(LogEntry.server_id == s.id)
        if level != "ALL":
            log_query = log_query.where(LogEntry.level == level)
        if category != "ALL":
            log_query = log_query.where(LogEntry.category == category)
        if keyword.strip():
            log_query = log_query.where(LogEntry.message.contains(keyword.strip()))
        entries = (await db.execute(
            log_query.order_by(LogEntry.ts.desc(), LogEntry.id.desc()).limit(limit)
        )).scalars().all()

        g = await db.get(BusinessGroup, s.group_id)
        out.append({
            "server_id": s.id,
            "hostname": s.hostname,
            "ip": s.ip,
            "group_name": g.name if g else "",
            "status": s.status,
            "last_heartbeat_at": s.last_heartbeat_at,
            "counts": counts,
            "category_counts": category_counts,
            "total": sum(counts.values()),
            "has_error": counts["ERROR"] > 0,
            "entries": [
                {
                    "ts": e.ts, "collected_at": e.collected_at, "level": e.level,
                    "category": e.category or "未分类",
                    "source": e.source, "message": e.message,
                }
                for e in entries
            ],
        })
    return out
