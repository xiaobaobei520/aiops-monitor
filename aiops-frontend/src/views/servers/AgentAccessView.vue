<script setup>
import { onMounted, ref } from 'vue'
import { Copy, Terminal } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const groups = ref([])
const installGroup = ref(null)
const installResult = ref(null)
const canManage = ref(false)

async function load() {
  const { data } = await api.get('/groups')
  groups.value = data
  if (!installGroup.value && data.length) installGroup.value = data[0].id
  canManage.value = auth.can('servers:manage')
}

async function genInstallCommand() {
  if (!installGroup.value) return
  const { data } = await api.post('/servers/install-token', { group_id: installGroup.value })
  installResult.value = data
}

function groupNameByCode(code) {
  const g = groups.value.find((x) => x.code === code)
  return g ? g.name : code
}

function copyText(t) {
  navigator.clipboard?.writeText(t)
  alert('已复制到剪贴板')
}

onMounted(load)
</script>

<template>
  <div>
    <div class="mb-4">
      <h2 class="text-lg font-semibold text-ink">Agent 接入</h2>
      <p class="text-xs text-sub mt-0.5">
        选择归属业务组生成一键安装命令；Agent 首次携带 Token 启动将自动注册入库并开始心跳上报
        <span v-if="!canManage" class="text-amber-600 ml-1">（当前角色只读）</span>
      </p>
    </div>

    <div class="grid grid-cols-12 gap-4">
      <!-- 生成安装命令 -->
      <div class="col-span-7 card">
        <h3 class="text-sm font-medium text-ink mb-3 flex items-center gap-2">
          <Terminal class="w-4 h-4 text-sub" /> 一键安装命令生成
        </h3>
        <label class="label">归属业务组</label>
        <div class="flex gap-2 mb-2">
          <select v-model="installGroup" class="input flex-1" :disabled="!canManage">
            <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}（{{ g.name }}）</option>
          </select>
          <button class="btn-primary" :disabled="!installGroup || !canManage" @click="genInstallCommand">生成</button>
        </div>

        <template v-if="installResult">
          <div class="mt-4">
            <div class="flex items-center justify-between mb-1.5">
              <span class="label !mb-0">方式一 · curl 一键安装（推荐）</span>
              <button class="text-xs text-primary flex items-center gap-1" @click="copyText(installResult.install_command)">
                <Copy class="w-3 h-3" /> 复制
              </button>
            </div>
            <pre class="bg-subtle border border-edge rounded-lg p-3 text-[11px] text-emerald-600 overflow-auto whitespace-pre-wrap">{{ installResult.install_command }}</pre>

            <div class="flex items-center justify-between mb-1.5 mt-3">
              <span class="label !mb-0">方式二 · 手动运行（备用）</span>
              <button class="text-xs text-primary flex items-center gap-1" @click="copyText(installResult.manual_command)">
                <Copy class="w-3 h-3" /> 复制
              </button>
            </div>
            <pre class="bg-subtle border border-edge rounded-lg p-3 text-[11px] text-ink overflow-auto whitespace-pre-wrap">{{ installResult.manual_command }}</pre>

            <div class="mt-3 text-[11px] text-sub leading-relaxed">
              本页 Token 仅绑定业务组 <b class="text-primary">{{ groupNameByCode(installResult.group_code) }}</b>，
              Agent 注册后自动归属该组并按组应用行级数据权限。
            </div>
          </div>
        </template>
        <div v-else class="mt-6 text-sm text-sub">选择业务组后点击「生成」</div>
      </div>

      <!-- 部署说明 -->
      <div class="col-span-5 space-y-4">
        <div class="card">
          <h3 class="text-sm font-medium text-ink mb-3">Agent 部署要求</h3>
          <ul class="text-xs text-sub space-y-2 leading-relaxed list-disc pl-4">
            <li>Python 3.8+，仅依赖 <code class="text-primary">psutil</code> 与 <code class="text-primary">requests</code></li>
            <li>目标机需能访问后端 <code class="text-primary">http://&lt;后端地址&gt;:8000</code></li>
            <li>每 10 秒心跳上报一次 CPU / 内存 / 磁盘分区 / 网络吞吐 / Top5 进程 / 错误日志</li>
            <li>超过 30 秒无心跳将自动标记离线并触发 P1 告警</li>
            <li>守护模式：<code class="text-primary">python3 monitor_agent.py --daemon</code></li>
          </ul>
        </div>
        <div class="card">
          <h3 class="text-sm font-medium text-ink mb-3">自动注册流程</h3>
          <div class="space-y-2 text-xs">
            <div class="flex gap-2 items-start"><span class="badge bg-primary/10 text-primary">1</span><span class="text-sub">前端选择业务组生成安装 Token</span></div>
            <div class="flex gap-2 items-start"><span class="badge bg-primary/10 text-primary">2</span><span class="text-sub">Agent 携带 Token 调用 <code class="text-primary">/agent/register</code></span></div>
            <div class="flex gap-2 items-start"><span class="badge bg-primary/10 text-primary">3</span><span class="text-sub">后端自动创建主机记录并换取稳定 agent_token</span></div>
            <div class="flex gap-2 items-start"><span class="badge bg-primary/10 text-primary">4</span><span class="text-sub">Agent 持久化 Token，进入心跳循环开始上报</span></div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
