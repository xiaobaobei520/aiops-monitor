<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  AlertTriangle, Cpu, HardDrive, MemoryStick, RefreshCw, Server,
} from 'lucide-vue-next'
import * as echarts from 'echarts'
import api from '../api'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const emit = defineEmits(['firing-count'])

// ---------- KPI ----------
const overview = ref({})
const servers = ref([])
const selectedId = ref(null)
const detail = ref(null)
const disks = ref([])
const trendPoints = ref([])
const loading = ref(true)
const autoTimer = ref(null)

const kpis = computed(() => [
  { label: '可见服务器', value: overview.value.total_servers ?? 0, sub: `在线 ${overview.value.online_servers ?? 0} · 离线 ${overview.value.offline_servers ?? 0}`, icon: Server, color: 'text-primary', bg: 'bg-primary/10' },
  { label: '未恢复告警', value: overview.value.firing_alerts ?? 0, sub: `P1 ${overview.value.p1_alerts ?? 0} / P2 ${overview.value.p2_alerts ?? 0} / P3 ${overview.value.p3_alerts ?? 0}`, icon: AlertTriangle, color: 'text-rose-600', bg: 'bg-rose-600/10' },
  { label: '平均 CPU', value: (overview.value.avg_cpu ?? 0) + '%', sub: '全部在线主机均值', icon: Cpu, color: 'text-amber-600', bg: 'bg-amber-600/10' },
  { label: '平均内存', value: (overview.value.avg_mem ?? 0) + '%', sub: `平均磁盘峰值 ${(overview.value.avg_disk ?? 0)}%`, icon: MemoryStick, color: 'text-violet-600', bg: 'bg-violet-600/10' },
])

// ---------- ECharts ----------
const trendChartEl = ref(null)
const cpuChartEl = ref(null)
let trendChart = null
let cpuChart = null

function chartBase() {
  return {
    backgroundColor: 'transparent',
    textStyle: { color: '#646a73' },
    grid: { left: 40, right: 16, top: 28, bottom: 24 },
  }
}

function renderCharts() {
  if (!trendChartEl.value || !cpuChartEl.value) return
  if (!trendChart) trendChart = echarts.init(trendChartEl.value)
  if (!cpuChart) cpuChart = echarts.init(cpuChartEl.value)

  // 全站聚合趋势
  trendChart.setOption({
    ...chartBase(),
    tooltip: { trigger: 'axis', backgroundColor: '#ffffff', borderColor: '#e5e6eb', textStyle: { color: '#1f2329' }, extraCssText: 'box-shadow: 0 2px 8px rgba(31,35,41,0.12);' },
    legend: { data: ['平均CPU', '平均内存'], textStyle: { color: '#646a73' }, top: 0, right: 0 },
    xAxis: { type: 'category', data: trendPoints.value.map((p) => p.ts), axisLine: { lineStyle: { color: '#d8dadf' } } },
    yAxis: { type: 'value', max: 100, splitLine: { lineStyle: { color: '#eceef1' } } },
    series: [
      { name: '平均CPU', type: 'line', smooth: true, symbol: 'none', data: trendPoints.value.map((p) => p.cpu), areaStyle: { color: 'rgba(51,112,255,0.12)' }, lineStyle: { color: '#3370ff' } },
      { name: '平均内存', type: 'line', smooth: true, symbol: 'none', data: trendPoints.value.map((p) => p.mem), areaStyle: { color: 'rgba(139,92,246,0.15)' }, lineStyle: { color: '#8b5cf6' } },
    ],
  })

  // 单机详情时序（85% 警戒线）
  const m = detail.value?.metrics || []
  cpuChart.setOption({
    ...chartBase(),
    tooltip: { trigger: 'axis', backgroundColor: '#ffffff', borderColor: '#e5e6eb', textStyle: { color: '#1f2329' }, extraCssText: 'box-shadow: 0 2px 8px rgba(31,35,41,0.12);' },
    legend: { data: ['CPU%', '内存%', '磁盘峰值%', '网络In(kbps)', '网络Out(kbps)'], textStyle: { color: '#646a73' }, top: 0, right: 0 },
    xAxis: { type: 'category', data: m.map((p) => new Date(p.ts).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })), axisLine: { lineStyle: { color: '#d8dadf' } } },
    yAxis: [
      { type: 'value', max: 100, splitLine: { lineStyle: { color: '#eceef1' } } },
      { type: 'value', name: 'kbps', splitLine: { show: false }, axisLabel: { color: '#8f959e' } },
    ],
    series: [
      { name: 'CPU%', type: 'line', smooth: true, symbol: 'none', data: m.map((p) => p.cpu_usage), lineStyle: { color: '#f59e0b' }, markLine: { silent: true, symbol: 'none', label: { color: '#f43f5e', formatter: '警戒 85%' }, lineStyle: { color: '#f43f5e', type: 'dashed' }, data: [{ yAxis: 85 }] } },
      { name: '内存%', type: 'line', smooth: true, symbol: 'none', data: m.map((p) => p.mem_usage), lineStyle: { color: '#8b5cf6' } },
      { name: '磁盘峰值%', type: 'line', smooth: true, symbol: 'none', data: m.map((p) => p.disk_usage_max), lineStyle: { color: '#10b981' } },
      { name: '网络In(kbps)', type: 'line', smooth: true, symbol: 'none', yAxisIndex: 1, data: m.map((p) => p.net_in_kbps), lineStyle: { color: '#3370ff' } },
      { name: '网络Out(kbps)', type: 'line', smooth: true, symbol: 'none', yAxisIndex: 1, data: m.map((p) => p.net_out_kbps), lineStyle: { color: '#7ea1ff' } },
    ],
  })
}

// ---------- 数据加载 ----------
async function loadAll(silent = false) {
  if (!silent) loading.value = true
  try {
    const [ov, sv, trend] = await Promise.all([
      api.get('/metrics/overview'),
      api.get('/servers'),
      api.get('/metrics/all-servers-trend', { params: { minutes: 30 } }),
    ])
    overview.value = ov.data
    servers.value = sv.data
    trendPoints.value = trend.data.points
    emit('firing-count', ov.data.firing_alerts)
    if (!selectedId.value && sv.data.length) selectedId.value = sv.data[0].id
    if (selectedId.value) await loadDetail()
    renderCharts()
  } finally {
    loading.value = false
  }
}

async function loadDetail() {
  if (!selectedId.value) return
  const { data } = await api.get(`/metrics/server/${selectedId.value}`, { params: { hours: 2 } })
  detail.value = data
  const dk = await api.get(`/metrics/server/${selectedId.value}/disks`)
  disks.value = dk.data.disks || []
}

watch(selectedId, loadDetail)

onMounted(() => {
  loadAll()
  autoTimer.value = setInterval(() => loadAll(true), 10000)
  window.addEventListener('resize', () => { trendChart?.resize(); cpuChart?.resize() })
})
onBeforeUnmount(() => { clearInterval(autoTimer.value) })

function statusClass(s) {
  return s === 'online' ? 'bg-emerald-100 text-emerald-600' : 'bg-rose-100 text-rose-600'
}
function statusText(s) {
  return s === 'online' ? '在线' : '离线'
}
function usageColor(v) {
  return v >= 85 ? 'bg-rose-500' : v >= 70 ? 'bg-amber-500' : 'bg-emerald-500'
}
</script>

<template>
  <div>
    <!-- KPI 卡片 -->
    <div class="grid grid-cols-4 gap-4 mb-5">
      <div v-for="k in kpis" :key="k.label" class="card flex items-center gap-4">
        <div class="w-10 h-10 rounded-lg flex items-center justify-center" :class="k.bg">
          <component :is="k.icon" class="w-5 h-5" :class="k.color" />
        </div>
        <div>
          <div class="text-xs text-sub">{{ k.label }}</div>
          <div class="text-2xl font-semibold text-ink">{{ k.value }}</div>
          <div class="text-[11px] text-sub">{{ k.sub }}</div>
        </div>
      </div>
    </div>

    <div class="grid grid-cols-12 gap-4">
      <!-- 左：主机列表 -->
      <div class="col-span-3 card">
        <div class="flex items-center justify-between mb-3">
          <h3 class="text-sm font-medium text-ink">主机（{{ servers.length }}）</h3>
          <RefreshCw class="w-3.5 h-3.5 text-sub cursor-pointer" @click="loadAll()" />
        </div>
        <div class="space-y-1.5 max-h-[560px] overflow-auto">
          <button
            v-for="s in servers" :key="s.id" @click="selectedId = s.id"
            class="w-full text-left px-3 py-2.5 rounded-lg border transition-colors"
            :class="selectedId === s.id ? 'border-primary/40 bg-primary/10' : 'border-edge bg-subtle hover:bg-subtle'"
          >
            <div class="flex items-center justify-between">
              <span class="text-sm text-ink">{{ s.hostname }}</span>
              <span class="badge" :class="statusClass(s.status)">{{ statusText(s.status) }}</span>
            </div>
            <div class="text-[11px] text-sub mt-0.5">{{ s.group?.name }} · {{ s.ip }}</div>
            <div class="flex gap-2 mt-1.5 text-[10px]">
              <span class="text-sub">CPU <b :class="s.latest_cpu >= 85 ? 'text-rose-600' : 'text-ink'">{{ s.latest_cpu ?? '-' }}%</b></span>
              <span class="text-sub">MEM <b :class="s.latest_mem >= 90 ? 'text-rose-600' : 'text-ink'">{{ s.latest_mem ?? '-' }}%</b></span>
            </div>
          </button>
        </div>
      </div>

      <!-- 中：全站趋势 + 单机时序 -->
      <div class="col-span-6 space-y-4">
        <div class="card">
          <h3 class="text-sm font-medium text-ink mb-2">全站聚合趋势（近 30 分钟）</h3>
          <div ref="trendChartEl" class="h-52"></div>
        </div>
        <div class="card">
          <div class="flex items-center justify-between mb-2">
            <h3 class="text-sm font-medium text-ink">
              单机详情 · {{ detail?.hostname || '-' }}
              <span class="text-xs text-sub ml-2">{{ detail?.os_info }}</span>
            </h3>
            <span class="text-[11px] text-sub">85% 阈值警戒虚线</span>
          </div>
          <div ref="cpuChartEl" class="h-72"></div>
        </div>
      </div>

      <!-- 右：磁盘 + 进程 -->
      <div class="col-span-3 space-y-4">
        <div class="card">
          <h3 class="text-sm font-medium text-ink mb-3 flex items-center gap-2">
            <HardDrive class="w-4 h-4 text-sub" /> 磁盘分区水位
          </h3>
          <div class="space-y-3">
            <template v-if="detail">
              <div v-for="d in disks" :key="d.mount">
                <div class="flex justify-between text-xs mb-1">
                  <span class="text-ink">{{ d.mount }}</span>
                  <span :class="d.usage >= 90 ? 'text-rose-600' : 'text-sub'">{{ d.used_gb }}G / {{ d.total_gb }}G · {{ d.usage }}%</span>
                </div>
                <div class="h-1.5 bg-subtle rounded-full overflow-hidden">
                  <div class="h-full rounded-full transition-all" :class="usageColor(d.usage)" :style="{ width: d.usage + '%' }"></div>
                </div>
              </div>
              <div v-if="!disks?.length" class="text-xs text-sub">暂无磁盘数据</div>
            </template>
          </div>
        </div>

        <div class="card">
          <h3 class="text-sm font-medium text-ink mb-3">Top 5 进程快照</h3>
          <div class="space-y-2">
            <div v-for="p in detail?.top_processes || []" :key="p.pid"
                 class="px-3 py-2 rounded-lg bg-subtle border border-edge">
              <div class="flex items-center justify-between">
                <span class="text-sm text-ink font-mono">{{ p.name }}</span>
                <span class="text-[11px] text-sub">PID {{ p.pid }} · {{ p.status }}</span>
              </div>
              <div class="text-[11px] text-sub truncate mt-0.5" :title="p.cmdline">{{ p.cmdline }}</div>
              <div class="flex gap-3 mt-1 text-[11px]">
                <span class="text-amber-600">CPU {{ p.cpu_percent }}%</span>
                <span class="text-violet-600">MEM {{ p.mem_percent }}%</span>
              </div>
            </div>
            <div v-if="!detail?.top_processes?.length" class="text-xs text-sub">暂无进程数据</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
