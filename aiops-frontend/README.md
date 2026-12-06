# AIOps Smart Monitor · 前端工程（VS Code）

Vue 3 + Vite + Pinia + Vue Router + Tailwind CSS + ECharts 深色运维监控前端。

## 用 VS Code 打开运行

1. VS Code → `Open Folder...` → 选择本目录 `aiops-frontend`
2. 安装推荐插件（右下角会提示，或 `Ctrl/Cmd+Shift+X` 搜索 `@recommended`）：Vue - Official (Volar)、Tailwind CSS IntelliSense、ESLint
3. 启动开发服务器（任选其一）：
   - 终端：`npm install && npm run dev`
   - VS Code 菜单：`Terminal → Run Task... → npm: dev`（已预置 tasks.json）
4. 浏览器打开 http://localhost:5173（Vite 已配置代理 `/api` → `http://127.0.0.1:8000`）

> **前提**：后端已启动。请用 IDEA 打开同级目录 `aiops-backend` 运行（见其 README）。

## 调试

- 按 `F5` 或调试面板选择 **「Chrome 调试前端 (localhost:5173)」**，可在 `.vue` 文件里打断点（已预置 launch.json）

## 目录

```text
aiops-frontend/
├── .vscode/            # 插件推荐 / 调试 / 任务配置
├── index.html
├── vite.config.js      # 端口 5173 + /api 代理
├── tailwind.config.js / postcss.config.js
└── src/
    ├── main.js / style.css (Tailwind)
    ├── App.vue                 # 整体布局 + 顶部角色实时切换器
    ├── router.js               # 路由与登录守卫
    ├── stores/auth.js          # Pinia 认证与演示账号切换
    ├── api/index.js            # Axios + JWT 拦截器
    └── views/
        ├── LoginView.vue       # 登录（快捷填充测试账号）
        ├── DashboardView.vue   # KPI + ECharts 时序 + 进程快照
        ├── ServersView.vue     # 服务器纳管 + 一键安装脚本生成
        ├── AlertsView.vue      # 告警工作台 + AI 诊断 + 自愈终端
        └── RbacView.vue        # 角色权限与业务组数据权限矩阵
```

## 演示账号

| 账号 | 密码 | 角色 |
|---|---|---|
| admin | admin123 | 超级管理员（ALL 业务组） |
| ops | ops123 | 运维组长（core-trade + mall-app） |
| dev | dev123 | 业务研发只读（仅 mall-app） |
