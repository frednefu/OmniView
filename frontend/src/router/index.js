import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/store/auth'

const routes = [
  {
    path: '/s/:token',
    name: 'SharedFill',
    component: () => import('@/views/system/SharedFill.vue'),
    meta: { public: true },
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true },
  },
  {
    path: '/',
    component: () => import('@/components/AppLayout.vue'),
    children: [
      { path: '', redirect: '/dashboard' },
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/Dashboard.vue'),
        meta: { title: '仪表盘' },
      },
      {
        path: 'task-overview',
        name: 'TaskOverview',
        component: () => import('@/views/TaskOverview.vue'),
        meta: { title: '待办任务' },
      },
      {
        path: 'task-overview/vms',
        name: 'TaskVMList',
        component: () => import('@/views/TaskVMList.vue'),
        meta: { title: '我的虚拟机' },
      },
      {
        path: 'task-overview/vm',
        name: 'TaskVMDetail',
        component: () => import('@/views/TaskVMDetail.vue'),
        meta: { title: '虚拟机详情' },
      },
      {
        path: 'task-overview/systems',
        name: 'TaskSystemList',
        component: () => import('@/views/TaskSystemList.vue'),
        meta: { title: '我的信息系统' },
      },
      {
        path: 'task-overview/domains',
        name: 'TaskDomainList',
        component: () => import('@/views/TaskDomainList.vue'),
        meta: { title: '我的域名' },
      },
      {
        path: 'switches',
        name: 'Switches',
        component: () => import('@/views/SwitchList.vue'),
        meta: { title: '交换机管理' },
      },
      {
        path: 'switches/:id',
        name: 'SwitchDetail',
        component: () => import('@/views/SwitchDetail.vue'),
        meta: { title: '交换机详情' },
      },
      {
        path: 'vcenters',
        name: 'VCenters',
        component: () => import('@/views/VCenterList.vue'),
        meta: { title: 'vCenter 管理' },
      },
      {
        path: 'vcenters/:id',
        name: 'VCenterDetail',
        component: () => import('@/views/VCenterDetail.vue'),
        meta: { title: 'vCenter 详情' },
      },
      {
        path: 'f5',
        name: 'F5Devices',
        component: () => import('@/views/F5List.vue'),
        meta: { title: 'F5 管理' },
      },
      {
        path: 'f5/:id',
        name: 'F5Detail',
        component: () => import('@/views/F5Detail.vue'),
        meta: { title: 'F5 详情' },
      },
      {
        path: 'zdns',
        name: 'ZDNSDevices',
        component: () => import('@/views/ZDNSList.vue'),
        meta: { title: 'ZDNS 管理' },
      },
      {
        path: 'zdns/:id',
        name: 'ZDNSDetail',
        component: () => import('@/views/ZDNSDetail.vue'),
        meta: { title: 'ZDNS 详情' },
      },
      {
        path: 'qax',
        name: 'QAXDevices',
        component: () => import('@/views/QAXList.vue'),
        meta: { title: '椒图管理' },
      },
      {
        path: 'qax/:id',
        name: 'QAXDetail',
        component: () => import('@/views/QAXDetail.vue'),
        meta: { title: '椒图详情' },
      },
      {
        path: 'results',
        name: 'Results',
        component: () => import('@/views/Results.vue'),
        meta: { title: '扫描结果' },
      },
      {
        path: 'routes',
        name: 'Routes',
        component: () => import('@/views/Routes.vue'),
        meta: { title: '路由表' },
      },
      {
        path: 'subnets',
        name: 'Subnets',
        component: () => import('@/views/SubnetManage.vue'),
        meta: { title: '地址段管理' },
      },
      {
        path: 'search',
        name: 'Search',
        component: () => import('@/views/SearchResult.vue'),
        meta: { title: '搜索' },
      },
      {
        path: 'scan-monitor',
        name: 'ScanMonitor',
        component: () => import('@/views/ScanMonitor.vue'),
        meta: { title: '扫描监控' },
      },
      {
        path: 'scan-logs',
        name: 'ScanLogs',
        component: () => import('@/views/ScanLogs.vue'),
        meta: { title: '扫描日志' },
      },
      {
        path: 'history',
        name: 'History',
        component: () => import('@/views/History.vue'),
        meta: { title: '历史记录' },
      },
      {
        path: 'sys/roles',
        name: 'RoleManage',
        component: () => import('@/views/system/RoleManage.vue'),
        meta: { title: '角色管理' },
      },
      {
        path: 'sys/permissions',
        name: 'PermissionManage',
        component: () => import('@/views/system/PermissionManage.vue'),
        meta: { title: '授权管理' },
      },
      {
        path: 'sys/settings',
        name: 'SystemSettings',
        component: () => import('@/views/system/SystemSettings.vue'),
        meta: { title: '系统配置', admin: true },
      },
      {
        path: 'sys/api-config',
        name: 'ApiConfig',
        component: () => import('@/views/system/ApiConfig.vue'),
        meta: { title: 'API 配置', admin: true },
      },
      {
        path: 'sys/shared-links',
        name: 'SharedLinksManage',
        component: () => import('@/views/system/SharedLinksManage.vue'),
        meta: { title: '外链管理', admin: true },
      },
      {
        path: 'sys/operation-logs',
        name: 'OperationLogs',
        component: () => import('@/views/system/OperationLogs.vue'),
        meta: { title: '操作日志', admin: true },
      },
      {
        path: 'sys/assets',
        name: 'AssetManage',
        component: () => import('@/views/assets/AssetManage.vue'),
        meta: { title: '信息资产管理' },
      },
      {
        path: 'sys/info-systems',
        name: 'InfoSystems',
        component: () => import('@/views/system/InfoSystemList.vue'),
        meta: { title: '信息系统维护' },
      },
      {
        path: 'sys/djdj',
        name: 'DjDjList',
        component: () => import('@/views/system/DjDjList.vue'),
        meta: { title: '等保信息维护' },
      },
      {
        path: 'sys/icp',
        name: 'IcpList',
        component: () => import('@/views/system/IcpList.vue'),
        meta: { title: 'ICP备案维护' },
      },
      {
        path: 'sys/supply-chain',
        name: 'SupplyChain',
        component: () => import('@/views/system/SupplyChainList.vue'),
        meta: { title: '供应链信息维护' },
      },
      {
        path: 'dingjia',
        name: 'DingJia',
        component: () => import('@/views/DingJiaList.vue'),
        meta: { title: '鼎甲备份管理' },
      },
      {
        path: 'dingjia/:id',
        name: 'DingJiaDetail',
        component: () => import('@/views/DingJiaDetail.vue'),
        meta: { title: '鼎甲备份详情' },
      },
      {
        path: 'sys/departments',
        name: 'OrgManage',
        component: () => import('@/views/system/OrgManage.vue'),
        meta: { title: '组织机构管理', admin: true },
      },
      {
        path: 'sys/accounts',
        name: 'AccountManage',
        component: () => import('@/views/system/AccountManage.vue'),
        meta: { title: '账号管理', admin: true },
      },
      {
        path: 'sys/workers',
        name: 'Workers',
        component: () => import('@/views/WorkerManage.vue'),
        meta: { title: 'Worker 管理', admin: true },
      },
      {
        path: 'sys/backup',
        name: 'BackupManage',
        component: () => import('@/views/system/BackupManage.vue'),
        meta: { title: '系统备份', admin: true },
      },
      {
        path: 'sys/scheduler',
        name: 'SchedulerMonitor',
        component: () => import('@/views/system/SchedulerMonitor.vue'),
        meta: { title: '定时任务', admin: true },
      },
      {
        path: 'sys/ops/f5',
        name: 'F5Ops',
        component: () => import('@/views/ops/F5Ops.vue'),
        meta: { title: 'F5运维', admin: true },
      },
      {
        path: 'sys/ops/dns',
        name: 'DnsOps',
        component: () => import('@/views/ops/DnsOps.vue'),
        meta: { title: 'DNS运维' },
      },
      {
        path: 'sys/ops/security',
        name: 'SecurityOps',
        component: () => import('@/views/ops/SecurityOps.vue'),
        meta: { title: '安全运维' },
      },
      {
        path: 'sys/ops/alert-sms',
        name: 'AlertSms',
        component: () => import('@/views/ops/AlertSms.vue'),
        meta: { title: '告警短信' },
      },
      {
        path: 'sys/ops/backup',
        name: 'BackupOps',
        component: () => import('@/views/ops/BackupOps.vue'),
        meta: { title: '备份运维' },
      },
      {
        path: 'sys/ops/vm',
        name: 'VMOps',
        component: () => import('@/views/ops/VMOps.vue'),
        meta: { title: '虚拟机运维' },
      },
      {
        path: 'sys/ops/vm-apply-config',
        name: 'VMApplyConfig',
        component: () => import('@/views/ops/VMApplyConfig.vue'),
        meta: { title: '虚拟机申请参数配置' },
      },
      {
        path: 'my-applications',
        name: 'MyApplications',
        component: () => import('@/views/MyApplications.vue'),
        meta: { title: '我的申请' },
      },
      {
        path: 'my-applications/vm-apply',
        name: 'VMApply',
        component: () => import('@/views/VMApply.vue'),
        meta: { title: '发起虚拟机申请' },
      },
      {
        path: 'asset-profile',
        name: 'AssetProfile',
        component: () => import('@/views/AssetProfile.vue'),
        meta: { title: '资产画像' },
      },
      {
        path: 'monitor/overview',
        name: 'MonitorOverview',
        component: () => import('@/views/monitor/MonitorOverview.vue'),
        meta: { title: '监控总览' },
      },
      {
        path: 'monitor/link',
        name: 'SystemLink',
        component: () => import('@/views/monitor/SystemLink.vue'),
        meta: { title: '资产关联' },
      },
      {
        path: 'monitor/:id',
        name: 'SystemMonitor',
        component: () => import('@/views/monitor/SystemMonitor.vue'),
        meta: { title: '系统监控' },
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/views/Profile.vue'),
        meta: { title: '个人设置' },
      },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

const ROUTE_PERMISSIONS = {
  '/dashboard': 'dashboard',
  '/task-overview': 'task_overview',
  '/task-overview/vms': 'my_vms',
  '/task-overview/vm': 'my_vms',
  '/task-overview/systems': 'my_info_systems',
  '/task-overview/domains': 'my_domains',
  '/asset-profile': 'asset_profile',
  '/monitor/overview': 'monitor_overview',
  '/monitor/link': 'monitor_link',
  '/switches': 'switches',
  '/vcenters': 'vcenters',
  '/f5': 'f5',
  '/zdns': 'zdns',
  '/qax': 'qax',
  '/results': 'network_results',
  '/routes': 'network_routes',
  '/subnets': 'network_subnets',
  '/scan-monitor': 'scan_monitor',
  '/scan-logs': 'scan_logs',
  '/history': 'history',
  '/sys/settings': 'system_settings',
  '/sys/api-config': 'api_config',
  '/sys/shared-links': 'shared_links',
  '/sys/operation-logs': 'operation_logs',
  '/sys/assets': 'assets',
  '/sys/info-systems': 'info_systems',
  '/sys/djdj': 'djdj',
  '/sys/icp': 'icp',
  '/sys/supply-chain': 'supply_chain',
  '/dingjia': 'dingjia',
  '/sys/departments': 'departments',
  '/sys/roles': 'role_manage',
  '/sys/permissions': 'permission_manage',
  '/sys/accounts': 'accounts',
  '/sys/workers': 'workers',
  '/sys/backup': 'system_backup',
  '/sys/scheduler': 'scheduler',
  '/sys/ops/f5': 'f5_ops',
  '/sys/ops/dns': 'dns_ops',
  '/sys/ops/security': 'security_ops',
  '/sys/ops/alert-sms': 'alert_sms',
  '/sys/ops/backup': 'backup_ops',
  '/sys/ops/vm': 'vm_ops',
  '/sys/ops/vm-apply-config': 'vm_apply_config',
  '/my-applications': 'my_applications',
  '/my-applications/vm-apply': 'my_applications',
  '/search': 'asset_profile',
}

function routePermission(path) {
  if (ROUTE_PERMISSIONS[path]) return ROUTE_PERMISSIONS[path]
  // 详情页按模块前缀映射
  if (path.startsWith('/monitor/')) return path === '/monitor/overview' ? 'monitor_overview' : 'monitor_link'
  if (path.startsWith('/my-assets/')) {
    if (path.startsWith('/my-assets/systems')) return 'my_info_systems'
    if (path.startsWith('/my-assets/domains')) return 'my_domains'
    return 'my_vms'
  }
  const prefixes = [
    ['/switches', 'switches'], ['/vcenters', 'vcenters'], ['/f5', 'f5'], ['/zdns', 'zdns'],
    ['/qax', 'qax'], ['/dingjia', 'dingjia'], ['/qax', 'qax'],
  ]
  for (const [prefix, key] of prefixes) {
    if (path === prefix || path.startsWith(prefix + '/')) return key
  }
  return null
}

router.beforeEach(async (to, from, next) => {
  const authStore = useAuthStore()

  // CAS 回调：从 URL 中提取 token，并回到登录前访问的站内页面（无则进入默认首页）
  const casToken = to.query.cas_token
  if (casToken && typeof casToken === 'string') {
    const rawRedirect = to.query.redirect
    let target = '/dashboard'
    if (typeof rawRedirect === 'string' && rawRedirect.startsWith('/') && !rawRedirect.startsWith('//')
        && !rawRedirect.includes('://') && !rawRedirect.includes('\\')) {
      target = rawRedirect
    }
    localStorage.setItem('token', casToken)
    authStore.token = casToken
    authStore.fetchUser().finally(() => {
      if (!authStore.token) return
      const resolved = router.resolve(target)
      next({ path: resolved.path, query: resolved.query, hash: resolved.hash, replace: true })
    })
    return
  }

  if (to.meta.public) {
    next()
  } else if (!authStore.token) {
    // 将当前站内访问路径带入 CAS 登录，登录成功后直接回到该页面
    const redirect = to.fullPath && to.fullPath !== '/' ? encodeURIComponent(to.fullPath) : ''
    window.location.href = redirect ? `/api/auth/cas/login?redirect=${redirect}` : '/api/auth/cas/login'
    return
  } else {
    // 首次进入或无权限信息时，先拉取当前用户权限
    if (!authStore.user || !authStore.user.permissions) {
      try { await authStore.fetchUser() } catch { /* 由 fetchUser 处理登出 */ }
    }
    if (!authStore.token) return
    const key = routePermission(to.path)
    if (key && !authStore.can(key, 'view')) {
      const fallback = ['/dashboard', '/task-overview', '/profile'].find(p => {
        const k = routePermission(p)
        return !k || authStore.can(k, 'view')
      }) || '/profile'
      if (to.path !== fallback) {
        next({ path: fallback, replace: true })
        return
      }
    }
    next()
  }
})

export default router
