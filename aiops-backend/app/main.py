import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .database import AsyncSessionLocal, Base, engine
from .routers import agent_ingest, alerts, auth_users, metrics, servers
from .routers.agent_ingest import mark_offline_servers

# 确保所有模型注册到 Base.metadata（建表用）
from .models import (  # noqa: F401
    AgentInstallToken,
    AlertEvent,
    AlertRule,
    BusinessGroup,
    LogEntry,
    MetricRecord,
    NotificationChannel,
    ProcessSnapshot,
    Role,
    Server,
    User,
    user_group_table,
    role_group_table,
)


# ================================================================
# 后台任务：离线检测（每 10 秒）
# ================================================================
async def offline_check_loop():
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await mark_offline_servers(db)
                await db.commit()
        except Exception:
            pass
        await asyncio.sleep(10)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 建表
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # 轻量迁移：已有库的 log_entries 表补 category 列（create_all 不给旧表加列）
        try:
            from sqlalchemy import text
            await conn.execute(text(
                "ALTER TABLE log_entries ADD COLUMN category VARCHAR(64) DEFAULT '未分类'"
            ))
        except Exception:
            pass  # 列已存在（新库建表自带）
        try:
            from sqlalchemy import text
            await conn.execute(text(
                "ALTER TABLE servers ADD COLUMN is_simulated BOOLEAN DEFAULT 0"
            ))
        except Exception:
            pass  # 列已存在
    if config.SEED_ON_STARTUP:
        await seed_data()
    task = asyncio.create_task(offline_check_loop())
    yield
    task.cancel()


# ================================================================
# 种子数据：业务组 / 角色 / 用户 / 主机 / 规则 / 通知渠道 / 历史指标
# ================================================================
async def seed_data():
    from sqlalchemy import func, select

    async with AsyncSessionLocal() as db:
        if (await db.execute(select(func.count(User.id)))).scalar() > 0:
            return

        # ---- 业务组 ----
        g1 = BusinessGroup(code="core-trade", name="核心交易组", description="核心交易链路服务")
        g2 = BusinessGroup(code="mall-app", name="电商业务组", description="商城 App 与订单系统")
        g3 = BusinessGroup(code="infra-mid", name="基础中间件组", description="缓存/消息/数据库等基础设施")
        db.add_all([g1, g2, g3])
        await db.flush()

        # ---- 角色（功能权限 + 数据权限矩阵）----
        from .auth import ALL_PERMISSIONS
        r_admin = Role(name="super_admin", display_name="超级管理员",
                       description="拥有全部功能权限与所有业务组数据权限",
                       permissions=ALL_PERMISSIONS, is_super=True)
        r_lead = Role(name="ops_lead", display_name="运维组长",
                      description="可管理主机与告警，数据权限按业务组配置",
                      permissions=["dashboard:view", "servers:view", "servers:manage",
                                   "alerts:view", "alerts:manage"])
        r_lead.groups = [g1, g3]   # 仅核心交易组 + 基础中间件组
        r_dev = Role(name="dev_viewer", display_name="业务研发(只读)",
                     description="只读查看大盘/主机/告警，仅限本业务组数据",
                     permissions=["dashboard:view", "servers:view", "alerts:view"])
        r_dev.groups = [g2]        # 仅电商业务组
        db.add_all([r_admin, r_lead, r_dev])

        # ---- 用户（验收测试账号，密码统一 123456）----
        from .auth import hash_password
        admin = User(username="admin", password_hash=hash_password("123456"),
                     full_name="系统管理员", role_name="super_admin")
        admin.groups = [g1, g2, g3]
        ops = User(username="ops_lead", password_hash=hash_password("123456"),
                   full_name="王运维(组长)", role_name="ops_lead")
        ops.groups = [g1, g3]
        dev = User(username="dev_mall", password_hash=hash_password("123456"),
                   full_name="李研发(电商)", role_name="dev_viewer")
        dev.groups = [g2]
        db.add_all([admin, ops, dev])
        await db.flush()

        # ---- 告警规则 ----
        rules = [
            AlertRule(name="CPU 使用率过高", metric="cpu_usage", op=">", threshold=85,
                      consecutive=2, severity="P2",
                      heal_command="rm -f /var/log/app/*.log.1; echo '日志清理完成'",
                      heal_description="清理应用滚动日志并重启服务"),
            AlertRule(name="内存使用率过高", metric="mem_usage", op=">", threshold=90,
                      consecutive=2, severity="P1",
                      group_id=g1.id,
                      heal_command="sync; echo 3 > /proc/sys/vm/drop_caches",
                      heal_description="释放页缓存缓解内存压力"),
            AlertRule(name="磁盘使用率过高", metric="disk_usage", op=">", threshold=90,
                      consecutive=2, severity="P2",
                      match_tags=["java"],
                      heal_command="find /var/log -name '*.log.*' -mtime +7 -delete",
                      heal_description="清理 7 天前过期日志"),
            AlertRule(name="主机离线检测", metric="offline", op=">", threshold=0,
                      consecutive=1, severity="P1", enabled=True,
                      heal_description="主机超过 30 秒未心跳时触发 P1 离线告警"),
        ]
        db.add_all(rules)
        await db.flush()

        # ---- 通知渠道 ----
        db.add(NotificationChannel(name="飞书值班群", channel_type="feishu",
                                   webhook_url="", enabled=True))
        db.add(NotificationChannel(name="钉钉告警群", channel_type="dingtalk",
                                   webhook_url="", enabled=False))
        await db.commit()
        # 注：SEED_DEMO_DATA 关闭时到此为止（纯空库）；开启时继续生成下方演示样例

        if not config.SEED_DEMO_DATA:
            return

        # ================================================================
        # 演示样例数据（每个功能模块一条以上，SEED_DEMO_DATA=false 可关闭）
        # ================================================================
        import random
        random.seed(42)
        now = datetime.now(timezone.utc)

        # ---- 演示主机 ×3（模拟设备不参与离线检测）----
        def mkserver(host, ip, group, tags, osinfo):
            return Server(hostname=host, ip=ip, group_id=group.id, tags=tags,
                          ssh_port=22, ssh_user="root", ssh_password="",
                          agent_token=f"ag_{host.replace('-', '')}demo",
                          status="online", os_info=osinfo, cpu_cores=8, total_mem_mb=16384,
                          is_simulated=True,
                          last_heartbeat_at=now)

        s1 = mkserver("trade-app-01", "10.10.1.11", g1, ["core", "java", "trade"], "Ubuntu 22.04 LTS")
        s2 = mkserver("mall-app-01", "10.20.1.11", g2, ["mall", "python"], "CentOS 8")
        s3 = mkserver("redis-cache-01", "10.30.1.11", g3, ["infra", "redis"], "CentOS 8")
        db.add_all([s1, s2, s3])
        await db.flush()

        # ---- 时序指标（近 30 分钟 × 15 点，含磁盘分区与 Top 进程快照）----
        def mk_disks(data_usage=45):
            return [
                {"mount": "/", "total_gb": 50, "used_gb": round(50 * 45 / 100, 1), "usage": 45},
                {"mount": "/data", "total_gb": 200, "used_gb": round(200 * data_usage / 100, 1),
                 "usage": round(data_usage, 1)},
            ]

        def mk_procs(kind):
            presets = {
                "java": [
                    {"pid": 1234, "name": "java", "cmdline": "java -Xmx4g -jar trade-app.jar",
                     "cpu_percent": 61.2, "mem_percent": 44.8, "status": "running"},
                    {"pid": 3456, "name": "nginx", "cmdline": "nginx: worker process",
                     "cpu_percent": 4.1, "mem_percent": 3.1, "status": "running"},
                ],
                "python": [
                    {"pid": 2048, "name": "python3", "cmdline": "python3 /opt/mall/app.py --workers=4",
                     "cpu_percent": 33.6, "mem_percent": 30.1, "status": "running"},
                    {"pid": 2049, "name": "celery", "cmdline": "celery -A mall worker -l info",
                     "cpu_percent": 18.2, "mem_percent": 22.5, "status": "running"},
                ],
                "redis": [
                    {"pid": 6379, "name": "redis-server", "cmdline": "redis-server *:6379 [cluster]",
                     "cpu_percent": 28.5, "mem_percent": 41.8, "status": "running"},
                ],
            }
            return presets.get(kind, presets["java"])

        LOG_TRADE = ("2026-11-15 00:20:01 ERROR [TradeService] order submit timeout, "
                     "downstream trade-db connect refused after 3 retries\n"
                     "2026-11-15 00:20:04 ERROR [GC] Full GC 4216M->3890M took 2.3s")
        LOG_REDIS = ("2026-11-15 00:21:10 WARNING [Redis] bgsave child killed by OOM killer "
                     "(rss=11.8GB), memory overcommit disabled")

        for s, kind in ((s1, "java"), (s2, "python"), (s3, "redis")):
            base_cpu = {"trade-app-01": 55, "mall-app-01": 46, "redis-cache-01": 38}
            base_mem = {"trade-app-01": 55, "mall-app-01": 58, "redis-cache-01": 62}
            for i in range(15):
                ts = now - timedelta(minutes=(14 - i) * 2)
                cpu = base_cpu.get(s.hostname, 40) + random.uniform(-6, 6)
                mem = base_mem.get(s.hostname, 55) + random.uniform(-8, 8)
                data_usage = 45 + random.uniform(-2, 2)
                if s is s1 and i >= 10:
                    cpu = 88 + random.uniform(0, 7)     # CPU 飙升 → P2 告警
                if s is s2 and i >= 11:
                    data_usage = 90 + random.uniform(0, 3)  # 磁盘涨满 → 场景
                if s is s3 and i >= 10:
                    mem = 91 + random.uniform(0, 4)     # 内存攀升 → P1 告警
                disks = mk_disks(data_usage)
                db.add(MetricRecord(
                    server_id=s.id, ts=ts,
                    cpu_usage=round(cpu, 1), mem_usage=round(mem, 1),
                    net_in_kbps=round(random.uniform(100, 3000), 1),
                    net_out_kbps=round(random.uniform(100, 2000), 1),
                    disk_usage_max=round(max(d["usage"] for d in disks), 1),
                    load1=round(cpu / 60, 2),
                    disks=disks, top_processes=mk_procs(kind),
                    error_logs=LOG_TRADE if s is s1 else (LOG_REDIS if s is s3 else ""),
                ))
        await db.flush()

        # ---- Top 进程快照（进程级监控表展示用）----
        for s, kind in ((s1, "java"), (s2, "python"), (s3, "redis")):
            for p in mk_procs(kind):
                db.add(ProcessSnapshot(
                    server_id=s.id, pid=p["pid"], name=p["name"],
                    cmdline=p["cmdline"], cpu_percent=p["cpu_percent"],
                    mem_percent=p["mem_percent"], status=p["status"],
                    updated_at=now,
                ))
        await db.flush()

        # ---- 告警事件 ×2（P1 firing 带 AI 诊断；P2 acked 含自愈执行记录）----
        r_cpu, r_mem = rules[0], rules[1]

        def mk_ai(root, conf, suggestions):
            return {"root_cause": root, "confidence": conf,
                    "suggestions": suggestions, "source": "simulator"}

        ev1 = AlertEvent(
            rule_id=r_cpu.id, server_id=s1.id,
            title="[CPU使用率] trade-app-01 94.2% > 85%",
            metric="cpu_usage", current_value=94.2, threshold=85,
            severity="P2", status="firing",
            start_at=now - timedelta(minutes=9), last_at=now - timedelta(minutes=2),
            consecutive_count=5,
            ai_diagnosis=mk_ai(
                "java 进程 CPU 占用 61% 且系统水位 94.2%，日志显示 Full GC 耗时 2.3s 且订单提交超时；"
                "判断为 GC 风暴叠加下游连接拒绝重试放大，导致 CPU 持续高位",
                90,
                ["jstat -gcutil <pid> 1000 10 观察 GC 频率与老年代占用",
                 "jstack <pid> > /tmp/jstack.log 抓取线程栈定位热点线程",
                 "检查下游 trade-db 连接池配置与可用性"],
            ),
            notify_logs=[{"ts": (now - timedelta(minutes=8)).isoformat(), "channel": "feishu",
                          "target": "飞书值班群", "success": False,
                          "message": "[P2] [CPU使用率] trade-app-01 94.2% > 85%",
                          "error": "Webhook URL 未配置"}],
        )
        ev2 = AlertEvent(
            rule_id=r_mem.id, server_id=s3.id,
            title="[内存使用率] redis-cache-01 92.5% > 90%",
            metric="mem_usage", current_value=92.5, threshold=90,
            severity="P1", status="acked",
            start_at=now - timedelta(minutes=12), last_at=now - timedelta(minutes=2),
            acked_by="ops_lead", acked_at=now - timedelta(minutes=5),
            consecutive_count=6,
            ai_diagnosis=mk_ai(
                "Redis 实例内存攀升至 92.5%，日志显示 bgsave 子进程被 OOM Killer 杀死；"
                "属持久化 fork 与内存容量不匹配，写时复制放大内存占用，有触发主进程 OOM 风险",
                89,
                ["redis-cli info memory 观察 used_memory 与 mem_fragmentation_ratio",
                 "临时降低持久化频率：config set auto-aof-rewrite-percentage 200",
                 "评估迁移至 32G 内存节点或拆分大 Key"],
            ),
            heal_logs=[{"ts": (now - timedelta(minutes=4)).isoformat(),
                        "command": "redis-cli config set auto-aof-rewrite-min-size 2gb && echo 'AOF 阈值已调整'",
                        "output": "AOF 阈值已调整\nOK", "success": True, "operator": "ops_lead"}],
            notify_logs=[{"ts": (now - timedelta(minutes=11)).isoformat(), "channel": "feishu",
                          "target": "飞书值班群", "success": False,
                          "message": "[P1] [内存使用率] redis-cache-01 92.5% > 90%",
                          "error": "Webhook URL 未配置"}],
        )
        db.add_all([ev1, ev2])
        await db.flush()

        # ---- 结构化日志（按服务分类：前端/后端/中间件，覆盖 ERROR/WARN/INFO）----
        def lg(server, category, level, source, minutes_ago, message):
            return LogEntry(
                server_id=server.id,
                ts=now - timedelta(minutes=minutes_ago),
                collected_at=now - timedelta(minutes=minutes_ago),
                level=level, category=category, source=source, message=message,
            )

        db.add_all([
            # trade-app-01：前端(nginx) + 后端(java)
            lg(s1, "前端", "ERROR", "/var/log/nginx/error.log", 8,
               "2026-11-15 00:20:31 ERROR [nginx] upstream java_backend timed out while reading response"),
            lg(s1, "前端", "WARN", "/var/log/nginx/error.log", 6,
               "2026-11-15 00:22:12 WARN [nginx] upstream response is buffered to a temporary file"),
            lg(s1, "后端", "ERROR", "/var/log/app/trade-app.log", 9,
               "2026-11-15 00:20:04 ERROR [GC] Full GC 4216M->3890M took 2.3s, heap usage high"),
            lg(s1, "后端", "ERROR", "/var/log/app/trade-app.log", 5,
               "2026-11-15 00:24:18 ERROR [TradeService] order submit timeout, downstream refused"),
            lg(s1, "后端", "INFO", "/var/log/app/trade-app.log", 2,
               "2026-11-15 00:27:00 INFO [Boot] health check passed, active connections 128"),
            # mall-app-01：后端(python)
            lg(s2, "后端", "WARN", "/var/log/mall/app.log", 7,
               "2026-11-15 00:22:05 WARN [Mall] slow query 3.2s on orders table, missing index"),
            lg(s2, "后端", "INFO", "/var/log/mall/app.log", 3,
               "2026-11-15 00:26:40 INFO [Mall] celery worker heartbeat ok, queue depth 0"),
            # redis-cache-01：中间件
            lg(s3, "中间件", "ERROR", "/var/log/redis/redis-server.log", 10,
               "2026-11-15 00:19:30 ERROR [Redis] bgsave child killed by OOM killer (rss=11.8GB)"),
        ])
        await db.commit()


app = FastAPI(title=config.APP_NAME, version=config.APP_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_users.router, prefix=config.API_V1_PREFIX)
app.include_router(servers.router, prefix=config.API_V1_PREFIX)
app.include_router(agent_ingest.router, prefix=config.API_V1_PREFIX)
app.include_router(metrics.router, prefix=config.API_V1_PREFIX)
app.include_router(alerts.router, prefix=config.API_V1_PREFIX)


@app.get("/api/health")
async def health():
    return {"status": "ok", "app": config.APP_NAME, "version": config.APP_VERSION}
