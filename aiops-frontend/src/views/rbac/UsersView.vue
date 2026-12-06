<script setup>
import { onMounted, ref } from 'vue'
import { Plus, Users } from 'lucide-vue-next'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const auth = useAuthStore()
const users = ref([])
const roles = ref([])
const groups = ref([])
const showUserForm = ref(false)
const userForm = ref({ username: '', password: '', full_name: '', role_name: 'dev_viewer', group_ids: [] })

async function load() {
  const [u, r, g] = await Promise.all([api.get('/users'), api.get('/roles'), api.get('/groups')])
  users.value = u.data
  roles.value = r.data
  groups.value = g.data
}

async function changeUserRole(u, roleName) {
  await api.put(`/users/${u.id}`, { role_name: roleName })
  if (u.username === auth.user?.username) await auth.refreshMe()
  await load()
}

async function toggleGroupOnUser(u, gid) {
  const ids = u.group_ids.includes(gid) ? u.group_ids.filter((x) => x !== gid) : [...u.group_ids, gid]
  await api.put(`/users/${u.id}`, { group_ids: ids })
  if (u.username === auth.user?.username) await auth.refreshMe()
  await load()
}

async function createUser() {
  try {
    await api.post('/users', userForm.value)
    showUserForm.value = false
    userForm.value = { username: '', password: '', full_name: '', role_name: 'dev_viewer', group_ids: [] }
    await load()
  } catch (e) {
    alert(e.response?.data?.detail || '创建失败')
  }
}

async function removeUser(u) {
  if (!confirm(`删除用户 ${u.username}？`)) return
  try {
    await api.delete(`/users/${u.id}`)
    await load()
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
        <h2 class="text-lg font-semibold text-ink">账户管理</h2>
        <p class="text-xs text-sub mt-0.5">创建/禁用账号，分配角色与个人业务组数据权限</p>
      </div>
      <button class="btn-primary flex items-center gap-1.5" @click="showUserForm = true">
        <Plus class="w-4 h-4" /> 新建用户
      </button>
    </div>

    <div class="card overflow-hidden !p-0">
      <table class="w-full text-sm">
        <thead>
          <tr class="text-left text-xs text-sub border-b border-edge">
            <th class="px-4 py-3">用户</th>
            <th class="px-4 py-3">角色</th>
            <th class="px-4 py-3">个人数据权限（业务组）</th>
            <th class="px-4 py-3 w-16"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in users" :key="u.id" class="border-b border-edge hover:bg-subtle">
            <td class="px-4 py-3">
              <div class="flex items-center gap-2">
                <div class="w-7 h-7 rounded-full bg-subtle flex items-center justify-center">
                  <Users class="w-3.5 h-3.5 text-sub" />
                </div>
                <div>
                  <div class="text-ink">{{ u.full_name || u.username }}</div>
                  <div class="text-[11px] font-mono text-sub">@{{ u.username }}</div>
                </div>
              </div>
            </td>
            <td class="px-4 py-3">
              <select :value="u.role_name" @change="changeUserRole(u, $event.target.value)"
                      class="input !w-40 !py-1 text-xs">
                <option v-for="r in roles" :key="r.name" :value="r.name">{{ r.display_name }}</option>
              </select>
            </td>
            <td class="px-4 py-3">
              <div class="flex flex-wrap gap-1">
                <template v-if="u.role_name === 'super_admin'">
                  <span class="badge bg-amber-100 text-amber-600">ALL 全部业务组（随角色继承）</span>
                </template>
                <template v-else>
                  <button v-for="g in groups" :key="g.id"
                          class="badge cursor-pointer"
                          :class="u.group_ids.includes(g.id) ? 'bg-primary/10 text-primary' : 'bg-subtle text-muted'"
                          @click="toggleGroupOnUser(u, g.id)">
                    {{ g.name }}
                  </button>
                </template>
              </div>
            </td>
            <td class="px-4 py-3 text-right">
              <button v-if="u.role_name !== 'super_admin'" class="text-xs text-rose-600 hover:text-rose-600"
                      @click="removeUser(u)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 新建用户弹窗 -->
    <teleport to="body">
      <div v-if="showUserForm" class="fixed inset-0 bg-black/30 flex items-center justify-center z-50" @click.self="showUserForm = false">
        <div class="w-[400px] card !p-6">
          <h3 class="text-base font-semibold text-ink mb-4">新建用户</h3>
          <div class="space-y-3">
            <div class="grid grid-cols-2 gap-2">
              <div><label class="label">用户名 *</label><input v-model="userForm.username" class="input" /></div>
              <div><label class="label">密码 *</label><input v-model="userForm.password" class="input" type="password" /></div>
            </div>
            <div><label class="label">姓名</label><input v-model="userForm.full_name" class="input" /></div>
            <div><label class="label">角色</label>
              <select v-model="userForm.role_name" class="input">
                <option v-for="r in roles" :key="r.name" :value="r.name">{{ r.display_name }}</option>
              </select>
            </div>
            <div>
              <label class="label">业务组数据权限</label>
              <div class="flex flex-wrap gap-2">
                <label v-for="g in groups" :key="g.id" class="flex items-center gap-1.5 text-xs text-ink">
                  <input type="checkbox" :value="g.id" v-model="userForm.group_ids" class="accent-primary" />
                  {{ g.name }}
                </label>
              </div>
            </div>
            <div class="flex gap-2 pt-1">
              <button class="btn-primary flex-1" :disabled="!userForm.username || !userForm.password" @click="createUser">创建</button>
              <button class="btn-ghost" @click="showUserForm = false">取消</button>
            </div>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>
