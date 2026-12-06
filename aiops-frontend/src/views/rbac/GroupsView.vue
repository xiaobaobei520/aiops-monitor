<script setup>
import { onMounted, ref } from 'vue'
import { Building2, Plus } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const groups = ref([])
const roles = ref([])
const users = ref([])
const showForm = ref(false)
const form = ref({ code: '', name: '', description: '' })
const message = ref('')

async function load() {
  const [g, r, u] = await Promise.all([api.get('/groups'), api.get('/roles'), api.get('/users')])
  groups.value = g.data
  roles.value = r.data
  users.value = u.data
}

async function createGroup() {
  try {
    await api.post('/groups', form.value)
    showForm.value = false
    form.value = { code: '', name: '', description: '' }
    await load()
  } catch (e) {
    message.value = e.response?.data?.detail || '创建失败'
    setTimeout(() => (message.value = ''), 3000)
  }
}

// ---------- 编辑已有业务组（中文名称/描述） ----------
const showEdit = ref(false)
const editForm = ref({ id: null, code: '', name: '', description: '' })

function openEdit(g) {
  editForm.value = { id: g.id, code: g.code, name: g.name, description: g.description }
  showEdit.value = true
}

async function saveEdit() {
  try {
    await api.put(`/groups/${editForm.value.id}`, {
      name: editForm.value.name,
      description: editForm.value.description,
    })
    showEdit.value = false
    message.value = ''
    await load()
  } catch (e) {
    message.value = e.response?.data?.detail || '保存失败'
    setTimeout(() => (message.value = ''), 3000)
  }
}

async function toggleRoleGroup(gid) {
  const g = groups.value.find((x) => x.id === gid)
  if (!g) return
  g._showRoles = !g._showRoles
}

async function toggleGroupOnRole(role, gid) {
  const ids = role.group_ids.includes(gid)
    ? role.group_ids.filter((x) => x !== gid)
    : [...role.group_ids, gid]
  try {
    await api.put(`/roles/${role.id}`, { group_ids: ids })
    message.value = ''
    await load()
  } catch (e) {
    message.value = e.response?.data?.detail || '修改失败'
  }
}

async function toggleGroupOnUser(u, gid) {
  const ids = u.group_ids.includes(gid)
    ? u.group_ids.filter((x) => x !== gid)
    : [...u.group_ids, gid]
  await api.put(`/users/${u.id}`, { group_ids: ids })
  if (u.username === auth.user?.username) await auth.refreshMe()
  await load()
}

onMounted(load)
</script>

<template>
  <div>
    <div class="flex items-center justify-between mb-4">
      <div>
        <h2 class="text-lg font-semibold text-ink">数据权限管理</h2>
        <p class="text-xs text-sub mt-0.5">
          维护业务组，并集中配置「角色 ↔ 业务组」「用户 ↔ 业务组」的行级数据授权
        </p>
      </div>
      <button class="btn-primary flex items-center gap-1.5" @click="showForm = true">
        <Plus class="w-4 h-4" /> 新建业务组
      </button>
    </div>
    <div v-if="message" class="mb-3 text-xs text-rose-600 bg-rose-50 border border-rose-300 rounded-lg px-3 py-2">{{ message }}</div>

    <div class="space-y-4">
      <div v-for="g in groups" :key="g.id" class="card">
        <div class="flex items-center gap-2">
          <div class="w-8 h-8 rounded-lg bg-primary/10 flex items-center justify-center">
            <Building2 class="w-4 h-4 text-primary" />
          </div>
          <div>
            <div class="text-sm text-ink font-medium">{{ g.name }}</div>
            <div class="text-[11px] text-sub">{{ g.description || '—' }}</div>
          </div>
          <span class="badge bg-subtle text-sub font-mono ml-2">{{ g.code }}</span>
          <button v-if="auth.can('rbac:manage')" class="btn-ghost !py-1 !px-2 text-xs ml-auto"
                  @click="openEdit(g)">编辑</button>
        </div>

        <!-- 角色 → 业务组授权 -->
        <div class="mt-3 pt-3 border-t border-edge">
          <div class="text-xs text-sub mb-2">角色授权（勾选 = 该角色可见此业务组数据）</div>
          <div class="flex flex-wrap gap-2">
            <template v-for="r in roles" :key="r.id">
              <button v-if="r.name !== 'super_admin'"
                      class="badge cursor-pointer px-2.5 py-1"
                      :class="r.group_ids.includes(g.id)
                        ? 'bg-primary/10 text-primary border border-primary/40'
                        : 'bg-subtle text-muted border border-transparent'"
                      @click="toggleGroupOnRole(r, g.id)">
                {{ r.display_name }} {{ r.group_ids.includes(g.id) ? '✓' : '+' }}
              </button>
              <span v-else class="badge bg-amber-100 text-amber-600 px-2.5 py-1">超级管理员（永久可见全部业务组）</span>
            </template>
          </div>
        </div>

        <!-- 用户 → 业务组授权 -->
        <div class="mt-3 pt-3 border-t border-edge">
          <div class="text-xs text-sub mb-2">账户授权（勾选 = 该账户可见此业务组数据）</div>
          <div class="flex flex-wrap gap-2">
            <template v-for="u in users" :key="u.id">
              <button v-if="u.role_name !== 'super_admin'"
                      class="badge cursor-pointer px-2.5 py-1 font-mono"
                      :class="u.group_ids.includes(g.id)
                        ? 'bg-violet-100 text-violet-600 border border-violet-600/40'
                        : 'bg-subtle text-muted border border-transparent'"
                      @click="toggleGroupOnUser(u, g.id)">
                @{{ u.username }} {{ u.group_ids.includes(g.id) ? '✓' : '+' }}
              </button>
              <span v-else class="badge bg-amber-100 text-amber-600 px-2.5 py-1 font-mono">@{{ u.username }}（继承 ALL）</span>
            </template>
          </div>
        </div>
      </div>
    </div>

    <!-- 新建业务组弹窗 -->
    <teleport to="body">
      <div v-if="showForm" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showForm = false">
        <div class="w-[400px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-4">新建业务组</h3>
          <div class="space-y-3">
            <div><label class="label">组标识 code *（英文，如 core-trade）</label><input v-model="form.code" class="input" /></div>
            <div><label class="label">组名称 *</label><input v-model="form.name" class="input" placeholder="核心交易组" /></div>
            <div><label class="label">描述</label><input v-model="form.description" class="input" /></div>
            <div class="flex gap-2 pt-1">
              <button class="btn-primary flex-1" :disabled="!form.code || !form.name" @click="createGroup">创建</button>
              <button class="btn-ghost" @click="showForm = false">取消</button>
            </div>
          </div>
        </div>
      </div>
    </teleport>

    <!-- 编辑业务组弹窗 -->
    <teleport to="body">
      <div v-if="showEdit" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showEdit = false">
        <div class="w-[400px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-1">编辑业务组</h3>
          <p class="text-xs text-sub mb-4">
            标识 <code class="font-mono text-primary">{{ editForm.code }}</code> 不可修改；修改名称/描述后全站显示同步更新
          </p>
          <div class="space-y-3">
            <div><label class="label">组名称（中文）*</label><input v-model="editForm.name" class="input" placeholder="核心交易组" /></div>
            <div><label class="label">描述</label><input v-model="editForm.description" class="input" placeholder="核心交易链路服务" /></div>
            <div class="flex gap-2 pt-1">
              <button class="btn-primary flex-1" :disabled="!editForm.name" @click="saveEdit">保存修改</button>
              <button class="btn-ghost" @click="showEdit = false">取消</button>
            </div>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>
