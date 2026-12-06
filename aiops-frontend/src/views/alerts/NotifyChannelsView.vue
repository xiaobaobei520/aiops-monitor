<script setup>
import { computed, onMounted, ref } from 'vue'
import { Plus, Send } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const channels = ref([])
const loading = ref(true)
const showForm = ref(false)
const testResult = ref(null)
const testing = ref(null)
const canManage = computed(() => auth.can('alerts:manage'))

const form = ref({ name: '', channel_type: 'feishu', webhook_url: '', enabled: true, message_template: '' })

const TYPE_LABEL = { feishu: '飞书', dingtalk: '钉钉', wecom: '企业微信' }

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/alerts/notify-channels')
    channels.value = data
  } finally {
    loading.value = false
  }
}

async function createChannel() {
  try {
    await api.post('/alerts/notify-channels', form.value)
    showForm.value = false
    form.value = { name: '', channel_type: 'feishu', webhook_url: '', enabled: true, message_template: '' }
    load()
  } catch (e) {
    alert(e.response?.data?.detail || '创建失败')
  }
}

async function toggleChannel(c) {
  await api.post('/alerts/notify-channels', { ...c, enabled: !c.enabled })
  load()
}

async function testChannel(c) {
  testing.value = c.id
  testResult.value = null
  try {
    const { data } = await api.post('/alerts/notify-channels/test', {
      webhook_url: c.webhook_url, channel_type: c.channel_type,
      message: '【AIOps】这是一条来自通知渠道「' + c.name + '」的测试消息',
    })
    testResult.value = { id: c.id, ...data }
  } catch (e) {
    testResult.value = { id: c.id, ok: false, message: e.message }
  } finally {
    testing.value = null
  }
}

onMounted(load)
</script>

<template>
  <div>
    <div class="flex items-center justify-between mb-4">
      <div>
        <h2 class="text-lg font-semibold text-ink">通知渠道</h2>
        <p class="text-xs text-sub mt-0.5">
          配置飞书 / 钉钉 / 企业微信 Webhook，告警触发时按模板推送
          <span v-if="!canManage" class="text-amber-600 ml-1">（当前角色只读）</span>
        </p>
      </div>
      <button v-if="canManage" class="btn-primary flex items-center gap-1.5" @click="showForm = true">
        <Plus class="w-4 h-4" /> 新建渠道
      </button>
    </div>

    <div class="grid grid-cols-2 gap-4">
      <div v-for="c in channels" :key="c.id" class="card">
        <div class="flex items-center gap-2">
          <span class="badge bg-primary/10 text-primary">{{ TYPE_LABEL[c.channel_type] || c.channel_type }}</span>
          <span class="text-sm text-ink font-medium">{{ c.name }}</span>
          <span class="badge ml-auto" :class="c.enabled ? 'bg-emerald-100 text-emerald-600' : 'bg-subtle text-sub'">
            {{ c.enabled ? '启用中' : '已停用' }}
          </span>
        </div>
        <div class="mt-2 text-[11px] font-mono text-sub truncate" :title="c.webhook_url">
          Webhook: {{ c.webhook_url || '（未配置，仅记录不发送）' }}
        </div>
        <div class="mt-2 text-[11px] text-sub leading-relaxed">
          模板: <code class="text-sub">{{ c.message_template }}</code>
        </div>
        <div class="mt-2 text-[10px] text-muted">
          支持变量: <code v-pre>{{severity}} {{title}} {{hostname}} {{value}} {{threshold}}</code>
        </div>
        <div v-if="testResult?.id === c.id" class="mt-2 text-xs rounded-lg px-3 py-2 border"
             :class="testResult.ok ? 'bg-emerald-50 border-emerald-300 text-emerald-600' : 'bg-rose-50 border-rose-300 text-rose-600'">
          测试结果: {{ testResult.message }}
        </div>
        <div v-if="canManage" class="mt-3 flex gap-2">
          <button class="btn-ghost !py-1 text-xs flex items-center gap-1" :disabled="testing === c.id" @click="testChannel(c)">
            <Send class="w-3 h-3" /> {{ testing === c.id ? '发送中...' : '测试发送' }}
          </button>
          <button class="btn-ghost !py-1 text-xs" @click="toggleChannel(c)">{{ c.enabled ? '停用' : '启用' }}</button>
        </div>
      </div>
      <div v-if="!channels.length && !loading" class="col-span-2 card text-center text-sm text-sub py-10">
        暂无通知渠道
      </div>
    </div>

    <!-- 新建渠道弹窗 -->
    <teleport to="body">
      <div v-if="showForm" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showForm = false">
        <div class="w-[460px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-4">新建通知渠道</h3>
          <div class="space-y-3">
            <div class="grid grid-cols-2 gap-2">
              <div><label class="label">渠道名称 *</label><input v-model="form.name" class="input" placeholder="飞书值班群" /></div>
              <div><label class="label">类型</label>
                <select v-model="form.channel_type" class="input">
                  <option value="feishu">飞书</option><option value="dingtalk">钉钉</option><option value="wecom">企业微信</option>
                </select>
              </div>
            </div>
            <div><label class="label">Webhook URL</label><input v-model="form.webhook_url" class="input" placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/xxx" /></div>
            <div><label class="label">消息模板（支持变量占位）</label>
              <input v-model="form.message_template" class="input"
                     placeholder="[{{severity}}] {{title}} | 主机 {{hostname}} 当前值 {{value}} 超过阈值 {{threshold}}" />
            </div>
            <div class="flex gap-2 pt-1">
              <button class="btn-primary flex-1" :disabled="!form.name" @click="createChannel">创建</button>
              <button class="btn-ghost" @click="showForm = false">取消</button>
            </div>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>
