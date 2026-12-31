<template>
  <el-container class="layout" :class="{ 'mobile-nav-open': mobileNavOpen }">
    <el-aside :width="isCollapse ? '64px' : '232px'" class="sidebar">
      <div class="logo">
        <div class="logo-icon">
          <img src="/img/ov-logo.png" width="28" height="28" alt="OmniView" />
        </div>
        <span v-show="!isCollapse" class="logo-text">OmniView</span>
        <span v-show="isCollapse" class="logo-text-collapsed">OV</span>
      </div>

      <el-menu
        :default-active="activeMenu"
        :collapse="isCollapse"
        router
        background-color="transparent"
        text-color="var(--sidebar-text)"
        active-text-color="var(--sidebar-text-active)"
        @select="mobileNavOpen = false"
      >
        <el-menu-item v-if="can('dashboard')" index="/dashboard">
          <el-icon><HomeFilled /></el-icon>
          <span>仪表盘</span>
          <el-tag v-if="authStore.isAdmin" size="small" type="warning" class="menu-badge">管理员</el-tag>
        </el-menu-item>
        <el-menu-item v-if="can('task_overview')" index="/task-overview">
          <el-icon><List /></el-icon>
          <span>待办任务</span>
        </el-menu-item>
        <el-menu-item v-if="can('my_applications')" index="/my-applications">
          <el-icon><Document /></el-icon>
          <span>我的申请</span>
        </el-menu-item>
        <el-sub-menu v-if="can('my_info_systems') || can('my_domains') || can('my_vms')" index="my-assets-menu">
          <template #title>
            <el-icon><FolderOpened /></el-icon>
            <span>我的资产</span>
          </template>
          <el-menu-item v-if="can('my_info_systems')" index="/task-overview/systems">
            <el-icon><DataBoard /></el-icon>
            <span>我的信息系统</span>
          </el-menu-item>
          <el-menu-item v-if="can('my_domains')" index="/task-overview/domains">
            <el-icon><Link /></el-icon>
            <span>我的域名</span>
          </el-menu-item>
          <el-menu-item v-if="can('my_vms')" index="/task-overview/vms">
            <el-icon><Monitor /></el-icon>
            <span>我的虚拟机</span>
          </el-menu-item>
        </el-sub-menu>
        <el-menu-item v-if="can('asset_profile')" index="/asset-profile">
          <el-icon><DataAnalysis /></el-icon>
          <span>资产画像</span>
        </el-menu-item>

        <el-sub-menu v-if="can('monitor_overview') || can('monitor_link')" index="/monitor">
          <template #title>
            <el-icon><Monitor /></el-icon>
            <span>系统监控</span>
          </template>
          <el-menu-item v-if="can('monitor_overview')" index="/monitor/overview">
            <el-icon><DataBoard /></el-icon>
            <span>监控总览</span>
          </el-menu-item>
          <el-menu-item v-if="can('monitor_link')" index="/monitor/link">
            <el-icon><Connection /></el-icon>
            <span>资产关联</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="can('assets') || can('info_systems') || can('djdj') || can('icp') || can('supply_chain')" index="/sys/info">
          <template #title>
            <el-icon><DataBoard /></el-icon>
            <span>信息资产管理</span>
          </template>
          <el-menu-item v-if="can('assets')" index="/sys/assets">信息资产总览</el-menu-item>
          <el-menu-item v-if="can('info_systems')" index="/sys/info-systems">信息系统维护</el-menu-item>
          <el-menu-item v-if="can('djdj')" index="/sys/djdj">等保信息维护</el-menu-item>
          <el-menu-item v-if="can('icp')" index="/sys/icp">ICP备案维护</el-menu-item>
          <el-menu-item v-if="can('supply_chain')" index="/sys/supply-chain">供应链信息维护</el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="can('network_results') || can('network_routes') || can('network_subnets')" index="/sys/network">
          <template #title>
            <el-icon><Connection /></el-icon>
            <span>网络资产信息</span>
          </template>
          <el-menu-item v-if="can('network_results')" index="/results">
            <el-icon><List /></el-icon>
            <span>IP地址信息</span>
          </el-menu-item>
          <el-menu-item v-if="can('network_routes')" index="/routes">
            <el-icon><Connection /></el-icon>
            <span>路由信息</span>
          </el-menu-item>
          <el-menu-item v-if="can('network_subnets')" index="/subnets">
            <el-icon><Grid /></el-icon>
            <span>地址段信息</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="can('f5_ops') || can('dns_ops') || can('security_ops') || can('alert_sms') || can('backup_ops') || can('vm_ops') || can('vm_apply_config')" index="/sys/ops">
          <template #title>
            <el-icon><Setting /></el-icon>
            <span>系统运维</span>
          </template>
          <el-menu-item v-if="can('f5_ops')" index="/sys/ops/f5">
            <el-icon><Connection /></el-icon>
            <span>F5运维</span>
          </el-menu-item>
          <el-menu-item v-if="can('dns_ops')" index="/sys/ops/dns">
            <el-icon><Link /></el-icon>
            <span>DNS运维</span>
          </el-menu-item>
          <el-menu-item v-if="can('security_ops')" index="/sys/ops/security">
            <el-icon><Warning /></el-icon>
            <span>安全运维</span>
          </el-menu-item>
          <el-menu-item v-if="can('alert_sms')" index="/sys/ops/alert-sms">
            <el-icon><Message /></el-icon>
            <span>告警短信</span>
          </el-menu-item>
          <el-menu-item v-if="can('backup_ops')" index="/sys/ops/backup">
            <el-icon><FolderOpened /></el-icon>
            <span>备份运维</span>
          </el-menu-item>
          <el-menu-item v-if="can('vm_ops')" index="/sys/ops/vm">
            <el-icon><Monitor /></el-icon>
            <span>虚拟机运维</span>
          </el-menu-item>
          <el-menu-item v-if="can('vm_apply_config')" index="/sys/ops/vm-apply-config">
            <el-icon><Setting /></el-icon>
            <span>虚拟机申请参数配置</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="can('switches') || can('vcenters') || can('f5') || can('zdns') || can('qax') || can('dingjia') || can('scan_monitor')" index="/sys/asset-mgmt">
          <template #title>
            <el-icon><Monitor /></el-icon>
            <span>集成管理</span>
          </template>
          <el-menu-item v-if="can('switches')" index="/switches">
            <el-icon><Monitor /></el-icon>
            <span>交换机管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('vcenters')" index="/vcenters">
            <el-icon><Cloudy /></el-icon>
            <span>vCenter 管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('f5')" index="/f5">
            <el-icon><Connection /></el-icon>
            <span>F5 管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('zdns')" index="/zdns">
            <el-icon><Link /></el-icon>
            <span>ZDNS 管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('qax')" index="/qax">
            <el-icon><Monitor /></el-icon>
            <span>椒图管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('dingjia')" index="/dingjia">
            <el-icon><FolderOpened /></el-icon>
            <span>鼎甲备份管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('scan_monitor')" index="/scan-monitor">
            <el-icon><TrendCharts /></el-icon>
            <span>扫描监控</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="can('operation_logs') || can('scan_logs') || can('history')" index="/sys/logs">
          <template #title>
            <el-icon><Tickets /></el-icon>
            <span>日志信息</span>
          </template>
          <el-menu-item v-if="can('operation_logs')" index="/sys/operation-logs">
            <el-icon><Tickets /></el-icon>
            <span>操作日志</span>
          </el-menu-item>
          <el-menu-item v-if="can('scan_logs')" index="/scan-logs">
            <el-icon><Tickets /></el-icon>
            <span>任务日志</span>
          </el-menu-item>
          <el-menu-item v-if="can('history')" index="/history">
            <el-icon><Clock /></el-icon>
            <span>历史记录</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="can('system_settings') || can('api_config') || can('shared_links') || can('departments') || can('role_manage') || can('permission_manage') || can('accounts') || can('workers') || can('system_backup') || can('scheduler')" index="/sys">
          <template #title>
            <el-icon><Setting /></el-icon>
            <span>系统管理</span>
          </template>
          <el-menu-item v-if="can('system_settings')" index="/sys/settings">
            <el-icon><Setting /></el-icon>
            <span>系统配置</span>
          </el-menu-item>
          <el-menu-item v-if="can('api_config')" index="/sys/api-config">
            <el-icon><Coin /></el-icon>
            <span>API 配置</span>
          </el-menu-item>
          <el-menu-item v-if="can('shared_links')" index="/sys/shared-links">
            <el-icon><Link /></el-icon>
            <span>外链管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('departments')" index="/sys/departments">
            <el-icon><OfficeBuilding /></el-icon>
            <span>组织机构管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('role_manage')" index="/sys/roles">
            <el-icon><Avatar /></el-icon>
            <span>角色管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('permission_manage')" index="/sys/permissions">
            <el-icon><Lock /></el-icon>
            <span>授权管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('accounts')" index="/sys/accounts">
            <el-icon><UserFilled /></el-icon>
            <span>账号管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('workers')" index="/sys/workers">
            <el-icon><Cpu /></el-icon>
            <span>Worker 管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('system_backup')" index="/sys/backup">
            <el-icon><FolderOpened /></el-icon>
            <span>系统备份</span>
          </el-menu-item>
          <el-menu-item v-if="can('scheduler')" index="/sys/scheduler">
            <el-icon><Timer /></el-icon>
            <span>定时任务监控</span>
          </el-menu-item>
        </el-sub-menu>
      </el-menu>

      <div class="sidebar-footer" v-show="!isCollapse">
        <div class="version">OmniView v{{ appVersion }}</div>
      </div>
    </el-aside>
    <div class="mobile-scrim" @click="mobileNavOpen = false"></div>

    <el-container class="main-shell">
      <el-header class="navbar">
        <div class="navbar-left">
          <el-button text class="mobile-menu-btn" @click="mobileNavOpen = !mobileNavOpen">
            <el-icon :size="20"><Menu /></el-icon>
          </el-button>
          <el-button text class="collapse-btn" @click="isCollapse = !isCollapse">
            <el-icon :size="18">
              <Fold v-if="!isCollapse" /><Expand v-else />
            </el-icon>
          </el-button>
          <el-breadcrumb separator="">
            <el-breadcrumb-item :to="{ path: '/dashboard' }">
              <el-icon><HomeFilled /></el-icon>
            </el-breadcrumb-item>
            <span class="breadcrumb-sep" v-if="pageTitle">/</span>
            <el-breadcrumb-item v-if="pageTitle">{{ pageTitle }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="navbar-right">
          <el-input
            v-model="searchText"
            placeholder="搜索域名 / IP / MAC / 信息系统..."
            class="search-input"
            clearable
            @keyup.enter="handleSearch"
          >
            <template #prefix>
              <el-icon><Search /></el-icon>
            </template>
          </el-input>
          <el-dropdown trigger="click">
            <span class="user-info">
              <span class="avatar-ring" :class="ringClass">
                <el-avatar :size="34" class="user-avatar" :src="avatarSrc">
                  {{ (authStore.user?.name || authStore.user?.username)?.charAt(0)?.toUpperCase() }}
                </el-avatar>
              </span>
              <span class="username">{{ authStore.user?.name || authStore.user?.username }}({{ authStore.user?.gh || authStore.user?.username }})</span>
              <el-tag v-if="authStore.activeRole" size="small" effect="plain" class="user-role-tag">{{ authStore.activeRole.name }}</el-tag>
              <el-icon class="arrow-icon"><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu class="user-dropdown-menu">
                <el-dropdown-item disabled>
                  <span class="dropdown-label">当前角色</span>
                </el-dropdown-item>
                <template v-if="authStore.roles.length > 1">
                  <el-dropdown-item
                    v-for="r in authStore.roles"
                    :key="r.id"
                    :disabled="switchingRole"
                    @click="handleSwitchRole(r.id)"
                  >
                    <span class="role-option" :class="{ active: Number(r.id) === Number(authStore.activeRoleId) }">
                      <el-icon><Check v-if="Number(r.id) === Number(authStore.activeRoleId)" /><User v-else /></el-icon>
                      <span>{{ r.name }}</span>
                      <span v-if="Number(r.id) === Number(authStore.activeRoleId)" class="role-current">当前</span>
                    </span>
                  </el-dropdown-item>
                </template>
                <el-dropdown-item v-else disabled>
                  <span class="role-option active">
                    <el-icon><Check /></el-icon>
                    <span>{{ authStore.activeRole?.name || '普通用户' }}</span>
                  </span>
                </el-dropdown-item>
                <el-dropdown-item divided @click="$router.push('/profile')">
                  <el-icon><Setting /></el-icon>个人设置
                </el-dropdown-item>
                <el-dropdown-item divided @click="handleLogout">
                  <el-icon><SwitchButton /></el-icon>退出登录
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="main-content">
        <router-view v-slot="{ Component }">
          <transition name="fade-page" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import { getVersion } from '@/api/version'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const avatarSrc = computed(() => {
  const url = authStore.user?.avatar_url
  if (!url) return ''
  const sep = url.includes('?') ? '&' : '?'
  const ver = localStorage.getItem('avatarVer') || '0'
  return url + sep + 'v=' + ver
})
const ringClass = computed(() => {
  const code = authStore.activeRole?.code || authStore.user?.role
  if (code === 'admin') return 'ring-admin'
  if (code === 'dept_admin' || code === 'unit_admin') return 'ring-dept'
  return ''
})
const switchingRole = ref(false)
async function handleSwitchRole(roleId) {
  if (switchingRole.value) return
  if (Number(roleId) === Number(authStore.activeRoleId)) return
  switchingRole.value = true
  try {
    await authStore.switchRole(roleId)
  } finally {
    switchingRole.value = false
  }
}
const can = (key, action = 'view') => authStore.can(key, action)
const isCollapse = ref(false)
const mobileNavOpen = ref(false)
const searchText = ref('')
const appVersion = ref('1.0.0')

const activeMenu = computed(() => {
  if (route.path.startsWith('/sys/')) return route.path
  if (route.path === '/task-overview/vm') return '/task-overview/vms'
  if (route.path === '/task-overview/systems' || route.path === '/task-overview/domains' || route.path === '/task-overview/vms') {
    return route.path
  }
  if (route.path === '/task-overview') return '/task-overview'
  return '/' + route.path.split('/')[1]
})

const pageTitle = computed(() => {
  const titles = {
    '/dashboard': '仪表盘',
    '/task-overview': '待办任务',
    '/task-overview/vms': '我的虚拟机',
    '/task-overview/vm': '虚拟机详情',
    '/my-applications': '我的申请',
    '/my-applications/vm-apply': '发起虚拟机申请',
    '/task-overview/systems': '我的信息系统',
    '/task-overview/domains': '我的域名',
    '/switches': '交换机管理',
    '/vcenters': 'vCenter 管理',
    '/f5': 'F5 管理',
    '/zdns': 'ZDNS 管理',
    '/qax': '椒图管理',
    '/results': 'IP地址信息',
    '/routes': '路由信息',
    '/subnets': '地址段信息',
    '/scan-monitor': '扫描监控',
    '/scan-logs': '扫描日志',
    '/history': '历史记录',
    '/asset-profile': '资产画像',
    '/profile': '个人设置',
    '/search': '搜索结果',
    '/dingjia': '鼎甲备份管理',
    '/sys/settings': '系统配置',
    '/sys/roles': '角色管理',
    '/sys/permissions': '授权管理',
    '/sys/api-config': 'API 配置',
    '/sys/assets': '信息资产管理',
    '/sys/info-systems': '信息系统维护',
    '/sys/djdj': '等保信息维护',
    '/sys/icp': 'ICP备案维护',
    '/sys/supply-chain': '供应链信息维护',
    '/sys/departments': '组织机构管理',
    '/sys/accounts': '账号管理',
    '/sys/workers': 'Worker 管理',
    '/sys/backup': '系统备份',
    '/sys/scheduler': '定时任务监控',
    '/sys/ops/f5': 'F5运维',
    '/sys/ops/dns': 'DNS运维',
    '/sys/ops/security': '安全运维',
    '/sys/ops/alert-sms': '告警短信',
    '/sys/ops/backup': '备份运维',
    '/sys/ops/vm': '虚拟机运维',
    '/sys/ops/vm-apply-config': '虚拟机申请参数配置',
    '/monitor/overview': '监控总览',
    '/monitor/link': '资产关联',
  }
  return titles[route.path] || ''
})

function handleSearch() {
  const q = searchText.value.trim()
  if (!q) return
  const ipRe = /^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$/
  const macRe = /^[0-9a-fA-F:]{12,17}$/
  if (ipRe.test(q)) {
    router.push({ path: '/results', query: { ip: q, _t: Date.now() } })
  } else if (macRe.test(q) || q.includes(':')) {
    router.push({ path: '/results', query: { mac: q, _t: Date.now() } })
  } else if (q.includes('.') && !q.includes(' ')) {
    router.push({ path: '/asset-profile', query: { search: q, _t: Date.now() } })
  } else {
    router.push({ path: '/sys/info-systems', query: { search: q, _t: Date.now() } })
  }
}

function handleLogout() {
  authStore.logout()
  window.location.href = '/api/auth/cas/logout'
}

watch(() => route.path, () => { mobileNavOpen.value = false })

onMounted(async () => {
  // 刷新当前用户角色/权限信息（RBAC）
  if (authStore.token) { try { await authStore.fetchUser() } catch { /* */ } }
  try {
    const data = await getVersion()
    appVersion.value = data.version
  } catch { /* */ }
})
</script>

<style scoped>
.layout {
  height: 100vh;
}

/* ═══════════════ 侧边栏 ═══════════════ */
.sidebar {
  background: var(--sidebar-bg);
  overflow-y: auto;
  overflow-x: hidden;
  transition: width 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  display: flex;
  flex-direction: column;
}

.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  padding: 0 16px;
}

.logo-icon {
  flex-shrink: 0;
}

.logo-text {
  font-size: 18px;
  font-weight: 700;
  color: #fff;
  letter-spacing: 2px;
}

.logo-text-collapsed {
  font-size: 14px;
  font-weight: 700;
  color: #fff;
}

.menu-group-title {
  padding: 12px 20px 4px;
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 1px;
  color: rgba(255, 255, 255, 0.25);
  user-select: none;
}

.sidebar-footer {
  margin-top: auto;
  padding: 16px;
  text-align: center;
}

.version {
  font-size: 11px;
  color: rgba(255, 255, 255, 0.25);
  letter-spacing: 0.5px;
}

/* ═══════════════ 菜单徽标与待开发项 ═══════════════ */
.menu-badge {
  margin-left: auto;
  flex-shrink: 0;
}
.menu-item-wip {
  pointer-events: none;
  opacity: 0.45;
}

/* ═══════════════ 顶栏 ═══════════════ */
.navbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--color-bg-card);
  border-bottom: 1px solid var(--color-border);
  padding: 0 24px;
  height: 56px;
  gap: 16px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02);
}

.navbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.collapse-btn {
  color: var(--color-text-secondary);
  padding: 6px;
}

.breadcrumb-sep {
  color: var(--color-text-muted);
  margin: 0 4px;
  font-size: 13px;
}

.navbar-right {
  display: flex;
  align-items: center;
  gap: 16px;
}

.search-input {
  width: 300px;
}

.search-input :deep(.el-input__wrapper) {
  background: var(--color-bg);
  border-radius: 8px;
  padding: 1px 12px;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: var(--radius-sm);
  transition: background var(--transition-fast);
}

.user-info:hover {
  background: var(--color-bg);
}

/* 头像色环 */
.avatar-ring {
  position: relative; display: inline-flex; align-items: center; justify-content: center;
  border-radius: 50%; padding: 3px; background: transparent;
}
.avatar-ring::before {
  content: ''; position: absolute; inset: 0; border-radius: 50%;
}
.ring-admin::before {
  background: conic-gradient(#ff0080,#ff8c00,#ffee00,#00e600,#00bfff,#8b00ff,#ff0080);
  animation: ring-spin 2s linear infinite;
}
.ring-dept::before {
  background: linear-gradient(135deg, #6366f1, #06b6d4);
}
@keyframes ring-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
.user-avatar {
  position: relative; z-index: 1;
  background: linear-gradient(135deg, var(--color-primary), #8b5cf6);
  color: #fff;
  font-weight: 600;
  font-size: 14px;
}

.username {
  font-size: 14px;
  color: var(--color-text);
  font-weight: 500;
}

.user-role-tag {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.role-option {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 120px;
}
.role-option.active {
  color: var(--color-primary);
  font-weight: 600;
}
.role-current {
  margin-left: auto;
  font-size: 11px;
  font-weight: 400;
  padding: 0 6px;
  border-radius: 8px;
  background: rgba(15, 118, 110, 0.12);
  color: var(--color-primary);
}
.dropdown-label {
  font-size: 12px;
  color: var(--color-text-muted);
}

.arrow-icon {
  font-size: 12px;
  color: var(--color-text-muted);
  transition: transform var(--transition-fast);
}

/* ═══════════════ 主内容区 ═══════════════ */
.main-content {
  background: var(--color-bg);
  padding: 24px;
  min-height: 0;
  overflow-y: auto;
}

/* ═══════════════ 移动端抽屉导航（借鉴 MeetingHub） ═══════════════ */
.mobile-menu-btn {
  display: none;
  color: var(--color-text-secondary);
  padding: 6px;
}
.mobile-scrim { display: none; }

@media (max-width: 960px) {
  .layout { height: 100dvh; }
  .sidebar {
    position: fixed;
    left: 0;
    top: 0;
    bottom: 0;
    z-index: 120;
    width: 264px !important;
    transform: translateX(-102%);
    transition: transform .25s ease;
    box-shadow: 0 24px 70px -30px rgba(15, 23, 42, .45);
  }
  .layout.mobile-nav-open .sidebar { transform: translateX(0); }
  .layout.mobile-nav-open .mobile-scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 110;
    background: rgba(15, 23, 42, .42);
    backdrop-filter: blur(2px);
  }
  .mobile-menu-btn { display: inline-grid; }
  .collapse-btn { display: none; }
  .navbar { padding: 0 14px; height: 56px; gap: 8px; }
  .search-input { width: min(220px, 32vw); }
  .main-content { padding: 16px 14px 32px; }
}

@media (max-width: 700px) {
  .navbar { padding: 0 10px; }
  .search-input { display: none; }
  .username { display: none; }
  .user-role-tag { display: none; }
  .arrow-icon { display: none; }
  .breadcrumb-sep { margin: 0 2px; }
  .main-content { padding: 12px 10px 28px; }
  .sidebar { width: 248px !important; }
}
</style>
