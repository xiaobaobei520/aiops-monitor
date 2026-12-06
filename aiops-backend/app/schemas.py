from datetime import datetime
from typing import Optional, List, Any

from pydantic import BaseModel, Field


# ---------- Auth ----------
class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserProfile"


class UserProfile(BaseModel):
    id: int
    username: str
    full_name: str
    role_name: str
    role_display: str = ""
    permissions: List[str] = []
    is_super: bool = False
    group_ids: List[int] = []
    groups: List["BusinessGroupOut"] = []

    class Config:
        from_attributes = True


# ---------- BusinessGroup ----------
class BusinessGroupOut(BaseModel):
    id: int
    code: str
    name: str
    description: str = ""

    class Config:
        from_attributes = True


# ---------- Users / Roles ----------
class UserCreate(BaseModel):
    username: str
    password: str
    full_name: str = ""
    role_name: str = "dev_viewer"
    group_ids: List[int] = []


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    role_name: Optional[str] = None
    group_ids: Optional[List[int]] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None


class RoleOut(BaseModel):
    id: int
    name: str
    display_name: str
    description: str
    permissions: List[str]
    is_super: bool
    group_ids: List[int]

    class Config:
        from_attributes = True


class RoleCreate(BaseModel):
    name: str                      # 角色标识（小写字母/数字/_/-）
    display_name: str = ""
    description: str = ""
    permissions: List[str] = []    # 功能权限 key 列表
    group_ids: List[int] = []      # 业务组数据权限


class RoleUpdate(BaseModel):
    permissions: Optional[List[str]] = None
    group_ids: Optional[List[int]] = None
    display_name: Optional[str] = None
    description: Optional[str] = None


# ---------- Servers ----------
class ServerCreate(BaseModel):
    hostname: str
    ip: str
    group_id: int
    tags: List[str] = []
    ssh_port: int = 22
    ssh_user: str = "root"
    ssh_password: str = ""


class ServerUpdate(BaseModel):
    hostname: Optional[str] = None
    ip: Optional[str] = None
    group_id: Optional[int] = None
    tags: Optional[List[str]] = None
    ssh_port: Optional[int] = None
    ssh_user: Optional[str] = None
    ssh_password: Optional[str] = None


class ServerOut(BaseModel):
    id: int
    hostname: str
    ip: str
    group_id: int
    group: Optional[BusinessGroupOut] = None
    tags: List[str] = []
    ssh_port: int
    ssh_user: str
    agent_token: str
    status: str
    os_info: str
    cpu_cores: int
    total_mem_mb: float
    last_heartbeat_at: Optional[datetime] = None
    latest_cpu: Optional[float] = None
    latest_mem: Optional[float] = None
    latest_disk: Optional[float] = None

    class Config:
        from_attributes = True


class SSHTestRequest(BaseModel):
    ip: str
    ssh_port: int = 22
    ssh_user: str = "root"
    ssh_password: str = ""


class SSHTestResponse(BaseModel):
    success: bool
    message: str
    output: str = ""


# ---------- Agent ----------
class AgentRegisterRequest(BaseModel):
    token: str
    hostname: str
    ip: str
    os_info: str = ""
    cpu_cores: int = 0
    total_mem_mb: float = 0


class DiskInfo(BaseModel):
    mount: str
    total_gb: float
    used_gb: float
    usage: float


class ProcessInfo(BaseModel):
    pid: int
    name: str
    cmdline: str = ""
    cpu_percent: float = 0
    mem_percent: float = 0
    status: str = "running"


class AgentLogEntry(BaseModel):
    file: str = ""              # 来源日志文件路径
    category: str = "未分类"    # 服务分类：前端/后端/数据库…
    level: str = "INFO"         # ERROR / WARN / INFO
    ts: Optional[str] = None  # 日志行内解析出的时间（ISO 字符串），空则用收集时间
    message: str = ""


class AgentHeartbeatRequest(BaseModel):
    token: str
    hostname: str
    ip: str
    os_info: str = ""
    cpu_cores: int = 0
    total_mem_mb: float = 0
    cpu_usage: float = 0
    mem_usage: float = 0
    net_in_kbps: float = 0
    net_out_kbps: float = 0
    load1: float = 0
    disks: List[DiskInfo] = []
    top_processes: List[ProcessInfo] = []
    error_logs: str = ""              # 兼容字段：ERROR 级拼接文本（供 AI RCA 上下文）
    logs: List[AgentLogEntry] = []    # 结构化日志条目（增量收集）


class AgentHeartbeatResponse(BaseModel):
    ok: bool = True
    server_id: int
    pending_heal_command: Optional[str] = None


# ---------- Metrics ----------
class OverviewStats(BaseModel):
    total_servers: int = 0
    online_servers: int = 0
    offline_servers: int = 0
    firing_alerts: int = 0
    p1_alerts: int = 0
    p2_alerts: int = 0
    p3_alerts: int = 0
    avg_cpu: float = 0
    avg_mem: float = 0
    avg_disk: float = 0


class MetricPoint(BaseModel):
    ts: datetime
    cpu_usage: float
    mem_usage: float
    net_in_kbps: float
    net_out_kbps: float
    disk_usage_max: float
    load1: float = 0


class ServerDetailOut(ServerOut):
    metrics: List[MetricPoint] = []
    top_processes: List[ProcessInfo] = []


# ---------- Alerts ----------
class AlertRuleCreate(BaseModel):
    name: str
    metric: str
    op: str = ">"
    threshold: float
    consecutive: int = 3
    severity: str = "P2"
    group_id: Optional[int] = None
    match_tags: List[str] = []
    heal_command: str = ""
    heal_description: str = ""
    enabled: bool = True


class AlertRuleUpdate(BaseModel):
    name: Optional[str] = None
    metric: Optional[str] = None
    op: Optional[str] = None
    threshold: Optional[float] = None
    consecutive: Optional[int] = None
    severity: Optional[str] = None
    group_id: Optional[int] = None
    match_tags: Optional[List[str]] = None
    heal_command: Optional[str] = None
    heal_description: Optional[str] = None
    enabled: Optional[bool] = None


class AlertRuleOut(AlertRuleCreate):
    id: int
    group: Optional[BusinessGroupOut] = None

    class Config:
        from_attributes = True


class AIDiagnosis(BaseModel):
    root_cause: str
    confidence: int
    suggestions: List[str] = []
    source: str = "simulator"


class HealLog(BaseModel):
    ts: datetime
    command: str
    output: str
    success: bool


class AlertEventOut(BaseModel):
    id: int
    rule_id: Optional[int] = None
    server_id: int
    server_hostname: str = ""
    server_ip: str = ""
    group_code: str = ""
    title: str
    metric: str
    current_value: float
    threshold: float
    severity: str
    status: str
    start_at: datetime
    last_at: datetime
    acked_by: Optional[str] = None
    resolve_reason: str = ""
    consecutive_count: int = 1
    ai_diagnosis: Optional[dict] = None
    heal_logs: List[dict] = []
    notify_logs: List[dict] = []
    top_processes: List[dict] = []
    error_logs: str = ""

    class Config:
        from_attributes = True


class AlertActionResponse(BaseModel):
    ok: bool
    message: str
    event: Optional[AlertEventOut] = None


# ---------- Notification ----------
class NotificationChannelCreate(BaseModel):
    name: str
    channel_type: str = "feishu"
    webhook_url: str = ""
    enabled: bool = True
    message_template: str = ""


class NotificationChannelOut(NotificationChannelCreate):
    id: int

    class Config:
        from_attributes = True


class NotifyTestRequest(BaseModel):
    channel_id: int
    message: str = "【AIOps】这是一条测试通知"


TokenResponse.model_rebuild()
UserProfile.model_rebuild()
