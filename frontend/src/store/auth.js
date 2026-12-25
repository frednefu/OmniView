import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as apiLogin, getMe } from '@/api/auth'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('token') || '')
  const user = ref(JSON.parse(localStorage.getItem('user') || 'null'))
  const activeRoleId = ref(null)

  const isLoggedIn = computed(() => !!token.value)
  const roles = computed(() => user.value?.roles || [])
  const roleCodes = computed(() => roles.value.map(r => r.code))
  const activeRole = computed(() => roles.value.find(r => Number(r.id) === Number(activeRoleId.value)) || null)
  // 当前生效角色是否为管理员（多角色账号切换角色后按当前角色判断）
  const isAdmin = computed(() => {
    if (activeRole.value) return activeRole.value.code === 'admin'
    return user.value?.role === 'admin'
  })
  const isDeptAdmin = computed(() => {
    if (activeRole.value) return ['admin', 'dept_admin', 'unit_admin'].includes(activeRole.value.code)
    return user.value?.role === 'dept_admin' || user.value?.role === 'admin'
  })
  const permissions = computed(() => user.value?.permissions || {})

  /**
   * 初始化当前生效角色：
   * 1. 优先使用该用户上次选择的角色（localStorage 按用户 ID 保存）；
   * 2. 否则使用后端给出的默认角色（多角色时按角色优先级）；
   * 3. 兜底使用当前后端生效角色 / 旧 role 字段 / 第一个角色。
   */
  function initActiveRole() {
    const uid = user.value?.id || ''
    const list = roles.value
    const saved = uid ? localStorage.getItem('activeRole_' + uid) : null
    let target = saved ? list.find(r => String(r.id) === String(saved)) : null
    if (!target && user.value?.default_role_id != null) {
      target = list.find(r => Number(r.id) === Number(user.value.default_role_id))
    }
    if (!target && user.value?.active_role_id != null) {
      target = list.find(r => Number(r.id) === Number(user.value.active_role_id))
    }
    if (!target) {
      target = list.find(r => r.code === user.value?.role) || list[0] || null
    }
    activeRoleId.value = target ? Number(target.id) : null
    if (target) {
      localStorage.setItem('activeRole', String(target.id))
      if (uid) localStorage.setItem('activeRole_' + uid, String(target.id))
    } else {
      localStorage.removeItem('activeRole')
    }
    return activeRoleId.value
  }
  initActiveRole()

  function can(key, action = 'view') {
    if (isAdmin.value) return true
    const p = permissions.value[key]
    if (!p) return false
    if (action === 'edit') return !!p.edit
    if (action === 'delete') return !!p.delete
    return !!p.view
  }
  function dataScope(key) {
    if (isAdmin.value) return 'all'
    return permissions.value[key]?.data_scope || 'self'
  }

  async function login(username, password) {
    const res = await apiLogin(username, password)
    token.value = res.access_token
    user.value = res.user
    localStorage.setItem('token', res.access_token)
    localStorage.setItem('user', JSON.stringify(res.user))
    initActiveRole()
    // 携带已选角色重新拉取用户权限，确保登录后立即按生效角色授权
    await fetchUser()
    if (!token.value) throw new Error('加载用户权限失败')
  }

  async function fetchUser() {
    try {
      let u = await getMe()
      user.value = u
      localStorage.setItem('user', JSON.stringify(u))
      const chosen = initActiveRole()
      const serverRole = u.active_role_id == null ? null : Number(u.active_role_id)
      // 首次登录/CAS 回调可能尚未携带角色请求头：带角色头再取一次
      if (chosen != null && serverRole !== chosen) {
        u = await getMe()
        user.value = u
        localStorage.setItem('user', JSON.stringify(u))
        initActiveRole()
      }
    } catch {
      logout()
    }
  }

  /** 切换当前生效角色：更新本地选择并重新加载，使全系统页面按新角色获取授权 */
  async function switchRole(roleId) {
    const target = roles.value.find(r => Number(r.id) === Number(roleId))
    if (!target) return
    if (Number(target.id) === Number(activeRoleId.value)) return
    activeRoleId.value = Number(target.id)
    localStorage.setItem('activeRole', String(target.id))
    if (user.value?.id) localStorage.setItem('activeRole_' + user.value.id, String(target.id))
    try {
      const u = await getMe()
      user.value = u
      localStorage.setItem('user', JSON.stringify(u))
    } catch {
      // 获取新角色权限失败时清除缓存用户，刷新后重新按新角色拉取
      user.value = null
      localStorage.removeItem('user')
    }
    window.location.reload()
  }

  function logout() {
    token.value = ''
    user.value = null
    activeRoleId.value = null
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    localStorage.removeItem('activeRole')
  }

  return {
    token, user, isLoggedIn, roles, roleCodes, activeRole, activeRoleId,
    isAdmin, isDeptAdmin, permissions, can, dataScope,
    login, fetchUser, switchRole, logout,
  }
})
