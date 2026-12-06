<script setup>
import { computed, onMounted, ref } from 'vue'
import { Plus, ShieldCheck, Trash2 } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const roles = ref([])
const groups = ref([])
const activeRole = ref(null)
const message = ref('')

const ALL_PERMS = [
  { key: 'dashboard:view', label: '查看大盘' },
  { key: 'servers:view', label: '查看主机' },
  { key: 'servers:manage', label: '管理主机(增删改)' },
  { key: 'alerts:view', label: '查看告警' },
  { key: 'alerts:manage', label: '管理告警(认领/自愈/规则)' },
  { key: 'rbac:manage', label: '权限管理' },
]

// 系统内置角色（不可删除）
const BUILTIN = ['super_admin', 'ops_lead', 'dev_viewer']
const isBuiltin = (name) => BUILTIN.includes(name)

async function load() {
  const [r, g] = await Promise.all([api.get('/roles'), api.get('/groups')])
  roles.value = r.data
  groups.value = g.data
  if (!activeRole.value && r.data.length) activeRole.value = r.data.find((x) => x.name === 'ops_lead') || r.data[0]
}

// ---------- 新建角色 ----------
const showCreate = ref(false)
const creating = ref(false)
const form = ref({ name: '', display_name: '', description: '', permissions: [], group_ids: [] })
const createError = ref('')

function openCreate() {
  form.value = { name: '', display_name: '', description: '', permissions: ['dashboard:view', 'servers:view', 'alerts:view'], group_ids: [] }
  createError.value = ''
  showCreate.value = true
}

function toggleFormPerm(pk) {
  form.value.permissions = form.value.permissions.includes(pk)
    ? form.value.permissions.filter((x) => x !== pk)
    : [...form.value.permissions, pk]
}

function toggleFormGroup(gid) {
  form.value.group_ids = form.value.group_ids.includes(gid)
    ? form.value.group_ids.filter((x) => x !== gid)
    : [...form.value.group_ids, gid]
}

// 快捷模板
function applyTemplate(t) {
  if (t === 'readonly') {
    form.value.permissions = ['dashboard:view', 'servers:view', 'alerts:view']
  } else if (t === 'ops') {
    form.value.permissions = ['dashboard:view', 'servers:view', 'servers:manage', 'alerts:view', 'alerts:manage']
  } else if (t === 'admin') {
    form.value.permissions = ALL_PERMS.map((p) => p.key)
  }
}

async function createRole() {
  creating.value = true
  createError.value = ''
  try {
    const { data } = await api.post('/roles', form.value)
    showCreate.value = false
    message.value = ''
    await load()
    activeRole.value = roles.value.find((r) => r.id === data.id) || null
  } catch (e) {
    createError.value = e.response?.data?.detail || '创建失败'
  } finally {
    creating.value = false
  }
}

async function deleteRole(r) {
  if (!confirm(`确认删除角色「${r.display_name}」？`)) return
  try {
    await api.delete(`/roles/${r.id}`)
    if (activeRole.value?.id === r.id) activeRole.value = null
    message.value = ''
    await load()
  } catch (e) {
    message.value = e.response?.data?.detail || '删除失败'
    setTimeout(() => (message.value = ''), 4000)
  }
}

async function togglePermOnRole(pk) {
  const perms = activeRole.value.permissions.includes(pk)
    ? activeRole.value.permissions.filter((x) => x !== pk)
    : [...activeRole.value.permissions, pk]
  try {
    await api.put(`/roles/${activeRole.value.id}`, { permissions: perms })
    message.value = ''
    await load()
    if (activeRole.value.name === auth.user?.role_name) await auth.refreshMe()
  } catch (e) {
    message.value = e.response?.data?.detail || '修改失败'
  }
}

async function toggleGroupOnRole(gid) {
  const ids = activeRole.value.group_ids.includes(gid)
    ? activeRole.value.group_ids.filter((x) => x !== gid)
    : [...activeRole.value.group_ids, gid]
  try {
    await api.put(`/roles/${activeRole.value.id}`, { group_ids: ids })
    message.value = ''
    await load()
  } catch (e) {
    message.value = e.response?.data?.detail || '修改失败'
  }
}

const canManage = computed(() => auth.can('rbac:manage'))

// ---------- 编辑已有角色的数据权限 ----------
const showEditPerms = ref(false)
const editPerms = ref({ role: null, group_ids: [], saving: false })

function groupName(gid) {
  const g = groups.value.find((x) => x.id === gid)
  return g ? g.name : `业务组#${gid}`
}

function authorizedNames(role) {
  if (role.is_super) return '全部业务组（ALL）'
  if (!role.group_ids.length) return '未授权任何业务组'
  return role.group_ids.map(groupName).join('、')
}

function openEditPerms(role) {
  if (role.is_super) return
  editPerms.value = { role, group_ids: [...role.group_ids], saving: false }
  showEditPerms.value = true
}

function toggleEditGroup(gid) {
  const ids = editPerms.value.group_ids
  editPerms.value.group_ids = ids.includes(gid)
    ? ids.filter((x) => x !== gid)
    : [...ids, gid]
}

async function saveEditPerms() {
  editPerms.value.saving = true
  try {
    await api.put(`/roles/${editPerms.value.role.id}`, { group_ids: editPerms.value.group_ids })
    showEditPerms.value = false
    message.value = ''
    await load()
    if (editPerms.value.role.name === auth.user?.role_name) await auth.refreshMe()
  } catch (e) {
    message.value = e.response?.data?.detail || '保存失败'
  } finally {
    editPerms.value.saving = false
  }
}

onMounted(load)
</script>

<template>
  <div>
    <div class="flex items-center justify-between mb-4">
      <div>
        <h2 class="text-lg font-semibold text-ink">角色管理</h2>
        <p class="text-xs text-sub mt-0.5">
          管理角色定义与功能权限（菜单/按钮级）；业务组数据权限请在「数据权限管理」页配置
        </p>
      </div>
      <button v-if="canManage" class="btn-primary flex items-center gap-1.5" @click="openCreate">
        <Plus class="w-4 h-4" /> 添加角色
      </button>
    </div>
    <div v-if="message" class="mb-3 text-xs text-rose-600 bg-rose-50 border border-rose-300 rounded-lg px-3 py-2">{{ message }}</div>

    <div class="grid grid-cols-12 gap-4">
      <!-- 角色列表 -->
      <div class="col-span-4 card">
        <h3 class="text-sm font-medium text-ink mb-3 flex items-center gap-2"><ShieldCheck class="w-4 h-4" /> 角色（{{ roles.length }}）</h3>
        <div class="space-y-1.5">
          <button v-for="r in roles" :key="r.id" @click="activeRole = r"
                  class="w-full text-left px-3 py-2.5 rounded-lg border transition-colors relative group"
                  :class="activeRole?.id === r.id ? 'border-primary/40 bg-primary/10' : 'border-edge bg-subtle hover:bg-subtle'">
            <div class="flex items-center justify-between pr-6">
              <span class="text-sm text-ink">{{ r.display_name }}</span>
              <span class="badge font-mono text-sub bg-subtle border border-edge">{{ r.name }}</span>
            </div>
            <div class="text-[11px] text-sub mt-0.5">{{ r.description }}</div>
        <div class="text-[11px] mt-1">
          <span class="text-muted">功能权限</span>
          <span class="text-primary ml-1">{{ r.permissions.length }} 项</span>
          <span class="text-muted ml-2">数据权限</span>
          <span class="ml-1" :class="r.is_super ? 'text-amber-600' : 'text-primary'">
            {{ r.is_super ? '全部业务组' : r.group_ids.length + ' 组' }}
          </span>
          <button
            v-if="canManage && !r.is_super"
            class="ml-1.5 text-primary hover:text-primaryHover underline decoration-dotted underline-offset-2"
            @click.stop="openEditPerms(r)"
          >编辑</button>
        </div>
        <div class="text-[11px] text-muted mt-0.5 truncate" :title="authorizedNames(r)">
          可见：{{ authorizedNames(r) }}
        </div>
            <!-- 删除（仅自定义角色） -->
            <span
              v-if="canManage && !isBuiltin(r.name)"
              class="absolute right-2 top-2 hidden group-hover:flex text-rose-500 hover:text-rose-600 cursor-pointer"
              title="删除该自定义角色"
              @click.stop="deleteRole(r)"
            >
              <Trash2 class="w-3.5 h-3.5" />
            </span>
          </button>
        </div>
        <div class="mt-3 text-[11px] text-muted leading-relaxed">
          内置角色（超管/组长/研发）不可删除；自定义角色悬停后可删除，且有用户绑定时需先调整。
        </div>
      </div>

      <!-- 功能权限矩阵 -->
      <div class="col-span-8 card" v-if="activeRole">
        <h3 class="text-sm font-medium text-ink mb-1">
          功能权限矩阵 · <span class="text-primary">{{ activeRole.display_name }}</span>
          <span v-if="activeRole.name === 'super_admin'" class="text-[11px] text-amber-600">（超管恒为全集，不可修改）</span>
        </h3>
        <p class="text-[11px] text-sub mb-3">
          勾选实时生效：控制该角色可见的菜单与可执行的按钮操作
        </p>
        <div class="grid grid-cols-2 gap-2">
          <label v-for="p in ALL_PERMS" :key="p.key"
                 class="flex items-center justify-between px-3 py-2.5 rounded-lg bg-subtle border border-edge cursor-pointer">
            <span class="text-xs">
              <span class="text-ink">{{ p.label }}</span>
              <span class="font-mono text-muted ml-1.5">{{ p.key }}</span>
            </span>
            <input type="checkbox" :checked="activeRole.permissions.includes(p.key)"
                   :disabled="activeRole.name === 'super_admin'"
                   @change="togglePermOnRole(p.key)" class="accent-primary w-4 h-4" />
          </label>
        </div>

        <!-- 数据权限快捷配置 -->
        <div class="mt-4 pt-3 border-t border-edge" v-if="activeRole.name !== 'super_admin'">
          <div class="text-xs text-sub mb-2">
            业务组数据权限（勾选 = 可见该组主机/指标/告警，勾选即时生效）
            <button class="ml-2 text-primary hover:text-primaryHover underline decoration-dotted underline-offset-2"
                    @click="openEditPerms(activeRole)">在弹窗中编辑</button>
          </div>
          <div class="flex flex-wrap gap-2">
            <button v-for="g in groups" :key="g.id"
                    class="badge cursor-pointer px-2.5 py-1"
                    :class="activeRole.group_ids.includes(g.id)
                      ? 'bg-primary/10 text-primary border border-primary/40'
                      : 'bg-white text-muted border border-edge'"
                    @click="toggleGroupOnRole(g.id)">
              {{ g.name }} {{ activeRole.group_ids.includes(g.id) ? '✓' : '+' }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 新建角色弹窗 -->
    <teleport to="body">
      <div v-if="showCreate" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showCreate = false">
        <div class="w-[520px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-1">添加角色</h3>
          <p class="text-xs text-sub mb-4">定义角色标识与功能权限，并分配业务组数据权限</p>
          <div class="space-y-3">
            <div class="grid grid-cols-2 gap-3">
              <div>
                <label class="label">角色标识 *（英文小写，如 sre_viewer）</label>
                <input v-model="form.name" class="input font-mono" placeholder="sre_viewer" />
              </div>
              <div>
                <label class="label">显示名称</label>
                <input v-model="form.display_name" class="input" placeholder="SRE 值班观察员" />
              </div>
            </div>
            <div><label class="label">描述</label><input v-model="form.description" class="input" placeholder="只读观察巡检场景" /></div>

            <!-- 快捷模板 -->
            <div>
              <label class="label">快捷权限模板</label>
              <div class="flex gap-2">
                <button class="btn-ghost !py-1 text-xs" @click="applyTemplate('readonly')">只读查看</button>
                <button class="btn-ghost !py-1 text-xs" @click="applyTemplate('ops')">运维操作</button>
                <button class="btn-ghost !py-1 text-xs" @click="applyTemplate('admin')">全部权限</button>
                <button class="btn-ghost !py-1 text-xs" @click="form.permissions = []">清空</button>
              </div>
            </div>

            <!-- 功能权限 -->
            <div>
              <label class="label">功能权限（{{ form.permissions.length }} / {{ ALL_PERMS.length }}）</label>
              <div class="grid grid-cols-2 gap-2">
                <label v-for="p in ALL_PERMS" :key="p.key"
                       class="flex items-center justify-between px-3 py-2 rounded-lg bg-subtle border border-edge cursor-pointer">
                  <span class="text-xs">
                    <span class="text-ink">{{ p.label }}</span>
                    <span class="font-mono text-muted ml-1">{{ p.key }}</span>
                  </span>
                  <input type="checkbox" :checked="form.permissions.includes(p.key)"
                         @change="toggleFormPerm(p.key)" class="accent-primary w-4 h-4" />
                </label>
              </div>
            </div>

            <!-- 数据权限 -->
            <div>
              <label class="label">业务组数据权限（勾选 = 可见该组主机/指标/告警）</label>
              <div class="flex flex-wrap gap-2">
                <label v-for="g in groups" :key="g.id"
                       class="flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border cursor-pointer transition-colors"
                       :class="form.group_ids.includes(g.id)
                         ? 'border-primary/40 bg-primary/5 text-primary'
                         : 'border-edge bg-white text-sub'">
                  <input type="checkbox" :checked="form.group_ids.includes(g.id)"
                         @change="toggleFormGroup(g.id)" class="accent-primary w-3.5 h-3.5" />
                  {{ g.name }}（{{ g.code }}）
                </label>
              </div>
            </div>

            <div v-if="createError" class="text-xs text-rose-600 bg-rose-50 border border-rose-200 rounded-md px-3 py-2">
              {{ createError }}
            </div>

            <div class="flex gap-2 pt-1">
              <button class="btn-primary flex-1" :disabled="!form.name || creating" @click="createRole">
                {{ creating ? '创建中...' : '创建角色' }}
              </button>
              <button class="btn-ghost" @click="showCreate = false">取消</button>
            </div>
          </div>
        </div>
      </div>
    </teleport>
    <!-- 编辑数据权限弹窗 -->
    <teleport to="body">
      <div v-if="showEditPerms" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showEditPerms = false">
        <div class="w-[440px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-1">
            编辑数据权限 · {{ editPerms.role?.display_name }}
          </h3>
          <p class="text-xs text-sub mb-4">
            勾选该角色可见的业务组，保存后其主机列表、监控大盘、告警事件将按此范围过滤
          </p>
          <div class="space-y-2">
            <label v-for="g in groups" :key="g.id"
                   class="flex items-center justify-between px-3 py-2.5 rounded-lg bg-subtle border cursor-pointer transition-colors"
                   :class="editPerms.group_ids.includes(g.id) ? 'border-primary/40 bg-primary/5' : 'border-edge'">
              <span class="text-xs">
                <span class="text-ink font-medium">{{ g.name }}</span>
                <span class="font-mono text-muted ml-1.5">{{ g.code }}</span>
                <span v-if="g.description" class="text-muted ml-2">{{ g.description }}</span>
              </span>
              <input type="checkbox" :checked="editPerms.group_ids.includes(g.id)"
                     @change="toggleEditGroup(g.id)" class="accent-primary w-4 h-4" />
            </label>
            <div v-if="!editPerms.group_ids.length" class="text-[11px] text-amber-600 bg-amber-50 border border-amber-200 rounded-md px-3 py-2">
              ⚠ 未勾选任何业务组：该角色将看不到任何主机与告警数据
            </div>
          </div>
          <div class="flex gap-2 pt-4">
            <button class="btn-primary flex-1" :disabled="editPerms.saving" @click="saveEditPerms">
              {{ editPerms.saving ? '保存中...' : '保存数据权限' }}
            </button>
            <button class="btn-ghost" @click="showEditPerms = false">取消</button>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>
