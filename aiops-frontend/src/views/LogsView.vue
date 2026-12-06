<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { FileText, RefreshCw, Search } from 'lucide-vue-next'
import api from '../api'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const logs = ref([])
const keyword = ref('')
const level = ref('ALL')          // ALL / ERROR / WARN / INFO
const category = ref('ALL')       // ALL / 前端 / 后端 / 未分类…
const selectedId = ref(null)
const loading = ref(true)

const STATUS_MAP = { online: '在线', offline: '离线' }
const statusClass = (s) => (s === 'online' ? 'bg-emerald-100 text-emerald-600' : 'bg-rose-100 text-rose-600')
const LEVEL_CLASS = {
  ERROR: 'bg-rose-100 text-rose-600',
  WARN: 'bg-amber-100 text-amber-600',
  INFO: 'bg-sky-100 text-sky-600',
}
const SEV_TIP = { ERROR: '错误：功能异常需处理', WARN: '警告：潜在风险', INFO: '信息：常规记录' }
const LEVEL_TABS = [
  { key: 'ALL', label: '全部级别' },
  { key: 'ERROR', label: '错误 ERROR' },
  { key: 'WARN', label: '警告 WARN' },
  { key: 'INFO', label: '信息 INFO' },
]
// 分类徽章配色（按常见分类名匹配，其余统一灰）
function catClass(cat) {
  if (cat === '前端') return 'bg-sky-100 text-sky-600'
  if (cat === '后端') return 'bg-violet-100 text-violet-600'
  if (cat === '数据库') return 'bg-emerald-100 text-emerald-600'
  if (cat === '网关') return 'bg-cyan-100 text-cyan-600'
  if (cat === '未分类') return 'bg-subtle text-muted'
  return 'bg-slate-100 text-sub'
}

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const { data } = await api.get('/logs', {
      params: {
        keyword: keyword.value.trim(), level: level.value,
        category: category.value, limit: 100,
      },
    })
    logs.value = data
    if (!selectedId.value || !data.find((x) => x.server_id === selectedId.value)) {
      const err = data.find((x) => x.counts.ERROR > 0)
      selectedId.value = (err || data[0])?.server_id ?? null
    }
  } finally {
    loading.value = false
  }
}

function setLevel(lv) { level.value = lv; load() }
function setCategory(cat) { category.value = cat; load() }

const selected = computed(() => logs.value.find((x) => x.server_id === selectedId.value))

// 当前选中主机的分类 Tab 列表（含"全部"与各分类）
const categoryTabs = computed(() => {
  if (!selected.value) return [{ key: 'ALL', label: '全部分类', count: 0 }]
  const cc = selected.value.category_counts || {}
  const tabs = [{ key: 'ALL', label: '全部分类', count: Object.values(cc).reduce((a, b) => a + b, 0) }]
  for (const [cat, cnt] of Object.entries(cc)) {
    tabs.push({ key: cat, label: cat, count: cnt })
  }
  return tabs
})

const errHostCount = computed(() => logs.value.filter((x) => x.counts.ERROR > 0).length)
const totalEntries = computed(() => logs.value.reduce((a, h) => a + h.total, 0))

const sourceName = (p) => (p ? p.split('/').slice(-1).join('/') : '-')
const fmtTs = (t) => (t ? new Date(t).toLocaleString('zh-CN') : '-')

let timer
onMounted(() => { load(); timer = setInterval(() => load(true), 15000) })
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div>
    <div class="flex items-center justify-between mb-4">
      <div>
        <h2 class="text-lg font-semibold text-ink">日志收集</h2>
        <p class="text-xs text-sub mt-0.5">
          按「主机 → 服务分类 → 级别」三层归类，Agent 增量收集 · 每 15 秒自动刷新
          <span class="text-muted">（{{ logs.length }} 台主机 · 共 {{ totalEntries }} 条日志 · {{ errHostCount }} 台有错误）</span>
        </p>
      </div>
      <button class="btn-ghost flex items-center gap-1.5" @click="load()"><RefreshCw class="w-4 h-4" /> 刷新</button>
    </div>

    <div class="grid grid-cols-12 gap-4">
      <!-- 左：主机与统计 -->
      <div class="col-span-4 card">
        <div class="flex items-center gap-2 mb-3">
          <div class="relative flex-1">
            <Search class="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <input v-model="keyword" class="input !pl-9 !py-1.5" placeholder="按日志内容关键字过滤"
                   @keyup.enter="load()" />
          </div>
        </div>
        <div class="space-y-1.5 max-h-[520px] overflow-auto">
          <button v-for="h in logs" :key="h.server_id" @click="selectedId = h.server_id"
                  class="w-full text-left px-3 py-2.5 rounded-lg border transition-colors"
                  :class="selectedId === h.server_id ? 'border-primary/40 bg-primary/10' : 'border-edge bg-white hover:bg-page'">
            <div class="flex items-center gap-2">
              <span class="w-2 h-2 rounded-full shrink-0"
                    :class="h.counts.ERROR > 0 ? 'bg-rose-500' : h.counts.WARN > 0 ? 'bg-amber-500' : 'bg-emerald-500'"></span>
              <span class="text-sm text-ink font-medium">{{ h.hostname }}</span>
              <span class="badge ml-auto" :class="statusClass(h.status)">{{ STATUS_MAP[h.status] }}</span>
            </div>
            <div class="flex items-center justify-between mt-1 text-[11px]">
              <span class="text-muted">{{ h.group_name }} · {{ h.ip }}</span>
              <span class="flex items-center gap-1">
                <span v-if="h.counts.ERROR" class="badge bg-rose-100 text-rose-600">错误 {{ h.counts.ERROR }}</span>
                <span v-if="h.counts.WARN" class="badge bg-amber-100 text-amber-600">警告 {{ h.counts.WARN }}</span>
                <span v-if="h.counts.INFO" class="badge bg-sky-100 text-sky-600">信息 {{ h.counts.INFO }}</span>
                <span v-if="!h.total" class="text-muted">暂无日志</span>
              </span>
            </div>
            <!-- 分类统计 -->
            <div v-if="Object.keys(h.category_counts).length" class="flex flex-wrap gap-1 mt-1">
              <span v-for="(cnt, cat) in h.category_counts" :key="cat"
                    class="badge" :class="catClass(cat)">{{ cat }} {{ cnt }}</span>
            </div>
            <div class="text-[11px] text-muted mt-0.5">最后心跳 {{ fmtTs(h.last_heartbeat_at) }}</div>
          </button>
          <div v-if="!logs.length" class="py-10 text-center text-sm text-sub">
            {{ loading ? '加载中...' : '当前角色无可见主机（行级数据权限为空）' }}
          </div>
        </div>
      </div>

      <!-- 右：分类+级别筛选 → 日志明细 -->
      <div class="col-span-8 space-y-4">
        <div v-if="!selected" class="card h-64 flex items-center justify-center text-sub text-sm">
          {{ loading ? '加载中...' : '选择左侧主机查看收集到的日志' }}
        </div>
        <template v-else>
          <!-- 分类 Tab -->
          <div class="card !py-3 flex items-center gap-2 flex-wrap">
            <span class="text-xs text-sub">服务分类：</span>
            <button v-for="t in categoryTabs" :key="t.key"
                    class="px-3 py-1 rounded-md text-xs border transition-colors"
                    :class="category === t.key
                      ? 'bg-primary/10 text-primary border-primary/40'
                      : 'bg-white text-sub border-edge hover:bg-page'"
                    @click="setCategory(t.key)">
              {{ t.label }} <b>{{ t.count }}</b>
            </button>
          </div>

          <!-- 级别筛选 -->
          <div class="card !py-3 flex items-center gap-2 flex-wrap">
            <span class="text-xs text-sub">级别筛选：</span>
            <button v-for="t in LEVEL_TABS" :key="t.key"
                    class="px-3 py-1 rounded-md text-xs border transition-colors"
                    :class="level === t.key
                      ? 'bg-primary/10 text-primary border-primary/40'
                      : 'bg-white text-sub border-edge hover:bg-page'"
                    @click="setLevel(t.key)">
              {{ t.label }}
            </button>
            <span class="text-xs text-muted ml-auto">
              {{ selected.hostname }} · 当前命中 {{ selected.entries.length }} 条
            </span>
          </div>

          <!-- 日志明细 -->
          <div class="card">
            <div class="flex items-center gap-2 mb-3">
              <FileText class="w-4 h-4 text-primary" />
              <h3 class="text-sm font-medium text-ink">日志明细 · {{ selected.hostname }}</h3>
              <span class="text-xs text-muted font-normal">{{ selected.ip }} · {{ selected.group_name }}</span>
              <span v-if="keyword.trim()" class="badge bg-primary/10 text-primary ml-auto">关键字「{{ keyword.trim() }}」</span>
            </div>

            <div v-if="selected.entries.length" class="space-y-2 max-h-[420px] overflow-auto">
              <div v-for="(e, i) in selected.entries" :key="i"
                   class="border border-edge rounded-lg overflow-hidden">
                <div class="px-3 py-1.5 bg-subtle border-b border-edge flex items-center gap-2">
                  <span class="badge" :class="catClass(e.category)">{{ e.category }}</span>
                  <span class="badge" :class="LEVEL_CLASS[e.level]" :title="SEV_TIP[e.level]">{{ e.level }}</span>
                  <span class="text-[11px] text-sub">{{ fmtTs(e.ts) }}</span>
                  <span class="text-[11px] font-mono text-muted ml-auto truncate max-w-[38%]"
                        :title="e.source">来源: {{ sourceName(e.source) || '未知' }}</span>
                </div>
                <pre class="text-[11px] leading-relaxed text-ink px-3 py-2 overflow-auto max-h-[100px] whitespace-pre-wrap">{{ e.message }}</pre>
              </div>
            </div>

            <div v-else class="bg-page border border-edge rounded-lg p-6 text-center">
              <div class="text-sm text-sub mb-2">
                当前分类与级别组合下无日志{{ keyword.trim() ? `（关键字「${keyword.trim()}」无匹配）` : '' }}
              </div>
              <div class="text-[11px] text-muted leading-relaxed text-left bg-white border border-edge rounded-lg p-3">
                <b class="text-sub">如何按服务归类日志：</b>Agent 环境变量中为每个日志文件标注分类（
                <code class="font-mono text-primary">路径:分类</code> 格式），例如同一台服务器上前端和后端的日志：
                <pre class="font-mono text-[10px] mt-1.5 whitespace-pre-wrap">export AGENT_LOG_FILES=/var/log/nginx/access.log:前端,/var/log/app/app.log:后端</pre>
                未标注分类的文件归入「未分类」。
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>
