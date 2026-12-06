<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { Activity, ChevronRight, KeyRound, User } from 'lucide-vue-next'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const router = useRouter()
const username = ref('admin')
const password = ref('123456')
const loading = ref(false)
const error = ref('')

async function doLogin() {
  loading.value = true
  error.value = ''
  try {
    await auth.login(username.value, password.value)
    router.push('/dashboard')
  } catch (e) {
    error.value = e.response?.data?.detail || '登录失败，请检查账号密码'
  } finally {
    loading.value = false
  }
}

function fill(acc) {
  username.value = acc.username
  password.value = acc.password
}
</script>

<template>
  <div class="min-h-screen flex items-center justify-center bg-page">
    <div class="w-[880px] flex rounded-xl overflow-hidden border border-edge shadow-card bg-panel">
      <!-- 左：品牌区（飞书蓝渐变） -->
      <div class="w-2/5 bg-gradient-to-br from-primary via-primaryHover to-[#1e4bb8] p-8 flex flex-col justify-between">
        <div>
          <div class="w-11 h-11 rounded-xl bg-white/15 backdrop-blur flex items-center justify-center mb-4 border border-white/20">
            <Activity class="w-6 h-6 text-white" />
          </div>
          <h1 class="text-xl font-bold text-white leading-relaxed">AIOps<br />Smart Monitor</h1>
          <p class="mt-3 text-sm text-blue-100/90 leading-relaxed">
            企业级智能服务器监控与告警系统<br />
            RBAC 数据权限 · 实时可观测 · AI 根因诊断 · 一键自愈
          </p>
        </div>
        <div class="text-[11px] text-blue-100/70 leading-relaxed">
          FastAPI + Vue3 + ECharts<br />
          Agent 自动注册 · 心跳离线检测 · LLM RCA
        </div>
      </div>

      <!-- 右：登录表单 + 快捷填充 -->
      <div class="flex-1 p-8">
        <h2 class="text-lg font-semibold text-ink mb-1">登录控制台</h2>
        <p class="text-xs text-sub mb-6">支持快捷填充不同权限的测试账号</p>

        <form @submit.prevent="doLogin" class="space-y-4">
          <div>
            <label class="label">用户名</label>
            <div class="relative">
              <User class="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
              <input v-model="username" class="input !pl-9" placeholder="username" />
            </div>
          </div>
          <div>
            <label class="label">密码</label>
            <div class="relative">
              <KeyRound class="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
              <input v-model="password" type="password" class="input !pl-9" placeholder="password" />
            </div>
          </div>
          <div v-if="error" class="text-xs text-rose-600 bg-rose-50 border border-rose-200 rounded-md px-3 py-2">
            {{ error }}
          </div>
          <button class="btn-primary w-full !py-2.5 !rounded-md" :disabled="loading">
            {{ loading ? '登录中...' : '登 录' }}
          </button>
        </form>

        <!-- 快捷填充 -->
        <div class="mt-7">
          <div class="text-xs text-sub mb-2">快捷填充测试账号（体验行级数据权限）：</div>
          <div class="space-y-2">
            <button
              v-for="acc in auth.demoAccounts" :key="acc.username"
              @click="fill(acc)"
              class="w-full flex items-center justify-between px-3 py-2.5 rounded-lg border border-edge
                     bg-white hover:border-primary/40 hover:bg-primary/5 transition-colors text-left"
            >
              <div>
                <div class="text-sm text-ink">{{ acc.label }}</div>
                <div class="text-[11px] text-muted">{{ acc.desc }}</div>
              </div>
              <ChevronRight class="w-4 h-4 text-muted" />
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
