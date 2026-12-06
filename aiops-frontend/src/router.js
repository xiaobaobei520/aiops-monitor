import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from './stores/auth'

const routes = [
  { path: '/login', name: 'login', component: () => import('./views/LoginView.vue') },
  { path: '/', redirect: '/dashboard' },
  { path: '/dashboard', name: 'dashboard', component: () => import('./views/DashboardView.vue') },
  // ---- 日志收集 ----
  { path: '/logs', name: 'logs', component: () => import('./views/LogsView.vue') },
  // ---- 服务器纳管 ----
  { path: '/servers', redirect: '/servers/list' },
  { path: '/servers/list', name: 'servers-list', component: () => import('./views/servers/ServerListView.vue') },
  { path: '/servers/agent', name: 'servers-agent', component: () => import('./views/servers/AgentAccessView.vue') },
  // ---- 智能告警 ----
  { path: '/alerts', redirect: '/alerts/events' },
  { path: '/alerts/events', name: 'alerts-events', component: () => import('./views/alerts/AlertEventsView.vue') },
  { path: '/alerts/rules', name: 'alerts-rules', component: () => import('./views/alerts/AlertRulesView.vue') },
  { path: '/alerts/channels', name: 'alerts-channels', component: () => import('./views/alerts/NotifyChannelsView.vue') },
  // ---- 权限管理 ----
  { path: '/rbac', redirect: '/rbac/roles' },
  { path: '/rbac/roles', name: 'rbac-roles', component: () => import('./views/rbac/RolesView.vue') },
  { path: '/rbac/users', name: 'rbac-users', component: () => import('./views/rbac/UsersView.vue') },
  { path: '/rbac/groups', name: 'rbac-groups', component: () => import('./views/rbac/GroupsView.vue') },
]

const router = createRouter({ history: createWebHistory(), routes })

// 菜单级功能权限：无权限路由重定向大盘
const ROUTE_PERMS = {
  '/servers': 'servers:view',
  '/alerts': 'alerts:view',
  '/logs': 'servers:view',
  '/rbac': 'rbac:manage',
}

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (to.name !== 'login' && !auth.isLoggedIn) return { name: 'login' }
  if (to.name === 'login' && auth.isLoggedIn) return { name: 'dashboard' }
  const prefix = Object.keys(ROUTE_PERMS).find((p) => to.path.startsWith(p))
  if (prefix && !auth.can(ROUTE_PERMS[prefix])) return { name: 'dashboard' }
})

export default router
