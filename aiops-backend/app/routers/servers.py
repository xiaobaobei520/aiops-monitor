import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import schemas
from ..auth import apply_group_filter, get_authorized_group_ids, require_permission
from ..database import get_db
from ..models import BusinessGroup, MetricRecord, Server, User

router = APIRouter(prefix="/servers", tags=["servers"])


async def _to_out(server: Server, db: AsyncSession) -> dict:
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
    }


@router.get("")
async def list_servers(
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """服务器列表 ——【行级数据权限注入】自动按角色可见业务组过滤"""
    query = select(Server).order_by(Server.id)
    query = apply_group_filter(query, Server, allowed)
    servers = (await db.execute(query)).scalars().all()
    out = []
    for s in servers:
        await db.refresh(s, ["group"])
        out.append(await _to_out(s, db))
    return out


@router.post("")
async def create_server(
    body: schemas.ServerCreate,
    _: User = Depends(require_permission("servers:manage")),
    db: AsyncSession = Depends(get_db),
):
    """手动添加主机（SSH 方式）"""
    group = await db.get(BusinessGroup, body.group_id)
    if group is None:
        raise HTTPException(status_code=400, detail="归属业务组不存在")
    server = Server(
        hostname=body.hostname,
        ip=body.ip,
        group_id=body.group_id,
        tags=body.tags,
        ssh_port=body.ssh_port,
        ssh_user=body.ssh_user,
        ssh_password=body.ssh_password,
        agent_token=f"ag_{secrets.token_hex(20)}",
    )
    db.add(server)
    await db.flush()
    await db.refresh(server, ["group"])
    return await _to_out(server, db)


@router.put("/{server_id}")
async def update_server(
    server_id: int,
    body: schemas.ServerUpdate,
    allowed: list[int] = Depends(get_authorized_group_ids),
    _: User = Depends(require_permission("servers:manage")),
    db: AsyncSession = Depends(get_db),
):
    query = apply_group_filter(select(Server), Server, allowed)
    server = (await db.execute(query.where(Server.id == server_id))).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="主机不存在或无权访问")
    for field in ("hostname", "ip", "ssh_port", "ssh_user", "ssh_password"):
        if getattr(body, field) is not None:
            setattr(server, field, getattr(body, field))
    if body.group_id is not None:
        server.group_id = body.group_id
    if body.tags is not None:
        server.tags = body.tags
    await db.flush()
    await db.refresh(server, ["group"])
    return await _to_out(server, db)


@router.delete("/{server_id}")
async def delete_server(
    server_id: int,
    allowed: list[int] = Depends(get_authorized_group_ids),
    _: User = Depends(require_permission("servers:manage")),
    db: AsyncSession = Depends(get_db),
):
    query = apply_group_filter(select(Server), Server, allowed)
    server = (await db.execute(query.where(Server.id == server_id))).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="主机不存在或无权访问")
    # 级联清理关联数据：告警事件 + 日志（指标/进程快照由 ORM cascade 处理）
    from ..models import AlertEvent as AlertEventModel, LogEntry as LogEntryModel
    await db.execute(
        AlertEventModel.__table__.delete().where(AlertEventModel.server_id == server_id)
    )
    await db.execute(
        LogEntryModel.__table__.delete().where(LogEntryModel.server_id == server_id)
    )
    await db.delete(server)
    return {"message": f"主机 {server.hostname} 已删除"}


@router.post("/ssh-test", response_model=schemas.SSHTestResponse)
async def ssh_test(
    body: schemas.SSHTestRequest,
    _: User = Depends(require_permission("servers:manage")),
):
    """SSH 连接测试（paramiko）"""
    try:
        import paramiko

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            hostname=body.ip, port=body.ssh_port, username=body.ssh_user,
            password=body.ssh_password, timeout=8, allow_agent=False, look_for_keys=False,
        )
        _, stdout, _ = client.exec_command("hostname && uname -a", timeout=6)
        out = stdout.read().decode("utf-8", "replace").strip()
        client.close()
        return {"success": True, "message": "SSH 连接成功", "output": out}
    except Exception as e:
        return {"success": False, "message": f"SSH 连接失败: {e}", "output": ""}


@router.post("/install-token")
async def create_install_token(
    body: dict,
    _: User = Depends(require_permission("servers:manage")),
    db: AsyncSession = Depends(get_db),
):
    """前端选择归属业务组后，生成一行 curl 一键安装命令（Token 绑定业务组）"""
    from ..models import AgentInstallToken

    group_id = body.get("group_id")
    group = await db.get(BusinessGroup, group_id)
    if group is None:
        raise HTTPException(status_code=400, detail="归属业务组不存在")
    token = f"it_{secrets.token_hex(16)}"
    db.add(AgentInstallToken(token=token, group_id=group_id,
                             created_by=body.get("created_by", "")))
    await db.flush()
    install_command = (
        f"curl -sSL http://<server-host>:8000/api/v1/agent/install.sh?token={token} | bash"
    )
    manual_command = (
        f"# 方式二：手动运行\n"
        f"export AGENT_SERVER_URL=http://<server-host>:8000\n"
        f"export AGENT_TOKEN={token}\n"
        f"pip3 install psutil requests\n"
        f"python3 agent/monitor_agent.py --daemon"
    )
    return {
        "token": token,
        "group_code": group.code,
        "install_command": install_command,
        "manual_command": manual_command,
    }


@router.get("/{server_id}/install-command")
async def install_command(
    server_id: int,
    allowed: list[int] = Depends(get_authorized_group_ids),
    db: AsyncSession = Depends(get_db),
):
    """生成 Agent 一键安装命令（curl + Token + 业务组）"""
    query = apply_group_filter(select(Server), Server, allowed)
    server = (await db.execute(query.where(Server.id == server_id))).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="主机不存在或无权访问")
    cmd = (
        f"curl -sSL http://<server-host>:8000/api/v1/agent/install.sh"
        f"?token={server.agent_token} | bash"
    )
    env_cmd = (
        f"export AGENT_SERVER_URL=http://<server-host>:8000\n"
        f"export AGENT_TOKEN={server.agent_token}\n"
        f"python3 agent/monitor_agent.py"
    )
    return {
        "install_command": cmd,
        "env_command": env_cmd,
        "token": server.agent_token,
        "group": server.group.code if server.group else "",
    }
