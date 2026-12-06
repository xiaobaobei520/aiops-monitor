<script setup>
import { computed, ref } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import {
  Activity, AlertTriangle, ChevronDown, FileText, LayoutDashboard, Server, ShieldCheck,
} from 'lucide-vue-next'
import { useAuthStore } from './stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

// 二级菜单结构（按功能权限过滤）
const menus = computed(() => [
  {
    key: 'dashboard', label: '监控大盘', icon: LayoutDashboard,
    to: '/dashboard', show: auth.can('dashboard:view'),
  },
  {
    key: 'servers', label: '服务器纳管', icon: Server,
    show: auth.can('servers:view'),
    children: [
      { to: '/servers/list', label: '主机列表', perm: 'servers:view' },
      { to: '/servers/agent', label: 'Agent 接入', perm: 'servers:view' },
    ].filter((c) => auth.can(c.perm)),
  },
  {
    key: 'alerts', label: '智能告警', icon: AlertTriangle,
    show: auth.can('alerts:view'),
    children: [
      { to: '/alerts/events', label: '告警事件', perm: 'alerts:view' },
      { to: '/alerts/rules', label: '告警规则', perm: 'alerts:view' },
      { to: '/alerts/channels', label: '通知渠道', perm: 'alerts:view' },
    ].filter((c) => auth.can(c.perm)),
  },
  {
    key: 'logs', label: '日志收集', icon: FileText,
    to: '/logs', show: auth.can('servers:view'),
  },
  {
    key: 'rbac', label: '权限管理', icon: ShieldCheck,
    show: auth.can('rbac:manage'),
    children: [
      { to: '/rbac/roles', label: '角色管理', perm: 'rbac:manage' },
      { to: '/rbac/users', label: '账户管理', perm: 'rbac:manage' },
      { to: '/rbac/groups', label: '数据权限管理', perm: 'rbac:manage' },
    ].filter((c) => auth.can(c.perm)),
  },
].filter((m) => m.show))

// 当前激活的一级分组 key
const activeGroupKey = computed(() => {
  const p = route.path
  const g = menus.value.find((m) => m.children && p.startsWith('/' + m.key))
  return g?.key || ''
})

// 展开状态：默认展开当前所在分组
const expanded = ref({})
function isActiveGroup(m) {
  return m.children && activeGroupKey.value === m.key
}
function isExpanded(m) {
  if (!m.children) return false
  if (expanded.value[m.key] === undefined) return isActiveGroup(m)
  return expanded.value[m.key]
}
function toggleGroup(m) {
  expanded.value[m.key] = !isExpanded(m)
}

function groupActiveClass(m) {
  return isActiveGroup(m)
    ? 'bg-primary/10 text-primary border border-primary/30'
    : 'text-sub hover:text-ink hover:bg-subtle border border-transparent'
}
function childActiveClass(c) {
  return route.path === c.to
    ? 'text-primary bg-primary/10 border-primary/40'
    : 'text-sub hover:text-ink border-transparent'
}

const switching = ref(false)
async function switchRole(username) {
  if (switching.value) return
  switching.value = true
  try {
    await auth.switchDemo(username)
    router.go(0) // 全站刷新，按新角色数据权限重新加载
  } catch (e) {
    alert('切换失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    switching.value = false
  }
}
</script>

<template>
  <div class="flex min-h-screen bg-page">
    <!-- 侧边栏 -->
    <aside class="w-60 shrink-0 border-r border-edge bg-panel flex flex-col">
      <div class="px-4 py-5 border-b border-edge flex items-center gap-2">
        <div class="w-8 h-8 rounded-lg bg-primary flex items-center justify-center">
          <Activity class="w-5 h-5 text-white" />
        </div>
        <div>
          <div class="font-semibold text-sm text-ink">AIOps Monitor</div>
          <div class="text-[10px] text-sub">智能服务器监控与告警</div>
        </div>
      </div>
      <nav class="flex-1 p-2 space-y-1 overflow-auto">
        <template v-for="m in menus" :key="m.key">
          <!-- 无二级菜单 -->
          <RouterLink
            v-if="!m.children" :to="m.to"
            class="flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm transition-colors border"
            :class="route.path === m.to
              ? 'bg-primary/10 text-primary border-primary/30'
              : 'text-sub hover:text-ink hover:bg-subtle border-transparent'"
          >
            <component :is="m.icon" class="w-4 h-4" />
            {{ m.label }}
          </RouterLink>

          <!-- 有二级菜单 -->
          <div v-else>
            <button
              class="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm transition-colors border"
              :class="groupActiveClass(m)"
              @click="toggleGroup(m)"
            >
              <component :is="m.icon" class="w-4 h-4" />
              <span class="flex-1 text-left">{{ m.label }}</span>
              <ChevronDown class="w-3.5 h-3.5 transition-transform"
                           :class="{ 'rotate-180': isExpanded(m) }" />
            </button>
            <div v-show="isExpanded(m)" class="mt-1 ml-3 pl-3 border-l border-edge space-y-0.5">
              <RouterLink
                v-for="c in m.children" :key="c.to" :to="c.to"
                class="block px-3 py-2 rounded-lg text-[13px] border transition-colors"
                :class="childActiveClass(c)"
              >
                {{ c.label }}
              </RouterLink>
            </div>
          </div>
        </template>
      </nav>
      <div class="p-3 border-t border-edge text-xs text-sub">
        <div class="flex items-center gap-2">
          <span class="w-2 h-2 rounded-full bg-emerald-500"></span>
          <span>后端已连接 · SQLite</span>
        </div>
      </div>
    </aside>

    <!-- 主区域 -->
    <div class="flex-1 flex flex-col min-w-0">
      <!-- 顶部栏：角色/数据权限实时切换器 -->
      <header class="h-14 border-b border-edge bg-panel flex items-center px-4 gap-4">
        <div class="text-sm text-sub">
          当前身份：
          <span class="text-ink font-medium">{{ auth.user?.full_name }}</span>
          <span class="badge ml-2" :class="auth.isSuper ? 'bg-amber-100 text-amber-600' : 'bg-primary/10 text-primary'">
            {{ auth.user?.role_display }}
          </span>
        </div>
        <div class="flex-1"></div>
        <!-- 快速切换演示账号 -->
        <div class="flex items-center gap-1.5 text-xs">
          <span class="text-sub">切换角色：</span>
          <button
            v-for="acc in auth.demoAccounts" :key="acc.username"
            @click="switchRole(acc.username)"
            class="px-2.5 py-1 rounded-md border transition-colors"
            :class="auth.user?.username === acc.username
              ? 'border-primary bg-primary/10 text-primary'
              : 'border-edge bg-subtle text-sub hover:text-ink'"
            :title="acc.desc"
          >
            {{ acc.label.split(' ')[0] }}
          </button>
        </div>
        <div class="w-px h-6 bg-edge"></div>
        <button class="btn-ghost !py-1" @click="auth.logout(); router.push('/login')">退出</button>
      </header>

      <main class="flex-1 overflow-auto p-5">
        <RouterView />
      </main>
    </div>
  </div>
</template>
