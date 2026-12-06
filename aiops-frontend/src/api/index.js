import axios from 'axios'

const api = axios.create({ baseURL: '/api/v1' })

// ---- JWT 请求拦截器 ----
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('aiops_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// ---- 401 统一跳登录 ----
api.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem('aiops_token')
      localStorage.removeItem('aiops_user')
      if (window.location.pathname !== '/login') window.location.href = '/login'
    }
    return Promise.reject(err)
  }
)

export default api
