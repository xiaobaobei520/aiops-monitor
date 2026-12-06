import { defineStore } from 'pinia'
import api from '../api'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem('aiops_token') || '',
    user: JSON.parse(localStorage.getItem('aiops_user') || 'null'),
    demoAccounts: [
      { username: 'admin', password: '123456', label: '超级管理员 admin', desc: '全部 3 个业务组 · 全部读写权限' },
      { username: 'ops_lead', password: '123456', label: '运维组长 ops_lead', desc: 'core-trade + infra-mid' },
      { username: 'dev_mall', password: '123456', label: '电商研发 dev_mall', desc: '仅 mall-app · 只读' },
    ],
  }),
  getters: {
    isLoggedIn: (s) => !!s.token && !!s.user,
    isSuper: (s) => s.user?.is_super === true,
    can: (s) => (perm) => (s.user?.permissions || []).includes(perm),
  },
  actions: {
    async login(username, password) {
      const { data } = await api.post('/auth/login', { username, password })
      this.token = data.access_token
      this.user = data.user
      localStorage.setItem('aiops_token', this.token)
      localStorage.setItem('aiops_user', JSON.stringify(this.user))
      return data
    },
    async refreshMe() {
      const { data } = await api.get('/auth/me')
      this.user = data
      localStorage.setItem('aiops_user', JSON.stringify(this.user))
    },
    async switchDemo(username) {
      // 「快速切换演示账号」：用预置密码重新登录，实现全站数据权限实时刷新
      const acc = this.demoAccounts.find((a) => a.username === username)
      if (!acc) throw new Error('未知演示账号')
      return this.login(acc.username, acc.password)
    },
    logout() {
      this.token = ''
      this.user = null
      localStorage.removeItem('aiops_token')
      localStorage.removeItem('aiops_user')
    },
  },
})
