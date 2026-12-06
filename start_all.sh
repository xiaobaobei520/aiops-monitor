#!/usr/bin/env bash
# AIOps Smart Monitor 一键启动脚本（macOS/Linux）
# 前端工程: aiops-frontend/ (VS Code 打开) · 后端工程: aiops-backend/ (IDEA 打开)
# 用法: bash start_all.sh
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"

echo "==> [1/3] 启动后端 (FastAPI :8000)"
cd "$ROOT/aiops-backend"
if ! python3 -c "import fastapi" 2>/dev/null; then
  python3 -m pip install -q -r requirements.txt
fi
nohup python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 > backend.log 2>&1 &
BACK_PID=$!
echo "    后端 PID=$BACK_PID, 日志 aiops-backend/backend.log"

echo "==> [2/3] 启动前端 (Vite :5173)"
cd "$ROOT/aiops-frontend"
if [ ! -d node_modules ]; then
  npm install --silent
fi
nohup npm run dev > frontend.log 2>&1 &
FRONT_PID=$!
echo "    前端 PID=$FRONT_PID, 日志 aiops-frontend/frontend.log"

echo "==> [3/3] 等待服务就绪..."
sleep 5
curl -s http://127.0.0.1:8000/api/health && echo
echo ""
echo "✅ 全部启动完成:"
echo "   前端:   http://localhost:5173"
echo "   后端:   http://127.0.0.1:8000/docs (Swagger)"
echo "   账号:   admin/admin123 (超管) · ops/ops123 (组长) · dev/dev123 (只读)"
echo ""
echo "   IDE 方式: aiops-frontend 用 VS Code 打开 · aiops-backend 用 IDEA 打开"
echo "   停止: kill $BACK_PID $FRONT_PID"
