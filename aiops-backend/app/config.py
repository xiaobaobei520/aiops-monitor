import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------- 应用 ----------
APP_NAME = "AIOps Smart Monitor"
APP_VERSION = "1.0.0"
API_V1_PREFIX = "/api/v1"

# ---------- 安全 ----------
SECRET_KEY = os.getenv("SECRET_KEY", "aiops-smart-monitor-dev-secret-key-change-in-prod")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))

# ---------- 数据库（开发默认 SQLite，环境变量无缝切换 MySQL/PostgreSQL） ----------
# 例: mysql+aiomysql://user:pass@host:3306/aiops
# 例: postgresql+asyncpg://user:pass@host:5432/aiops
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite+aiosqlite:///{BASE_DIR / 'aiops.db'}",
)

# ---------- LLM (OpenAI SDK 兼容格式，支持 DeepSeek 等) ----------
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")

# ---------- 告警与心跳 ----------
HEARTBEAT_OFFLINE_SECONDS = int(os.getenv("HEARTBEAT_OFFLINE_SECONDS", "30"))

# ---------- CORS ----------
CORS_ORIGINS = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173",
).split(",")

# ---------- 演示数据 ----------
SEED_ON_STARTUP = os.getenv("SEED_ON_STARTUP", "true").lower() == "true"
# 演示样例数据（主机/指标/告警/日志），关闭后启动为纯空库
SEED_DEMO_DATA = os.getenv("SEED_DEMO_DATA", "true").lower() == "true"
