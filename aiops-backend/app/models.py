from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Table,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------- 用户 <-> 业务组 多对多 ----------
user_group_table = Table(
    "user_group_rel",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id"), primary_key=True),
    Column("group_id", Integer, ForeignKey("business_groups.id"), primary_key=True),
)

# ---------- 角色 <-> 业务组 多对多（数据权限矩阵） ----------
role_group_table = Table(
    "role_group_rel",
    Base.metadata,
    Column("role_id", Integer, ForeignKey("roles.id"), primary_key=True),
    Column("group_id", Integer, ForeignKey("business_groups.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(64), unique=True, index=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    full_name = Column(String(64), default="")
    role_name = Column(String(32), nullable=False, default="dev_viewer")  # super_admin / ops_lead / dev_viewer
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    groups = relationship("BusinessGroup", secondary=user_group_table, lazy="selectin")

    @property
    def has_all_groups(self) -> bool:
        return self.role_name == "super_admin"


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(32), unique=True, nullable=False)  # super_admin / ops_lead / dev_viewer
    display_name = Column(String(64), default="")
    description = Column(String(256), default="")
    # 功能权限（菜单/按钮级）：JSON 数组，如 ["dashboard:view","servers:manage","alerts:manage","rbac:manage"]
    permissions = Column(JSON, default=list)
    # super_admin 视为拥有 ALL 业务组权限
    is_super = Column(Boolean, default=False)

    groups = relationship("BusinessGroup", secondary=role_group_table, lazy="selectin")


class BusinessGroup(Base):
    __tablename__ = "business_groups"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(64), unique=True, index=True, nullable=False)  # e.g. core-trade
    name = Column(String(128), nullable=False)
    description = Column(String(256), default="")
    created_at = Column(DateTime, default=utcnow)

    servers = relationship("Server", back_populates="group", lazy="selectin")


class Server(Base):
    __tablename__ = "servers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hostname = Column(String(128), nullable=False, index=True)
    ip = Column(String(64), nullable=False)
    group_id = Column(Integer, ForeignKey("business_groups.id"), nullable=False, index=True)
    tags = Column(JSON, default=list)  # ["core", "mysql"] 等标签
    ssh_port = Column(Integer, default=22)
    ssh_user = Column(String(64), default="root")
    ssh_password = Column(String(256), default="")
    agent_token = Column(String(128), unique=True, index=True, nullable=False)
    status = Column(String(16), default="offline")  # online / offline
    # 预置演示主机：不参与离线检测（未跑真实 Agent 也保持在线展示）
    is_simulated = Column(Boolean, default=False, server_default="0")
    os_info = Column(String(128), default="")
    cpu_cores = Column(Integer, default=0)
    total_mem_mb = Column(Float, default=0)
    last_heartbeat_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    group = relationship("BusinessGroup", back_populates="servers")
    metrics = relationship("MetricRecord", back_populates="server", lazy="selectin",
                           cascade="all, delete-orphan")
    processes = relationship("ProcessSnapshot", back_populates="server", lazy="selectin",
                             cascade="all, delete-orphan")


class MetricRecord(Base):
    __tablename__ = "metric_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    server_id = Column(Integer, ForeignKey("servers.id"), index=True, nullable=False)
    ts = Column(DateTime, default=utcnow, index=True)
    cpu_usage = Column(Float, default=0)       # 0-100
    mem_usage = Column(Float, default=0)       # 0-100
    net_in_kbps = Column(Float, default=0)
    net_out_kbps = Column(Float, default=0)
    disk_usage_max = Column(Float, default=0)  # 所有分区最高使用率
    load1 = Column(Float, default=0)
    disks = Column(JSON, default=list)         # [{mount, total_gb, used_gb, usage}]
    top_processes = Column(JSON, default=list) # Top5 进程快照
    error_logs = Column(Text, default="")      # 最新 Error 日志片段

    server = relationship("Server", back_populates="metrics")


class ProcessSnapshot(Base):
    """单机最新一次上报的进程快照（供进程级监控表查询）"""
    __tablename__ = "process_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    server_id = Column(Integer, ForeignKey("servers.id"), index=True, nullable=False)
    pid = Column(Integer, nullable=False)
    name = Column(String(128), default="")
    cmdline = Column(Text, default="")
    cpu_percent = Column(Float, default=0)
    mem_percent = Column(Float, default=0)
    status = Column(String(32), default="running")
    updated_at = Column(DateTime, default=utcnow, index=True)

    server = relationship("Server", back_populates="processes")


class LogEntry(Base):
    """结构化日志条目（Agent 增量收集，支持多文件/多级别，按内容判重防重复入库）"""
    __tablename__ = "log_entries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    server_id = Column(Integer, ForeignKey("servers.id"), index=True, nullable=False)
    ts = Column(DateTime, default=utcnow, index=True)      # 日志事件时间（优先取行内时间戳）
    collected_at = Column(DateTime, default=utcnow)         # 入库时间
    level = Column(String(8), default="INFO", index=True)   # ERROR / WARN / INFO
    category = Column(String(64), default="未分类", index=True)  # 服务分类：前端/后端/数据库/未分类…
    source = Column(String(256), default="")                # 来源日志文件路径
    message = Column(Text, default="")                      # 日志行内容

    server = relationship("Server")


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(128), nullable=False)
    metric = Column(String(32), nullable=False)      # cpu_usage / mem_usage / disk_usage
    op = Column(String(8), default=">")              # > >= < <=
    threshold = Column(Float, nullable=False)        # e.g. 85
    consecutive = Column(Integer, default=3)         # 持续 N 次上报触发
    severity = Column(String(8), default="P2")       # P1 / P2 / P3
    # 作用范围：group_id 为空 + tags 为空 = 全局规则
    group_id = Column(Integer, ForeignKey("business_groups.id"), nullable=True)
    match_tags = Column(JSON, default=list)          # 主机标签匹配
    enabled = Column(Boolean, default=True)
    # 自愈脚本命令（如 "rm -f /var/log/app/*.log.1 && systemctl restart app"）
    heal_command = Column(Text, default="")
    heal_description = Column(String(256), default="")
    created_at = Column(DateTime, default=utcnow)

    group = relationship("BusinessGroup")


class AlertEvent(Base):
    __tablename__ = "alert_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rule_id = Column(Integer, ForeignKey("alert_rules.id"), nullable=True)
    server_id = Column(Integer, ForeignKey("servers.id"), index=True, nullable=False)
    title = Column(String(256), nullable=False)
    metric = Column(String(32), default="")
    current_value = Column(Float, default=0)     # 最新指标峰值
    threshold = Column(Float, default=0)
    severity = Column(String(8), default="P2")
    status = Column(String(16), default="firing", index=True)  # firing / acked / resolved
    start_at = Column(DateTime, default=utcnow)
    last_at = Column(DateTime, default=utcnow)
    acked_by = Column(String(64), nullable=True)
    acked_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    resolve_reason = Column(String(256), default="")
    consecutive_count = Column(Integer, default=1)
    # AI 根因诊断报告 JSON: {"root_cause","confidence","suggestions":[],"source":"llm|simulator"}
    ai_diagnosis = Column(JSON, nullable=True)
    # 自愈执行记录: [{ts, command, output, success}]
    heal_logs = Column(JSON, default=list)
    # 通知记录: [{ts, channel, target, success}]
    notify_logs = Column(JSON, default=list)

    rule = relationship("AlertRule")
    server = relationship("Server")


class NotificationChannel(Base):
    __tablename__ = "notification_channels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(64), nullable=False)
    channel_type = Column(String(32), default="feishu")  # feishu / dingtalk / wecom
    webhook_url = Column(String(512), default="")
    enabled = Column(Boolean, default=True)
    message_template = Column(
        Text,
        default="[{{severity}}] {{title}} | 主机 {{hostname}} 当前值 {{value}} 超过阈值 {{threshold}}",
    )
    created_at = Column(DateTime, default=utcnow)


class AgentInstallToken(Base):
    """前端生成的一键安装 Token（绑定业务组）"""
    __tablename__ = "agent_install_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    token = Column(String(128), unique=True, index=True, nullable=False)
    group_id = Column(Integer, ForeignKey("business_groups.id"), nullable=False)
    created_by = Column(String(64), default="")
    used_by_server_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    group = relationship("BusinessGroup")
