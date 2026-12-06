# AIOps Smart Monitor · 智能服务器监控与 AIOps 告警系统

企业级「智能服务器监控与 AIOps 告警系统」，覆盖 **服务器纳管 → 实时可观测 → 智能告警 → AI 根因诊断 → 一键自愈** 完整闭环。

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.10+ · FastAPI + Uvicorn · SQLAlchemy 2.0 (Async) · SQLite(默认)/MySQL/PostgreSQL · JWT(python-jose) + passlib[bcrypt] · paramiko · OpenAI SDK 兼容 LLM |
| 采集端 | 独立 Python Agent（仅依赖 psutil + requests），守护进程运行 |
| 前端 | Vue 3 (Composition API + script setup) · Vite · Pinia · Vue Router · Tailwind CSS（深色运维风） · ECharts · Lucide Icons |

## 一键启动

**工程划分**：`aiops-frontend/`（VS Code 打开）· `aiops-backend/`（IDEA 打开，含采集端 Agent）

```bash
# 方式一：一键启动
bash start_all.sh

# 方式二：IDE 运行
# 1) 后端（IDEA）：Open aiops-backend 目录 → 选择右上角运行配置「Uvicorn :8000 (AIOps Backend)」→ 启动
#    （或终端: cd aiops-backend && pip3 install -r requirements.txt && python3 run.py）
# 2) 前端（VS Code）：Open aiops-frontend 目录 → Terminal → Run Task → npm: dev
#    （或终端: cd aiops-frontend && npm install && npm run dev）

# 3) 采集端 Agent（可选：接入真实主机）
cd aiops-backend/agent
pip3 install psutil requests
export AGENT_SERVER_URL=http://<后端地址>:8000
export AGENT_TOKEN=<安装Token>       # 前端「服务器纳管 -> 一键安装脚本」生成
python3 monitor_agent.py             # 前台；--daemon 守护模式
```

## 演示账号（启动自动初始化，密码统一 123456；登录页可快捷填充 / 顶部栏可实时切换）

| 账号 | 密码 | 角色 | 数据权限 |
|---|---|---|---|
| `admin` | `123456` | 超级管理员 | **ALL 全部 3 个业务组** + 全部读写权限 |
| `ops_lead` | `123456` | 运维组长 | 仅 `core-trade` + `infra-mid`，可管理主机/告警 |
| `dev_mall` | `123456` | 电商研发(只读) | 仅 `mall-app`，只读，禁止删主机/改规则 |

**行级数据权限**：后端统一 Dependency `get_authorized_group_ids` 在服务器列表、监控大盘、告警列表等查询中自动注入 `Server.group_id.in_(allowed_groups)`；无任何数据权限时返回恒假过滤，零泄露。切换演示账号后全站大盘/主机/告警实时按新权限刷新。

## 核心能力

### 服务器纳管
- **Agent Token 自动注册**：前端选业务组生成 `curl -sSL http://<server>:8000/api/v1/agent/install.sh?token=xxx | bash`；Agent 首次携带 Token 调用 `/api/v1/agent/register` 自动建机并换取稳定 agent_token。
- **SSH 手动添加**：录入 IP/端口/凭证，paramiko 连接测试。
- **心跳与离线**：Agent 每 10s 心跳；后端后台任务每 10s 检测，超 30s 未心跳自动标记 `offline` 并触发 **P1 离线告警**。

### 可观测大盘
- KPI：可见主机总数/在线/离线、未恢复告警 P1/P2/P3、平均 CPU/内存/磁盘水位。
- 全站聚合趋势 + 单机 CPU/内存/网络 IO 时序（ECharts 面积图 + 85% 警戒虚线）。
- 磁盘分区水位进度条、Top 5 进程快照（PID/命令行/占用率/状态）。

### 智能告警引擎
- 规则：`cpu_usage > 85%` 持续 N 次上报、`mem_usage > 90%`、`disk_usage > 90%`，按业务组或主机标签作用域配置，可绑定自愈脚本。
- **降噪收敛**：同主机同规则未恢复（`firing/acked`）不重复建单，仅更新峰值与持续时间。
- **生命周期**：`firing → acked(记录认领人) → resolved`（指标回落自动恢复 / 自愈成功 / 手动恢复）。

### AI 根因诊断
- 告警触发时携带 Top 进程快照与异常日志片段，异步调用 LLM（OpenAI SDK 兼容，DeepSeek 等）生成结构化 JSON：`{"root_cause", "confidence", "suggestions"}`。
- **未配置 Key 时自动启用内置智能规则诊断仿真器**（按进程名/日志关键词匹配 JVM GC、MySQL 慢查询、日志膨胀等场景），演示 100% 可用。

### 一键自愈
- 告警详情中「执行自愈预案」：配置了 SSH 凭证的主机通过 paramiko 远程执行，否则本地执行；记录完整命令输出日志，成功后自动恢复告警。
- 支持**飞书/钉钉/企业微信 Webhook** 通知渠道（模板变量 `{{severity}} {{title}} {{hostname}} {{value}} {{threshold}}`）。

## 环境变量（后端）

| 变量 | 默认 | 说明 |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///aiops.db` | 可无缝切换 `mysql+aiomysql://...` / `postgresql+asyncpg://...` |
| `SECRET_KEY` | dev 默认 | JWT 签名密钥 |
| `LLM_API_KEY` | 空 | 配置后走真实 LLM RCA（DeepSeek/OpenAI 兼容） |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | LLM Base URL |
| `LLM_MODEL` | `deepseek-chat` | 模型名 |
| `HEARTBEAT_OFFLINE_SECONDS` | `30` | 离线判定阈值 |
| `SEED_ON_STARTUP` | `true` | 首次启动自动建表+种子数据 |

## 关键 API 一览（前缀 `/api/v1`）

```
POST /auth/login                登录（JWT）
GET  /auth/me                   当前用户档案（角色/权限/业务组）
GET  /servers                   服务器列表【行级权限过滤】
POST /servers/install-token     生成业务组绑定安装 Token
GET  /agent/install.sh          下载一键安装脚本
POST /agent/register            Agent 注册（Token 自动建机）
POST /agent/heartbeat           心跳上报（10s，触发告警评估）
GET  /metrics/overview          全局 KPI【行级权限过滤】
GET  /metrics/server/{id}       单机时序/进程快照
GET  /metrics/all-servers-trend 全站聚合趋势
GET  /alerts                    告警事件【行级权限过滤】
POST /alerts/rules              告警规则 CRUD
POST /alerts/{id}/ack           认领
POST /alerts/{id}/heal          执行自愈预案
POST /alerts/{id}/diagnose      AI 根因诊断（LLM/仿真 Fallback）
GET/POST /alerts/notify-channels  通知渠道管理
```

## 目录结构

```text
Intelligent alarm system/
├── start_all.sh            # 一键启动脚本
├── README.md               # 本文件
├── aiops-backend/          # 【IDEA 打开运行】FastAPI 后端 + 采集 Agent
│   ├── run.py              #   IDEA 启动入口（uvicorn 热重载）
│   ├── .idea/runConfigurations/  #   预置运行配置「Uvicorn :8000」
│   ├── requirements.txt
│   ├── agent/              #   monitor_agent.py（部署到被监控服务器）
│   └── app/
│       ├── main.py         #   入口、CORS、生命周期、种子数据
│       ├── config.py / database.py / models.py / schemas.py
│       ├── auth.py         #   JWT + 【行级数据权限注入 Dependency】
│       ├── routers/        #   auth_users / servers / agent_ingest / metrics / alerts
│       └── services/       #   alert_engine(告警引擎) / ai_diagnosis(LLM RCA + Fallback)
└── aiops-frontend/         # 【VS Code 打开运行】Vue3 + Vite 前端
    ├── .vscode/            #   插件推荐 / Chrome 调试 / 任务配置
    ├── vite.config.js      #   :5173 + /api 代理 → 127.0.0.1:8000
    └── src/
        ├── App.vue         #   布局 + 顶部角色实时切换器
        ├── stores/auth.js  #   Pinia 认证与演示账号切换
        └── views/          #   Login / Dashboard / Servers / Alerts / Rbac
```

## 演示建议路径（启动后为空数据，按以下步骤从零体验完整闭环）
1. `admin/123456` 登录 → 服务器页手动添加一台主机（选业务组、填标签）→
2. 对该主机点「模拟上报」2 次以上（CPU 随机偏高，连续 2 次超阈值即触发真实告警）→
3. 也可在前端「一键安装脚本」生成 Token，在任意机器运行 `agent/monitor_agent.py` 接入真实指标 →
4. 告警页点开告警查看 **AI 根因诊断**（置信度/建议）→「一键认领」→「执行自愈预案」查看终端输出 →
5. 顶部切换 `ops_lead` / `dev_mall` 验证行级数据权限隔离 →
6. 权限页实时勾选角色业务组数据权限，切回大盘验证生效；停掉真实 Agent 30 秒观察 P1 离线告警。
