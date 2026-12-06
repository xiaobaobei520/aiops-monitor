"""
IDEA 启动入口：直接运行本文件即可启动后端
（IntelliJ IDEA 已预置同名 Run Configuration「Uvicorn :8000」）
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,          # 热重载开发模式
        reload_dirs=["app"],
    )
