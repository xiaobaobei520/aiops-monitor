<script setup>
import { computed, onMounted, ref } from 'vue'
import { Plus } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const rules = ref([])
const loading = ref(true)
const showForm = ref(false)
const canManage = computed(() => auth.can('alerts:manage'))

const SEV_CLASS = {
  P1: 'bg-rose-100 text-rose-600 border-rose-200',
  P2: 'bg-amber-100 text-amber-600 border-amber-600/40',
  P3: 'bg-sky-100 text-sky-600 border-sky-600/40',
}
const METRIC_LABEL = { cpu_usage: 'CPU使用率', mem_usage: '内存使用率', disk_usage: '磁盘使用率' }
const SEV_TIP = { P1: 'P1 紧急：需立即处理', P2: 'P2 重要：尽快处理', P3: 'P3 提示：可择期处理' }

const form = ref({
  name: '', metric: 'cpu_usage', op: '>', threshold: 85, consecutive: 2,
  severity: 'P2', group_id: null, match_tags: '', heal_command: '', heal_description: '',
})

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/alerts/rules')
    rules.value = data
  } finally {
    loading.value = false
  }
}

async function createRule() {
  try {
    await api.post('/alerts/rules', {
      ...form.value,
      threshold: Number(form.value.threshold),
      consecutive: Number(form.value.consecutive),
      group_id: form.value.group_id || null,
      match_tags: form.value.match_tags ? form.value.match_tags.split(',').map((t) => t.trim()) : [],
    })
    showForm.value = false
    form.value = { name: '', metric: 'cpu_usage', op: '>', threshold: 85, consecutive: 2,
                   severity: 'P2', group_id: null, match_tags: '', heal_command: '', heal_description: '' }
    load()
  } catch (e) {
    alert(e.response?.data?.detail || '创建规则失败')
  }
}

async function toggleRule(r) {
  await api.put(`/alerts/rules/${r.id}`, { enabled: !r.enabled })
  load()
}

async function deleteRule(r) {
  if (!confirm(`删除规则「${r.name}」？`)) return
  try {
    await api.delete(`/alerts/rules/${r.id}`)
    load()
  } catch (e) {
    alert(e.response?.data?.detail || '删除失败')
  }
}

onMounted(load)
</script>

<template>
  <div>
    <div class="flex items-center justify-between mb-4">
      <div>
        <h2 class="text-lg font-semibold text-ink">告警规则</h2>
        <p class="text-xs text-sub mt-0.5">
          按业务组或主机标签配置阈值规则，支持绑定自愈预案命令
          <span v-if="!canManage" class="text-amber-600 ml-1">（当前角色只读）</span>
        </p>
      </div>
      <button v-if="canManage" class="btn-primary flex items-center gap-1.5" @click="showForm = true">
        <Plus class="w-4 h-4" /> 新建规则
      </button>
    </div>

    <div class="grid grid-cols-2 gap-4">
      <div v-for="r in rules" :key="r.id" class="card">
        <div class="flex items-center gap-2">
          <span class="badge border" :class="SEV_CLASS[r.severity]" :title="SEV_TIP[r.severity]">{{ r.severity }}</span>
          <span class="text-sm text-ink font-medium">{{ r.name }}</span>
          <div class="ml-auto flex gap-1.5">
            <button v-if="canManage" class="text-xs px-2 py-0.5 rounded"
                    :class="r.enabled ? 'text-emerald-600' : 'text-muted'"
                    :disabled="r.metric === 'offline'" @click="toggleRule(r)">
              {{ r.enabled ? '启用中' : '已停用' }}
            </button>
            <button v-if="canManage && r.metric !== 'offline'" class="btn-danger !px-2 !py-0.5 text-xs"
                    @click="deleteRule(r)">删除</button>
          </div>
        </div>
        <div class="mt-2 text-xs font-mono text-primary">
          {{ METRIC_LABEL[r.metric] || r.metric }} {{ r.op }} {{ r.threshold }}% · 连续 {{ r.consecutive }} 次上报触发
        </div>
        <div class="mt-1.5 text-[11px] text-sub">
          作用范围: {{ r.group?.name || (r.match_tags?.length ? '标签 ' + r.match_tags.join(' / ') : '全局规则') }}
        </div>
        <div v-if="r.heal_command" class="mt-2 px-2.5 py-2 rounded-lg bg-emerald-50 border border-emerald-200">
          <div class="text-[11px] text-emerald-600 font-medium">⚡ 自愈预案: {{ r.heal_description || '（未填写说明）' }}</div>
          <div class="text-[11px] font-mono text-sub mt-1 truncate" :title="r.heal_command">$ {{ r.heal_command }}</div>
        </div>
        <div v-else class="mt-2 text-[11px] text-muted">未绑定自愈预案</div>
      </div>
      <div v-if="!rules.length && !loading" class="col-span-2 card text-center text-sm text-sub py-10">
        暂无告警规则
      </div>
    </div>

    <!-- 新建规则弹窗 -->
    <teleport to="body">
      <div v-if="showForm" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showForm = false">
        <div class="w-[480px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-4">新建告警规则</h3>
          <div class="space-y-3">
            <div><label class="label">规则名称 *</label><input v-model="form.name" class="input" placeholder="CPU 使用率过高" /></div>
            <div class="grid grid-cols-4 gap-2">
              <div><label class="label">指标</label>
                <select v-model="form.metric" class="input">
                  <option value="cpu_usage">CPU%</option><option value="mem_usage">内存%</option><option value="disk_usage">磁盘%</option>
                </select>
              </div>
              <div><label class="label">比较</label>
                <select v-model="form.op" class="input"><option>&gt;</option><option>&gt;=</option><option>&lt;</option><option>&lt;=</option></select>
              </div>
              <div><label class="label">阈值%</label><input v-model="form.threshold" class="input" /></div>
              <div><label class="label">连续次数</label><input v-model="form.consecutive" class="input" /></div>
            </div>
            <div class="grid grid-cols-2 gap-2">
              <div><label class="label">级别</label>
                <select v-model="form.severity" class="input"><option>P1</option><option>P2</option><option>P3</option></select>
              </div>
              <div><label class="label">作用业务组(可空=全局)</label>
                <select v-model="form.group_id" class="input">
                  <option :value="null">全局</option>
                  <option v-for="g in (auth.user?.groups || [])" :key="g.id" :value="g.id">{{ g.name }}</option>
                </select>
              </div>
            </div>
            <div><label class="label">匹配主机标签(可空)</label><input v-model="form.match_tags" class="input" placeholder="java, mysql" /></div>
            <div><label class="label">自愈脚本命令</label><input v-model="form.heal_command" class="input" placeholder="rm -f /var/log/app/*.log.1" /></div>
            <div><label class="label">自愈说明</label><input v-model="form.heal_description" class="input" placeholder="清理滚动日志" /></div>
            <div class="flex gap-2 pt-1">
              <button class="btn-primary flex-1" :disabled="!form.name" @click="createRule">创建规则</button>
              <button class="btn-ghost" @click="showForm = false">取消</button>
            </div>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>
