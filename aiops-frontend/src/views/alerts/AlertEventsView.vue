<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { Bot, CheckCircle2, Clock, RefreshCw, Sparkles, Wrench } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const alerts = ref([])
const filter = ref('active')
const selected = ref(null)
const loading = ref(true)
const diagnosing = ref(false)
const healing = ref(false)
const canManage = computed(() => auth.can('alerts:manage'))

// 业务组 code → 中文名映射（数据权限提示中文化）
const groups = ref([])
function groupName(code) {
  const g = groups.value.find((x) => x.code === code)
  return g ? g.name : code
}

const SEV_CLASS = {
  P1: 'bg-rose-100 text-rose-600 border-rose-200',
  P2: 'bg-amber-100 text-amber-600 border-amber-600/40',
  P3: 'bg-sky-100 text-sky-600 border-sky-600/40',
}
// 级别中文说明（悬停提示）
const SEV_TIP = { P1: 'P1 紧急：需立即处理', P2: 'P2 重要：尽快处理', P3: 'P3 提示：可择期处理' }
const STATUS_CLASS = {
  firing: 'bg-rose-100 text-rose-600',
  acked: 'bg-amber-100 text-amber-600',
  resolved: 'bg-emerald-100 text-emerald-600',
}
const STATUS_LABEL = { firing: '触发中', acked: '已认领', resolved: '已恢复' }
// 通知渠道类型中文名
const CHANNEL_LABEL = { feishu: '飞书', dingtalk: '钉钉', wecom: '企业微信' }

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const statusParam = filter.value === 'active' ? 'all' : filter.value
    const [alertsRes, groupsRes] = await Promise.all([
      api.get('/alerts', { params: { status: statusParam } }),
      api.get('/groups'),
    ])
    groups.value = groupsRes.data
    const data = alertsRes.data
    if (filter.value === 'active') {
      alerts.value = alerts.value.filter((e) => e.status !== 'resolved')
    }
    if (selected.value) {
      const found = data.find((e) => e.id === selected.value.id)
      selected.value = found || selected.value
    }
  } finally {
    loading.value = false
  }
}

async function ack(e) { await api.post(`/alerts/${e.id}/ack`); load(true) }
async function resolve(e) { await api.post(`/alerts/${e.id}/resolve`); load(true) }
async function heal(e) {
  healing.value = true
  try { await api.post(`/alerts/${e.id}/heal`); await load(true); setTimeout(() => load(true), 300) }
  finally { healing.value = false }
}
async function diagnose(e) {
  diagnosing.value = true
  try {
    await api.post(`/alerts/${e.id}/diagnose`)
    await load(true)
    const fresh = alerts.value.find((x) => x.id === e.id)
    if (fresh) selected.value = fresh
  } finally { diagnosing.value = false }
}

const fmtTs = (t) => (t ? new Date(t).toLocaleString('zh-CN') : '-')

let timer
onMounted(() => { load(); timer = setInterval(() => load(true), 10000) })
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div class="flex gap-4">
    <!-- 左：告警事件列表 -->
    <div class="w-[42%] card">
      <div class="flex items-center justify-between mb-3">
        <h3 class="text-sm font-medium text-ink">告警事件（{{ alerts.length }}）</h3>
        <div class="flex gap-1 text-xs">
          <button v-for="f in ['active', 'firing', 'acked', 'resolved', 'all']" :key="f"
                  @click="filter = f; load()"
                  class="px-2 py-1 rounded-md"
                  :class="filter === f ? 'bg-primary/10 text-primary' : 'text-sub hover:text-ink'">
            {{ { active: '未恢复', firing: '触发中', acked: '已认领', resolved: '已恢复', all: '全部' }[f] }}
          </button>
        </div>
      </div>
      <div class="space-y-2 max-h-[560px] overflow-auto">
        <button v-for="e in alerts" :key="e.id" @click="selected = e"
                class="w-full text-left px-3 py-2.5 rounded-lg border transition-colors"
                :class="selected?.id === e.id ? 'border-primary/40 bg-primary/10' : 'border-edge bg-subtle hover:bg-subtle'">
          <div class="flex items-center gap-2">
            <span class="badge border" :class="SEV_CLASS[e.severity]" :title="SEV_TIP[e.severity]">{{ e.severity }}</span>
            <span class="badge" :class="STATUS_CLASS[e.status]">{{ STATUS_LABEL[e.status] }}</span>
            <span class="text-xs text-sub ml-auto">{{ groupName(e.group_code) }}</span>
          </div>
          <div class="text-sm text-ink mt-1.5">{{ e.title }}</div>
          <div class="flex items-center gap-2 mt-1 text-[11px] text-sub">
            <Clock class="w-3 h-3" /> {{ fmtTs(e.start_at) }}
            <span v-if="e.acked_by" class="text-amber-600">· 认领人 {{ e.acked_by }}</span>
            <span v-if="e.ai_diagnosis" class="text-violet-600 flex items-center gap-0.5"><Bot class="w-3 h-3" /> AI已诊断</span>
          </div>
        </button>
        <div v-if="!alerts.length" class="py-12 text-center text-sm text-sub">
          {{ loading ? '加载中...' : '暂无告警事件 —— 心跳指标超阈值后会自动生成' }}
        </div>
      </div>
    </div>

    <!-- 右：详情 -->
    <div class="flex-1 space-y-4">
      <div v-if="!selected" class="card h-full flex items-center justify-center text-sub text-sm">
        点击左侧告警查看 AI 根因诊断与自愈预案
      </div>
      <template v-else>
        <div class="card">
          <div class="flex items-start justify-between">
            <div>
              <div class="flex items-center gap-2">
                <span class="badge border" :class="SEV_CLASS[selected.severity]" :title="SEV_TIP[selected.severity]">{{ selected.severity }}</span>
                <span class="badge" :class="STATUS_CLASS[selected.status]">{{ STATUS_LABEL[selected.status] }}</span>
                <span class="text-xs text-sub">{{ selected.server_hostname }} · {{ groupName(selected.group_code) }}</span>
              </div>
              <h3 class="text-base font-semibold text-ink mt-2">{{ selected.title }}</h3>
              <div class="text-xs text-sub mt-1">
                开始 {{ fmtTs(selected.start_at) }} · 最近 {{ fmtTs(selected.last_at) }} · 连续 {{ selected.consecutive_count }} 次
                <span v-if="selected.resolve_reason" class="text-emerald-600"> · {{ selected.resolve_reason }}</span>
              </div>
            </div>
            <div v-if="canManage" class="flex flex-col gap-2">
              <button v-if="selected.status === 'firing'" class="btn-ghost !py-1.5 text-xs" @click="ack(selected)">
                <span class="flex items-center gap-1"><CheckCircle2 class="w-3.5 h-3.5" /> 一键认领</span>
              </button>
              <button class="btn-primary !py-1.5 text-xs" :disabled="healing || selected.status === 'resolved'" @click="heal(selected)">
                <span class="flex items-center gap-1"><Wrench class="w-3.5 h-3.5" /> {{ healing ? '自愈中...' : '执行自愈预案' }}</span>
              </button>
              <button class="btn-ghost !py-1.5 text-xs" @click="resolve(selected)">手动恢复</button>
            </div>
          </div>
        </div>

        <!-- AI 根因诊断 -->
        <div class="card border-violet-200 !bg-violet-50">
          <div class="flex items-center justify-between mb-2">
            <h3 class="text-sm font-medium text-violet-600 flex items-center gap-1.5">
              <Sparkles class="w-4 h-4" /> AI 根因分析 (RCA)
              <span v-if="selected.ai_diagnosis?.source === 'llm'" class="badge bg-violet-100 text-violet-600">LLM</span>
              <span v-else-if="selected.ai_diagnosis" class="badge bg-subtle border border-edge text-ink">智能规则仿真</span>
            </h3>
            <button v-if="canManage" class="btn-ghost !py-1 text-xs flex items-center gap-1" :disabled="diagnosing" @click="diagnose(selected)">
              <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': diagnosing }" />
              {{ selected.ai_diagnosis ? '重新诊断' : '立即诊断' }}
            </button>
          </div>
          <template v-if="selected.ai_diagnosis">
            <div class="text-sm text-ink leading-relaxed">{{ selected.ai_diagnosis.root_cause }}</div>
            <div class="flex items-center gap-2 mt-2 text-xs text-sub">
              置信度:
              <div class="flex-1 h-1.5 bg-subtle rounded-full overflow-hidden max-w-[240px]">
                <div class="h-full bg-violet-500 rounded-full" :style="{ width: selected.ai_diagnosis.confidence + '%' }"></div>
              </div>
              <b class="text-violet-600">{{ selected.ai_diagnosis.confidence }}%</b>
            </div>
            <div class="mt-3">
              <div class="text-xs text-sub mb-1.5">修复建议：</div>
              <div v-for="(s, i) in selected.ai_diagnosis.suggestions" :key="i"
                   class="text-xs font-mono text-emerald-600 bg-subtle border border-edge rounded px-2.5 py-1.5 mb-1.5">
                {{ i + 1 }}. {{ s }}
              </div>
            </div>
          </template>
          <div v-else class="text-sm text-sub">暂无诊断报告，可点击「立即诊断」触发 AI 分析</div>
        </div>

        <!-- 故障现场快照 -->
        <div class="grid grid-cols-2 gap-4">
          <div class="card">
            <h3 class="text-sm font-medium text-ink mb-2">Top 进程现场快照</h3>
            <div class="space-y-1.5">
              <div v-for="p in (selected.top_processes || []).slice(0, 5)" :key="p.pid"
                   class="text-[11px] flex items-center gap-2 px-2 py-1.5 rounded bg-subtle border border-edge">
                <span class="text-ink font-mono">{{ p.name }}</span>
                <span class="text-sub">PID{{ p.pid }}</span>
                <span class="ml-auto text-amber-600">{{ p.cpu_percent }}%</span>
              </div>
              <div v-if="!selected.top_processes?.length" class="text-xs text-sub">暂无数据</div>
            </div>
          </div>
          <div class="card">
            <h3 class="text-sm font-medium text-ink mb-2">近期异常日志</h3>
            <pre class="text-[11px] text-rose-600 bg-subtle border border-edge rounded-lg p-2.5 overflow-auto max-h-[130px] whitespace-pre-wrap">{{ selected.error_logs || '暂无异常日志' }}</pre>
          </div>
        </div>

        <!-- 自愈终端输出 -->
        <div class="card">
          <h3 class="text-sm font-medium text-ink mb-2">自愈执行记录</h3>
          <div v-if="!selected.heal_logs?.length" class="text-xs text-sub">尚未执行自愈预案</div>
          <div v-for="(h, i) in selected.heal_logs" :key="i" class="mb-2">
            <div class="text-[11px] text-sub mb-1">
              {{ fmtTs(h.ts) }} · 操作人 {{ h.operator || '-' }} ·
              <span :class="h.success ? 'text-emerald-600' : 'text-rose-600'">{{ h.success ? '执行成功' : '执行失败' }}</span>
            </div>
            <pre class="text-[11px] bg-subtle border border-edge rounded-lg p-2.5 overflow-auto max-h-[120px] text-ink whitespace-pre-wrap"><span class="text-primary">$</span> {{ h.command }}
<span :class="h.success ? 'text-emerald-600' : 'text-rose-600'">{{ h.output }}</span></pre>
          </div>
          <div v-if="selected.notify_logs?.length" class="mt-2 text-[11px] text-sub">
            通知记录: {{ selected.notify_logs.map((n) => `${CHANNEL_LABEL[n.channel] || n.channel}（${n.success ? '发送成功' : '未配置URL'}）`).join('、') }}
          </div>
        </div>
      </template>
    </div>
  </div>
</template>
