# AIOps Smart Monitor · 后端工程（IntelliJ IDEA / PyCharm）

FastAPI + SQLAlchemy 2.0 (Async) 后端服务，含采集端 Agent 与 SQLite 数据库。

## 用 IDEA 打开运行

1. IDEA → `Open` → 选择本目录 `aiops-backend`
2. 确认已安装 Python 插件，并为项目配置 Python 3.10+ 解释器（`File → Project Structure → SDKs`）
3. 依赖已在系统 Python 安装过；新解释器请执行：
   ```bash
   pip3 install -r requirements.txt
   ```
4. 右上角运行配置选择 **「Uvicorn :8000 (AIOps Backend)」** → 绿色三角启动
   （本质是运行 `run.py`，带热重载；也可在终端 `python3 run.py`）

启动后验证：
- 健康检查 http://127.0.0.1:8000/api/health
- Swagger http://127.0.0.1:8000/docs

## 目录

```text
aiops-backend/
├── run.py                  # IDEA/PyCharm 启动入口（uvicorn 热重载）
├── requirements.txt
├── aiops.db                # SQLite 数据库（自动创建/初始化种子数据）
├── .idea/runConfigurations # 预置运行配置
├── app/
│   ├── main.py             # FastAPI 入口、CORS、生命周期、种子数据
│   ├── config.py / database.py / models.py / schemas.py
│   ├── auth.py             # JWT 鉴权 + 行级数据权限注入 Dependency
│   ├── routers/            # auth_users / servers / agent_ingest / metrics / alerts
│   └── services/           # alert_engine 告警引擎 / ai_diagnosis AI RCA
└── agent/
    └── monitor_agent.py    # 采集端 Agent（部署到被监控服务器运行）
```

## Agent 部署（被监控服务器上）

```bash
export AGENT_SERVER_URL=http://<后端地址>:8000
export AGENT_TOKEN=<在前端「服务器纳管→一键安装脚本」生成>
pip3 install psutil requests
python3 agent/monitor_agent.py --daemon
```

## 环境变量

见根目录 README；关键项：`DATABASE_URL`（切 MySQL/PG）、`LLM_API_KEY`（真实 LLM RCA）、`HEARTBEAT_OFFLINE_SECONDS=30`。

> 前端工程请用 **VS Code** 打开同级目录 `aiops-frontend`。
