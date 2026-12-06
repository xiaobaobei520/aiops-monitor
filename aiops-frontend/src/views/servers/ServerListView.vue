<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { Plus, RefreshCw, Trash2, Wifi } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const servers = ref([])
const groups = ref([])
const loading = ref(true)

const showAdd = ref(false)
const form = ref({ hostname: '', ip: '', group_id: null, tags: '', ssh_port: 22, ssh_user: 'root', ssh_password: '' })
const sshTest = ref(null)
const sshTesting = ref(false)

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const [sv, gs] = await Promise.all([api.get('/servers'), api.get('/groups')])
    servers.value = sv.data
    groups.value = gs.data
  } finally {
    loading.value = false
  }
}

async function addServer() {
  try {
    await api.post('/servers', {
      hostname: form.value.hostname,
      ip: form.value.ip,
      group_id: Number(form.value.group_id),
      tags: form.value.tags ? form.value.tags.split(',').map((t) => t.trim()).filter(Boolean) : [],
      ssh_port: Number(form.value.ssh_port),
      ssh_user: form.value.ssh_user,
      ssh_password: form.value.ssh_password,
    })
    showAdd.value = false
    form.value = { hostname: '', ip: '', group_id: null, tags: '', ssh_port: 22, ssh_user: 'root', ssh_password: '' }
    load()
  } catch (e) {
    alert(e.response?.data?.detail || '创建失败')
  }
}

async function testSsh() {
  sshTesting.value = true
  sshTest.value = null
  try {
    const { data } = await api.post('/servers/ssh-test', {
      ip: form.value.ip, ssh_port: Number(form.value.ssh_port),
      ssh_user: form.value.ssh_user, ssh_password: form.value.ssh_password,
    })
    sshTest.value = data
  } catch (e) {
    sshTest.value = { success: false, message: e.response?.data?.detail || e.message }
  } finally {
    sshTesting.value = false
  }
}

async function removeServer(s) {
  if (!confirm(`确认删除主机 ${s.hostname}？其监控指标与告警将一并清除。`)) return
  try {
    await api.delete(`/servers/${s.id}`)
    load()
  } catch (e) {
    alert(e.response?.data?.detail || '删除失败')
  }
}

async function simulateAgent(s) {
  const payload = {
    token: s.agent_token,
    hostname: s.hostname,
    ip: s.ip,
    cpu_usage: +(55 + Math.random() * 45).toFixed(1),
    mem_usage: +(45 + Math.random() * 40).toFixed(1),
    net_in_kbps: +(Math.random() * 3000).toFixed(1),
    net_out_kbps: +(Math.random() * 2000).toFixed(1),
    load1: +(Math.random() * 3).toFixed(2),
    disks: [{ mount: '/', total_gb: 50, used_gb: 22, usage: 44 }, { mount: '/data', total_gb: 200, used_gb: 150, usage: 75 }],
    top_processes: [
      { pid: 1001, name: 'app-server', cmdline: '/opt/app/server --port=8080', cpu_percent: +(Math.random() * 70).toFixed(1), mem_percent: +(Math.random() * 40).toFixed(1), status: 'running' },
      { pid: 1002, name: 'python3', cmdline: 'python3 worker.py', cpu_percent: +(Math.random() * 30).toFixed(1), mem_percent: +(Math.random() * 20).toFixed(1), status: 'running' },
    ],
    error_logs: '',
  }
  await api.post('/agent/heartbeat', payload)
  load(true)
}

function statusClass(s) {
  return s === 'online' ? 'bg-emerald-100 text-emerald-600' : 'bg-rose-100 text-rose-600'
}
function statusText(s) {
  return s === 'online' ? '在线' : '离线'
}
const canManage = computed(() => auth.can('servers:manage'))

let timer
onMounted(() => { load(); timer = setInterval(() => load(true), 10000) })
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div>
    <div class="flex items-center justify-between mb-4">
      <div>
        <h2 class="text-lg font-semibold text-ink">主机列表</h2>
        <p class="text-xs text-sub mt-0.5">
          已纳管主机 · 心跳 10s · 离线判定 30s
          <span v-if="!canManage" class="text-amber-600 ml-1">（当前角色只读）</span>
        </p>
      </div>
      <div class="flex gap-2">
        <button class="btn-ghost flex items-center gap-1.5" @click="load()"><RefreshCw class="w-4 h-4" /> 刷新</button>
        <button v-if="canManage" class="btn-primary flex items-center gap-1.5" @click="showAdd = true">
          <Plus class="w-4 h-4" /> 添加主机
        </button>
      </div>
    </div>

    <div class="card overflow-hidden !p-0">
      <table class="w-full text-sm">
        <thead>
          <tr class="text-left text-xs text-sub border-b border-edge">
            <th class="px-4 py-3">主机名</th>
            <th class="px-4 py-3">IP</th>
            <th class="px-4 py-3">业务组</th>
            <th class="px-4 py-3">标签</th>
            <th class="px-4 py-3">状态</th>
            <th class="px-4 py-3">CPU / MEM / 磁盘</th>
            <th class="px-4 py-3">最后心跳</th>
            <th v-if="canManage" class="px-4 py-3">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in servers" :key="s.id" class="border-b border-edge hover:bg-subtle">
            <td class="px-4 py-3 text-ink font-medium">{{ s.hostname }}</td>
            <td class="px-4 py-3 font-mono text-sub">{{ s.ip }}</td>
            <td class="px-4 py-3"><span class="badge bg-subtle text-ink">{{ s.group?.name }}</span></td>
            <td class="px-4 py-3">
              <span v-for="t in s.tags" :key="t" class="badge bg-primary/10 text-primary mr-1">{{ t }}</span>
            </td>
            <td class="px-4 py-3"><span class="badge" :class="statusClass(s.status)">{{ statusText(s.status) }}</span></td>
            <td class="px-4 py-3 text-xs text-sub">
              <span :class="s.latest_cpu >= 85 ? 'text-rose-600 font-semibold' : ''">{{ s.latest_cpu ?? '-' }}%</span> /
              <span :class="s.latest_mem >= 90 ? 'text-rose-600 font-semibold' : ''">{{ s.latest_mem ?? '-' }}%</span> /
              {{ s.latest_disk ?? '-' }}%
            </td>
            <td class="px-4 py-3 text-xs text-sub">
              {{ s.last_heartbeat_at ? new Date(s.last_heartbeat_at).toLocaleTimeString('zh-CN') : '从未' }}
            </td>
            <td v-if="canManage" class="px-4 py-3">
              <div class="flex gap-1.5">
                <button class="btn-ghost !px-2 !py-1 text-xs" @click="simulateAgent(s)" title="模拟该主机一次 Agent 上报">模拟上报</button>
                <button class="btn-danger !px-2 !py-1" @click="removeServer(s)"><Trash2 class="w-3.5 h-3.5" /></button>
              </div>
            </td>
          </tr>
          <tr v-if="!servers.length">
            <td colspan="8" class="px-4 py-10 text-center text-sub text-sm">
              {{ loading ? '加载中...' : '当前角色无可见主机 —— 可在「Agent 接入」页生成安装命令，或点「添加主机」手动纳管' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 添加主机弹窗 -->
    <teleport to="body">
      <div v-if="showAdd" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showAdd = false">
        <div class="w-[440px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-4">添加主机（SSH 手动方式）</h3>
          <div class="space-y-3">
            <div class="grid grid-cols-2 gap-3">
              <div><label class="label">主机名 *</label><input v-model="form.hostname" class="input" placeholder="web-01" /></div>
              <div><label class="label">IP 地址 *</label><input v-model="form.ip" class="input" placeholder="10.0.0.1" /></div>
            </div>
            <div><label class="label">归属业务组 *</label>
              <select v-model="form.group_id" class="input">
                <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}（{{ g.name }}）</option>
              </select>
            </div>
            <div><label class="label">标签（逗号分隔）</label><input v-model="form.tags" class="input" placeholder="core, mysql" /></div>
            <div class="grid grid-cols-3 gap-3">
              <div><label class="label">SSH 端口</label><input v-model="form.ssh_port" class="input" /></div>
              <div><label class="label">SSH 用户</label><input v-model="form.ssh_user" class="input" /></div>
              <div><label class="label">SSH 密码</label><input v-model="form.ssh_password" type="password" class="input" placeholder="自愈用" /></div>
            </div>
            <div v-if="sshTest" class="text-xs rounded-lg px-3 py-2 border"
                 :class="sshTest.success ? 'bg-emerald-50 border-emerald-300 text-emerald-600' : 'bg-rose-50 border-rose-300 text-rose-600'">
              {{ sshTest.message }} <span v-if="sshTest.output" class="text-sub">· {{ sshTest.output }}</span>
            </div>
            <div class="flex gap-2 pt-1">
              <button class="btn-ghost flex items-center gap-1.5" :disabled="sshTesting || !form.ip" @click="testSsh">
                <Wifi class="w-4 h-4" /> {{ sshTesting ? '测试中...' : '连接测试' }}
              </button>
              <button class="btn-primary flex-1" :disabled="!form.hostname || !form.ip || !form.group_id" @click="addServer">保存纳管</button>
              <button class="btn-ghost" @click="showAdd = false">取消</button>
            </div>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>
