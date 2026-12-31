<template>
  <div class="task-overview">
    <div class="page-header">
      <div class="header-left">
        <h2>待办任务</h2>
        <span v-if="personal?.dept?.name" class="scope-pill">{{ personal.dept.name }}</span>
      </div>
      <div class="header-right">
        <span v-if="personal?.user" class="greeting">你好，{{ personal.user.name || personal.user.gh }}</span>
        <el-button text @click="refresh" :loading="loading"><el-icon><Refresh /></el-icon> 刷新</el-button>
      </div>
    </div>

    <div v-loading="loading">
      <!-- ═══════════ 一、待认领事项 ═══════════ -->
      <template v-if="personal">
        <h3 class="section-title">待认领事项 <span class="section-sub">本单位尚未认领的资产，点击前往认领</span></h3>
        <el-row :gutter="16" class="card-row">
          <el-col :xs="24" :sm="8">
            <div class="todo-card todo-vm" @click="goClaim('vm')">
              <div class="todo-icon"><el-icon :size="24"><Monitor /></el-icon></div>
              <div class="todo-body">
                <div class="todo-label">待认领虚拟机</div>
                <div class="todo-count">{{ personal.todo.vm_unclaimed }}<span class="unit">台</span></div>
                <div class="todo-desc">
                  <span class="todo-break-link" title="点击查看本单位未认领虚拟机" @click.stop="goClaimSpecific('vm', false)">本单位 {{ personal.todo.vm_unclaimed_dept ?? 0 }}</span>
                  <span class="dot">·</span>
                  <span class="todo-break-link" title="点击查看未关联部门的虚拟机" @click.stop="goClaimSpecific('vm', true)">未关联部门 {{ personal.todo.vm_unclaimed_unassigned ?? 0 }}</span>
                </div>
              </div>
              <div class="todo-action">去认领 <el-icon><Right /></el-icon></div>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="todo-card todo-domain" @click="goClaim('domain')">
              <div class="todo-icon"><el-icon :size="24"><Link /></el-icon></div>
              <div class="todo-body">
                <div class="todo-label">待认领域名</div>
                <div class="todo-count">{{ personal.todo.domain_unclaimed }}<span class="unit">个</span></div>
                <div class="todo-desc">
                  <span class="todo-break-link" title="点击查看本单位未认领域名" @click.stop="goClaimSpecific('domain', false)">本单位 {{ personal.todo.domain_unclaimed_dept ?? 0 }}</span>
                  <span class="dot">·</span>
                  <span class="todo-break-link" title="点击查看未关联部门的域名" @click.stop="goClaimSpecific('domain', true)">未关联部门 {{ personal.todo.domain_unclaimed_unassigned ?? 0 }}</span>
                </div>
              </div>
              <div class="todo-action">去认领 <el-icon><Right /></el-icon></div>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="todo-card todo-sys" @click="goClaim('system')">
              <div class="todo-icon"><el-icon :size="24"><DataBoard /></el-icon></div>
              <div class="todo-body">
                <div class="todo-label">待认领信息系统</div>
                <div class="todo-count">{{ personal.todo.is_unclaimed }}<span class="unit">个</span></div>
                <div class="todo-desc">
                  <span class="todo-break-link" title="点击查看本单位未认领信息系统" @click.stop="goClaimSpecific('system', false)">本单位 {{ personal.todo.is_unclaimed_dept ?? 0 }}</span>
                  <span class="dot">·</span>
                  <span class="todo-break-link" title="点击查看未关联部门的信息系统" @click.stop="goClaimSpecific('system', true)">未关联部门 {{ personal.todo.is_unclaimed_unassigned ?? 0 }}</span>
                </div>
              </div>
              <div class="todo-action">去认领 <el-icon><Right /></el-icon></div>
            </div>
          </el-col>
        </el-row>

        <!-- ═══════════ 二、快捷办理 ═══════════ -->
        <h3 class="section-title">快捷办理</h3>
        <el-row :gutter="16" class="card-row">
          <el-col :xs="24" :sm="8">
            <div class="quick-card" @click="router.push('/my-applications/vm-apply')">
              <div class="quick-icon quick-blue"><el-icon :size="22"><Plus /></el-icon></div>
              <div class="quick-text">
                <div class="quick-title">申请虚拟机</div>
                <div class="quick-desc">在线填写虚拟机用途、业务系统、供应链及配置，提交后对接办事大厅</div>
              </div>
              <el-icon class="quick-arrow"><Right /></el-icon>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="quick-card" @click="openExternal(personal.links.apply_domain_url)">
              <div class="quick-icon quick-green"><el-icon :size="22"><Promotion /></el-icon></div>
              <div class="quick-text">
                <div class="quick-title">申请域名</div>
                <div class="quick-desc">前往办事大厅提交域名申请流程</div>
              </div>
              <el-icon class="quick-arrow"><Right /></el-icon>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="quick-card" @click="router.push('/sys/info-systems')">
              <div class="quick-icon quick-orange"><el-icon :size="22"><DocumentIcon /></el-icon></div>
              <div class="quick-text">
                <div class="quick-title">登记信息系统</div>
                <div class="quick-desc">前往信息系统维护页面登记新系统</div>
              </div>
              <el-icon class="quick-arrow"><Right /></el-icon>
            </div>
          </el-col>
        </el-row>

        <!-- ═══════════ 三、我的信息系统 ═══════════ -->
        <div class="section-head">
          <h3 class="section-title">我的信息系统 <span class="section-sub">信息系统与虚拟机关联情况</span></h3>
          <el-button link type="primary" @click="router.push('/task-overview/systems')">查看全部 <el-icon><Right /></el-icon></el-button>
        </div>
        <el-row :gutter="12" class="stat-grid">
          <el-col :xs="24" :sm="8">
            <div class="mini-stat">
              <div class="mini-value">{{ personal.my_systems.summary.total }}</div>
              <div class="mini-label">我管理的信息系统</div>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="mini-stat green">
              <div class="mini-value">{{ personal.my_systems.summary.linked }}</div>
              <div class="mini-label">已关联虚拟机</div>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="mini-stat orange">
              <div class="mini-value">{{ personal.my_systems.summary.unlinked }}</div>
              <div class="mini-label">未关联虚拟机</div>
            </div>
          </el-col>
        </el-row>
        <div class="table-card">
          <el-table :data="personal.my_systems.items" stripe size="small" style="width:100%" max-height="380">
            <template #empty>
              <el-empty description="暂无认领的信息系统" :image-size="60" />
            </template>
            <el-table-column prop="system_name" label="信息系统名称" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="sys-name-cell">
                  <span class="sys-name-text">{{ row.system_name }}</span>
                  <el-tooltip v-if="authStore.can('info_systems','edit')" content="编辑信息系统" placement="top">
                    <el-button class="sys-edit-btn" link type="primary" :icon="Edit" size="small" @click.stop="goEditSystem(row)" />
                  </el-tooltip>
                </span>
              </template>
            </el-table-column>
            <el-table-column label="域名" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.domains?.length">
                  <template v-for="(d, i) in row.domains" :key="d">
                    <el-link v-if="row.entry_url" type="primary" :underline="false" :href="row.entry_url" target="_blank" rel="noopener">{{ d }}</el-link>
                    <span v-else>{{ d }}</span>
                    <span v-if="i < row.domains.length - 1">, </span>
                  </template>
                </template>
                <el-link v-else-if="row.domain && row.entry_url" type="primary" :underline="false" :href="row.entry_url" target="_blank" rel="noopener">{{ row.domain }}</el-link>
                <span v-else>{{ row.domain || '-' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="ip_address" label="IP 地址" width="150" show-overflow-tooltip />
            <el-table-column prop="vendor_name" label="建设单位" min-width="150" show-overflow-tooltip />
            <el-table-column label="关联虚拟机" width="120" align="center">
              <template #default="{ row }">
                <el-link v-if="row.vm_count > 0 && authStore.can('monitor_link','view')" type="primary" :underline="false" @click="goSystemLink(row)">
                  {{ row.vm_count }} 台
                </el-link>
                <span v-else-if="row.vm_count > 0">{{ row.vm_count }} 台</span>
                <span v-else class="sub-text">0 台</span>
              </template>
            </el-table-column>
            <el-table-column label="关联状态" width="100">
              <template #default="{ row }">
                <el-tag :type="row.linked ? 'success' : 'warning'" size="small">{{ row.linked ? '已关联' : '未关联' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="108" fixed="right">
              <template #default="{ row }">
                <el-tooltip v-if="authStore.can('monitor_link','edit')" content="资产关联" placement="top">
                  <el-button link type="success" :icon="Link" size="small" @click="goSystemLink(row)"/>
                </el-tooltip>
                <el-tooltip v-if="authStore.can('monitor_link','view')" content="查看" placement="top">
                  <el-button link type="primary" :icon="View" size="small" @click="goSystemLink(row)"/>
                </el-tooltip>
                <el-tooltip v-if="authStore.can('info_systems','edit')" content="撤销认领" placement="top">
                  <el-button link type="warning" :icon="RefreshLeft" size="small" @click="handleRevokeSystem(row)"/>
                </el-tooltip>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- ═══════════ 四、我的域名 ═══════════ -->
        <div class="section-head">
          <h3 class="section-title">我的域名 <span class="section-sub">域名 IP 及 F5 链路与虚拟机关联情况</span></h3>
          <el-button link type="primary" @click="router.push('/task-overview/domains')">查看全部 <el-icon><Right /></el-icon></el-button>
        </div>
        <el-row :gutter="12" class="stat-grid">
          <el-col :xs="24" :sm="8">
            <div class="mini-stat">
              <div class="mini-value">{{ personal.my_domains.summary.total }}</div>
              <div class="mini-label">我认领的域名</div>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="mini-stat green">
              <div class="mini-value">{{ personal.my_domains.summary.linked }}</div>
              <div class="mini-label">已关联虚拟机</div>
            </div>
          </el-col>
          <el-col :xs="24" :sm="8">
            <div class="mini-stat orange">
              <div class="mini-value">{{ personal.my_domains.summary.unlinked }}</div>
              <div class="mini-label">未关联虚拟机</div>
            </div>
          </el-col>
        </el-row>
        <div class="table-card">
          <el-table :data="personal.my_domains.items" stripe size="small" style="width:100%" max-height="380">
            <template #empty>
              <el-empty description="暂无认领的域名" :image-size="60" />
            </template>
            <el-table-column prop="domain_name" label="域名" min-width="200" show-overflow-tooltip />
            <el-table-column label="解析 IP" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.resolved_ips?.length ? row.resolved_ips.join(', ') : (row.ip_address || '-') }}</template>
            </el-table-column>
            <el-table-column label="F5 链路" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.f5_chain?.length">
                  <span v-for="(c, i) in row.f5_chain.slice(0, 2)" :key="i">
                    {{ c.vs_name || c.vs_ip }}<span v-if="c.pool_name"> → {{ c.pool_name }}</span><span v-if="i < Math.min(row.f5_chain.length, 2) - 1">；</span>
                  </span>
                  <span v-if="row.f5_chain.length > 2" class="sub-text"> 等 {{ row.f5_chain.length }} 条</span>
                </template>
                <span v-else class="sub-text">无</span>
              </template>
            </el-table-column>
            <el-table-column label="关联虚拟机" width="120" align="center">
              <template #default="{ row }">
                <el-link v-if="row.vm_count > 0" type="primary" :underline="false" @click="openLinkDialog(row.domain_name, row.vms, row.f5_chain)">
                  {{ row.vm_count }} 台
                </el-link>
                <span v-else class="sub-text">0 台</span>
              </template>
            </el-table-column>
            <el-table-column label="关联状态" width="100">
              <template #default="{ row }">
                <el-tag :type="row.linked ? 'success' : 'warning'" size="small">{{ row.linked ? '已关联' : '未关联' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="84" fixed="right">
              <template #default="{ row }">
                <el-tooltip content="查看关联" placement="top">
                  <el-button link type="primary" :icon="View" size="small" @click="openLinkDialog(row.domain_name, row.vms, row.f5_chain)"/>
                </el-tooltip>
                <el-tooltip v-if="authStore.can('assets','edit')" content="撤销认领" placement="top">
                  <el-button link type="warning" :icon="RefreshLeft" size="small" @click="handleRevokeDomain(row)"/>
                </el-tooltip>
              </template>
            </el-table-column>
          </el-table>
        </div>
        <!-- ═══════════ 五、我的虚拟机 ═══════════ -->
        <div class="section-head">
          <h3 class="section-title">我的虚拟机 <span class="section-sub">已认领虚拟机的备份、椒图与告警情况</span></h3>
          <el-button link type="primary" @click="router.push('/task-overview/vms')">查看全部 <el-icon><Right /></el-icon></el-button>
        </div>
        <el-row :gutter="12" class="stat-grid">
          <el-col :xs="12" :sm="8" :md="4">
            <div class="mini-stat" @click="router.push('/task-overview/vms')">
              <div class="mini-value">{{ personal.my_vms.summary.total }}</div>
              <div class="mini-label">已认领虚拟机</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="8" :md="4">
            <div class="mini-stat green" @click="goVMList('backup')">
              <div class="mini-value">{{ personal.my_vms.summary.backed_up }}</div>
              <div class="mini-label">已备份</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="8" :md="4">
            <div class="mini-stat orange" @click="goVMList('no_backup')">
              <div class="mini-value">{{ personal.my_vms.summary.not_backed_up }}</div>
              <div class="mini-label">未备份</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="8" :md="4">
            <div class="mini-stat purple" @click="goVMList('qax')">
              <div class="mini-value">{{ personal.my_vms.summary.qax_installed }}</div>
              <div class="mini-label">已装椒图</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="8" :md="4">
            <div class="mini-stat orange" @click="goVMList('no_qax')">
              <div class="mini-value">{{ personal.my_vms.summary.qax_missing }}</div>
              <div class="mini-label">未装椒图</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="8" :md="4">
            <div class="mini-stat red" @click="goVMList('alerts')">
              <div class="mini-value">{{ personal.my_vms.summary.alerts_total }}</div>
              <div class="mini-label">椒图告警<span v-if="personal.my_vms.summary.alerts_unhandled">（未处置 {{ personal.my_vms.summary.alerts_unhandled }}）</span></div>
            </div>
          </el-col>
        </el-row>

        <div class="table-card">
          <el-table :data="personal.my_vms.items" stripe size="small" style="width:100%">
            <template #empty>
              <el-empty description="暂未认领虚拟机" :image-size="60" />
            </template>
            <el-table-column label="虚拟机名称" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">
                <el-link type="primary" :underline="false" @click="goVMDetail(row.vm_name)">{{ row.vm_name }}</el-link>
              </template>
            </el-table-column>
            <el-table-column prop="system_names" label="系统名称" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.system_names || '-' }}</template>
            </el-table-column>
            <el-table-column prop="roles" label="角色" width="90" show-overflow-tooltip>
              <template #default="{ row }">{{ row.roles || '-' }}</template>
            </el-table-column>
            <el-table-column prop="primary_ip" label="IP 地址" width="130" />
            <el-table-column label="电源" width="70">
              <template #default="{ row }">
                <el-tag :type="row.power_state === 'poweredOn' ? 'success' : 'info'" size="small">
                  {{ row.power_state === 'poweredOn' ? '开机' : '关机' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="os_name" label="操作系统" min-width="150" show-overflow-tooltip />
            <el-table-column label="备份状态" width="150">
              <template #default="{ row }">
                <template v-if="row.backup.has_backup">
                  <el-tag :type="row.backup.stale ? 'warning' : 'success'" size="small">{{ row.backup.stale ? '备份过期' : '已备份' }}</el-tag>
                  <span v-if="row.backup.last_backup_time" class="sub-text">{{ formatDate(row.backup.last_backup_time) }}</span>
                </template>
                <el-tag v-else type="danger" size="small">未备份</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="椒图状态" width="130">
              <template #default="{ row }">
                <template v-if="row.qax.installed && row.qax.server">
                  <el-tag :type="qaxOnlineType(row.qax.server)" size="small">{{ qaxOnlineLabel(row.qax.server) }}</el-tag>
                  <span class="sub-text">{{ row.qax.server.machine_name }}</span>
                </template>
                <el-tag v-else type="info" size="small">未安装</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="椒图告警" width="120">
              <template #default="{ row }">
                <el-link v-if="row.alerts.total > 0" type="danger" :underline="false" @click="goVMDetail(row.vm_name)">
                  {{ row.alerts.total }} 条
                </el-link>
                <span v-else class="sub-text">0</span>
                <span v-if="row.alerts.unhandled > 0" class="sub-text">未处置 {{ row.alerts.unhandled }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="84" fixed="right">
              <template #default="{ row }">
                <el-tooltip content="虚拟机详情" placement="top">
                  <el-button link type="primary" :icon="View" size="small" @click="goVMDetail(row.vm_name)"/>
                </el-tooltip>
                <el-tooltip v-if="authStore.can('assets','edit')" content="撤销认领" placement="top">
                  <el-button link type="warning" :icon="RefreshLeft" size="small" @click="handleRevokeVM(row)"/>
                </el-tooltip>
              </template>
            </el-table-column>
          </el-table>
        </div>

      </template>

      <!-- ═══════════ 管理视图（管理员/部门管理员） ═══════════ -->
      <el-collapse v-if="(isAllScope || isDeptUnitScope) && legacy" v-model="adminPanels" class="admin-collapse">
        <el-collapse-item name="dept" v-if="isAllScope">
          <template #title><span class="collapse-title">部门汇总信息</span></template>
          <el-table :data="legacy.dept_details" stripe max-height="460" size="small" :default-sort="{prop:'vm',order:'descending'}">
            <el-table-column prop="dept_name" label="部门" min-width="160" show-overflow-tooltip sortable />
            <el-table-column label="虚拟机" width="140" align="center" prop="vm" sortable>
              <template #default="{row}">
                <el-link type="primary" :underline="false" @click="goDept(row.dept_id, row.dept_name, 'vm')">{{ row.vm }}</el-link>
                <span style="font-size:11px;color:#909399;white-space:nowrap">（<el-link type="success" :underline="false" @click="goDept(row.dept_id, row.dept_name, 'vm_on')" style="font-size:11px">{{ row.vm_on || 0 }}开</el-link>/<el-link type="danger" :underline="false" @click="goDept(row.dept_id, row.dept_name, 'vm_off')" style="font-size:11px">{{ row.vm_off || 0 }}关</el-link>）</span>
              </template>
            </el-table-column>
            <el-table-column label="域名" width="80" align="center">
              <template #default="{row}"><el-link type="primary" :underline="false" @click="goDept(row.dept_id, row.dept_name, 'domains')">{{ row.domain }}</el-link></template>
            </el-table-column>
            <el-table-column label="信息系统" width="90" align="center">
              <template #default="{row}"><el-link type="primary" :underline="false" @click="goDept(row.dept_id, row.dept_name, 'is')">{{ row.is_count }}</el-link></template>
            </el-table-column>
            <el-table-column label="已备份" width="70" align="center">
              <template #default="{row}">
                <el-link type="primary" :underline="false" @click="goDept(row.dept_id, row.dept_name, 'backup')" v-if="row.backup">{{ row.backup }}</el-link>
                <span v-else>0</span>
              </template>
            </el-table-column>
            <el-table-column label="已装椒图" width="80" align="center">
              <template #default="{row}">
                <el-link type="primary" :underline="false" @click="goDept(row.dept_id, row.dept_name, 'qax')" v-if="row.qax">{{ row.qax }}</el-link>
                <span v-else>0</span>
              </template>
            </el-table-column>
            <el-table-column label="管理员" width="70" align="center">
              <template #default="{row}">
                <el-popover v-if="row.admin_count" placement="right" :width="300" trigger="click">
                  <template #reference><el-link type="primary" :underline="false">{{ row.admin_count }}</el-link></template>
                  <el-table :data="row.admins" size="small" max-height="300">
                    <el-table-column prop="name" label="姓名" width="70" />
                    <el-table-column prop="gh" label="工号" width="80" />
                    <el-table-column prop="dept" label="单位" min-width="100" show-overflow-tooltip />
                    <el-table-column prop="mobile" label="电话" width="100" />
                  </el-table>
                </el-popover>
                <span v-else>0</span>
              </template>
            </el-table-column>
          </el-table>
        </el-collapse-item>
        <el-collapse-item name="members" v-if="isDeptUnitScope && legacy.members">
          <template #title><span class="collapse-title">本部门人员清单</span></template>
          <el-table :data="legacy.members" stripe size="small">
            <el-table-column prop="name" label="姓名" width="80" />
            <el-table-column prop="gh" label="工号" width="90" />
            <el-table-column label="虚拟机" width="150" align="center">
              <template #default="{row}">
                <template v-if="row.vm">
                  <el-link type="primary" :underline="false" @click="goMemberAssets(row, 'vm')">{{ row.vm }}</el-link>
                  <span style="font-size:11px;color:#909399;white-space:nowrap">（<span style="color:#10b981">{{ row.vm_on || 0 }}开</span>/<span style="color:#ef4444">{{ row.vm_off || 0 }}关</span>）</span>
                </template>
                <span v-else>0</span>
              </template>
            </el-table-column>
            <el-table-column label="域名" width="80" align="center">
              <template #default="{row}">
                <el-link type="primary" :underline="false" @click="goMemberAssets(row, 'domains')" v-if="row.domain">{{ row.domain }}</el-link>
                <span v-else>0</span>
              </template>
            </el-table-column>
            <el-table-column label="信息系统" width="90" align="center">
              <template #default="{row}">
                <el-link type="primary" :underline="false" @click="goMemberAssets(row, 'is')" v-if="row.is_count">{{ row.is_count }}</el-link>
                <span v-else>0</span>
              </template>
            </el-table-column>
            <el-table-column label="已备份" width="70" align="center">
              <template #default="{row}">
                <el-link type="primary" :underline="false" @click="goMemberAssets(row, 'backup')" v-if="row.backup">{{ row.backup }}</el-link>
                <span v-else>0</span>
              </template>
            </el-table-column>
            <el-table-column label="已装椒图" width="80" align="center">
              <template #default="{row}">
                <el-link type="primary" :underline="false" @click="goMemberAssets(row, 'qax')" v-if="row.qax">{{ row.qax }}</el-link>
                <span v-else>0</span>
              </template>
            </el-table-column>
          </el-table>
        </el-collapse-item>
      </el-collapse>
    </div>

    <!-- 关联虚拟机弹窗 -->
    <el-dialog v-model="linkDialog.visible" :title="linkDialog.title" width="680px" destroy-on-close>
      <template v-if="linkDialog.chain?.length">
        <div class="dialog-sub-title">F5 链路</div>
        <el-table :data="linkDialog.chain" size="small" border style="margin-bottom:14px">
          <el-table-column prop="vs_name" label="VS 名称" min-width="140" show-overflow-tooltip />
          <el-table-column label="VS 地址" width="160">
            <template #default="{ row }">{{ row.vs_ip }}{{ row.vs_port ? ':' + row.vs_port : '' }}</template>
          </el-table-column>
          <el-table-column prop="pool_name" label="Pool" min-width="140" show-overflow-tooltip />
          <el-table-column prop="rule_name" label="Rule" min-width="120" show-overflow-tooltip />
        </el-table>
      </template>
      <div class="dialog-sub-title">关联虚拟机（{{ linkDialog.vms.length }} 台）</div>
      <el-table :data="linkDialog.vms" size="small" stripe max-height="360">
        <template #empty><el-empty description="未关联到虚拟机" :image-size="50" /></template>
        <el-table-column prop="vm_name" label="虚拟机名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="ip_address" label="IP 地址" min-width="140" show-overflow-tooltip />
        <el-table-column label="电源" width="80">
          <template #default="{ row }">
            <el-tag :type="row.power_state === 'poweredOn' ? 'success' : 'info'" size="small">
              {{ row.power_state === 'poweredOn' ? '开机' : '关机' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="关联方式" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="row.via === 'f5' ? 'warning' : row.via === 'linked' ? 'success' : ''">
              {{ viaLabel(row.via) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="角色" width="90">
          <template #default="{ row }">{{ row.role || '-' }}</template>
        </el-table-column>
        <el-table-column prop="notes" label="备注" min-width="120" show-overflow-tooltip />
      </el-table>
    </el-dialog>

  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import { getTaskOverview, getPersonalOverview, revokeMyVM, revokeMyDomain, revokeMySystem } from '@/api/task-overview'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Right, Monitor, Link, DataBoard, Plus, Promotion, Document as DocumentIcon, View, RefreshLeft, Edit } from '@element-plus/icons-vue'

const router = useRouter()
const authStore = useAuthStore()
const loading = ref(false)
const personal = ref(null)
const legacy = ref(null)
const adminPanels = ref([])
// 待办任务数据范围由授权管理配置：all=全校(dept_details)、dept/unit=本部门/本单位(members)、self=本人
const taskScope = computed(() => authStore.dataScope('task_overview'))
const isAllScope = computed(() => taskScope.value === 'all')
const isDeptUnitScope = computed(() => ['dept', 'unit'].includes(taskScope.value))

const linkDialog = reactive({ visible: false, title: '', vms: [], chain: [] })

async function handleRevokeVM(row) {
  try {
    await ElMessageBox.confirm(`确定撤销认领虚拟机「${row.vm_name}」？撤销后将清空该虚拟机的负责人，并恢复为未认领状态。`, '撤销认领确认', { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' })
  } catch { return }
  try {
    const res = await revokeMyVM(row.vm_id)
    ElMessage.success(res.message || '已撤销认领')
    await refresh()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '撤销失败')
  }
}

async function handleRevokeSystem(row) {
  try {
    await ElMessageBox.confirm(`确定撤销认领信息系统「${row.system_name}」？撤销后将清空该系统的管理员（认领）信息。`, '撤销认领确认', { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' })
  } catch { return }
  try {
    const res = await revokeMySystem(row.id)
    ElMessage.success(res.message || '已撤销认领')
    await refresh()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '撤销失败')
  }
}

async function handleRevokeDomain(row) {
  try {
    await ElMessageBox.confirm(`确定撤销认领域名「${row.domain_name}」？撤销后将清空该域名的认领信息并恢复为未认领状态。`, '撤销认领确认', { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' })
  } catch { return }
  try {
    const res = await revokeMyDomain(row.domain_name)
    ElMessage.success(res.message || '已撤销认领')
    await refresh()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '撤销失败')
  }
}

function formatDate(val) {
  if (!val) return ''
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function qaxOnlineLabel(srv) {
  if (srv.online_status === 1 && srv.run_status === 1) return '在线'
  if (srv.online_status === 1) return 'Agent停'
  return '离线'
}
function qaxOnlineType(srv) {
  if (srv.online_status === 1 && srv.run_status === 1) return 'success'
  if (srv.online_status === 1) return 'warning'
  return 'danger'
}

function viaLabel(via) {
  if (via === 'linked') return '资产关联'
  if (via === 'f5') return 'F5 链路'
  if (via === 'manual') return '手动关联'
  if (via === 'direct') return 'IP 直连'
  return '域名关联'
}

function goClaimSpecific(kind, unassigned) {
  const todo = personal.value?.todo || {}
  const deptCount = kind === 'vm' ? todo.vm_unclaimed_dept : kind === 'domain' ? todo.domain_unclaimed_dept : todo.is_unclaimed_dept
  const tab = kind === 'vm' ? 'vms' : kind === 'domain' ? 'domains' : 'systems'
  const query = { tab, claimed: 'no' }
  if (unassigned) {
    query.dept_id = -1
  } else if (todo.dept_id) {
    query.dept_id = todo.dept_id
  } else if (deptCount === 0 && todo.dept_id == null) {
    query.dept_id = -1
  }
  router.push({ path: '/sys/assets', query })
}

function goClaim(kind) {
  const todo = personal.value?.todo || {}
  const deptCount = kind === 'vm' ? todo.vm_unclaimed_dept : kind === 'domain' ? todo.domain_unclaimed_dept : todo.is_unclaimed_dept
  // 卡片默认跳转：本单位有未认领则看本单位，否则看未关联部门
  goClaimSpecific(kind, !(deptCount > 0))
}

function openExternal(url) {
  if (!url) return
  window.open(url, '_blank', 'noopener')
}

function goVMList(filter) {
  router.push({ path: '/task-overview/vms', query: filter ? { filter } : {} })
}

function goVMDetail(name) {
  router.push({ path: '/task-overview/vm', query: { name } })
}

function goEditSystem(row) {
  router.push({ path: '/sys/info-systems', query: { edit: row.id } })
}

function goSystemLink(row) {
  // 进入资产关联页面并选中对应信息系统
  router.push({ path: '/monitor/link', query: { system_id: row.id } })
}

function openLinkDialog(title, vms, chain) {
  linkDialog.title = title + ' - 关联虚拟机'
  linkDialog.vms = vms || []
  linkDialog.chain = chain || []
  linkDialog.visible = true
}

// ── 管理视图跳转（沿用旧版逻辑） ──
function goMemberAssets(row, type) {
  const q = { search: row.name }
  if (type === 'vm') router.push({ path: '/sys/assets', query: q })
  else if (type === 'domains') router.push({ path: '/sys/assets', query: { ...q, tab: 'domains' } })
  else if (type === 'is') router.push({ path: '/sys/assets', query: { ...q, tab: 'systems' } })
  else if (type === 'backup') router.push({ path: '/sys/assets', query: { search: row.name, has_backup: 'yes' } })
  else if (type === 'qax') router.push({ path: '/sys/assets', query: { search: row.name, has_qax: 'yes' } })
}
function goDept(deptId, deptName, type) {
  const base = isAllScope.value ? {} : { dept_id: deptId }
  if (type === 'vm') router.push({ path: '/sys/assets', query: base })
  else if (type === 'vm_on') router.push({ path: '/sys/assets', query: { ...base, power_state: 'poweredOn' } })
  else if (type === 'vm_off') router.push({ path: '/sys/assets', query: { ...base, power_state: 'poweredOff' } })
  else if (type === 'domains') router.push({ path: '/sys/assets', query: { ...base, tab: 'domains' } })
  else if (type === 'is') router.push({ path: '/sys/assets', query: { ...base, tab: 'systems' } })
  else if (type === 'backup') router.push({ path: '/sys/assets', query: { ...base, has_backup: 'yes' } })
  else if (type === 'qax') router.push({ path: '/sys/assets', query: { ...base, has_qax: 'yes' } })
}

async function refresh() {
  loading.value = true
  try {
    personal.value = await getPersonalOverview()
  } catch { /* 错误由拦截器提示 */ }
  finally { loading.value = false }
  if (taskScope.value !== 'self') {
    try { legacy.value = await getTaskOverview() } catch { /* */ }
  }
}

onMounted(refresh)
</script>

<style scoped>
.task-overview { max-width: 1400px; }
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.header-left { display: flex; align-items: center; gap: 12px; }
.header-left h2 { margin: 0; font-size: 22px; font-weight: 700; color: var(--color-text); }
.header-right { display: flex; align-items: center; gap: 12px; }
.greeting { font-size: 13px; color: var(--color-text-secondary); }
.scope-pill { font-size: 12px; padding: 2px 10px; border-radius: 10px; background: rgba(64,158,255,.1); color: var(--color-primary); }

.section-title { font-size: 15px; font-weight: 700; color: var(--color-text); margin: 20px 0 12px; padding-left: 10px; border-left: 3px solid var(--color-primary); }
.section-sub { font-size: 12px; font-weight: 400; color: var(--color-text-secondary); margin-left: 8px; }
.section-head { display: flex; justify-content: space-between; align-items: center; }
.section-head .section-title { margin-bottom: 12px; }

.card-row { margin-bottom: 4px; }
.todo-card { position: relative; display: flex; align-items: center; gap: 14px; padding: 18px; border-radius: 12px; background: var(--color-bg-card); border: 1px solid var(--color-border); cursor: pointer; transition: all .2s; overflow: hidden; }
.todo-card:hover { transform: translateY(-2px); box-shadow: 0 6px 18px rgba(0,0,0,.08); }
.todo-vm:hover { border-color: #409eff; }
.todo-domain:hover { border-color: #10b981; }
.todo-sys:hover { border-color: #f59e0b; }
.todo-icon { width: 48px; height: 48px; border-radius: 12px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.todo-vm .todo-icon { background: rgba(64,158,255,.12); color: #409eff; }
.todo-domain .todo-icon { background: rgba(16,185,129,.12); color: #10b981; }
.todo-sys .todo-icon { background: rgba(245,158,11,.14); color: #f59e0b; }
.todo-body { flex: 1; min-width: 0; }
.todo-label { font-size: 14px; font-weight: 700; color: var(--color-text); letter-spacing: .2px; }
.todo-count { font-size: 28px; font-weight: 700; color: var(--color-text); line-height: 1.2; margin: 2px 0; }
.todo-count .unit { font-size: 12px; font-weight: 400; color: var(--color-text-secondary); margin-left: 3px; }
.todo-desc { font-size: 12px; color: var(--color-text-secondary); display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.todo-desc .dot { color: #c0c4cc; }
.todo-break-link { cursor: pointer; transition: color .15s; }
.todo-break-link:hover { color: var(--color-primary); text-decoration: underline; }
.todo-action { font-size: 13px; color: var(--color-primary); display: flex; align-items: center; gap: 2px; white-space: nowrap; }

.quick-card { display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-radius: 10px; background: var(--color-bg-card); border: 1px solid var(--color-border); cursor: pointer; transition: all .2s; margin-bottom: 4px; }
.quick-card:hover { border-color: var(--color-primary); box-shadow: 0 4px 12px rgba(99,102,241,.12); }
.quick-icon { width: 40px; height: 40px; border-radius: 10px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.quick-blue { background: rgba(64,158,255,.12); color: #409eff; }
.quick-green { background: rgba(16,185,129,.12); color: #10b981; }
.quick-orange { background: rgba(245,158,11,.14); color: #f59e0b; }
.quick-text { flex: 1; min-width: 0; }
.quick-title { font-size: 14px; font-weight: 600; color: var(--color-text); }
.quick-desc { font-size: 12px; color: var(--color-text-secondary); margin-top: 2px; }
.quick-arrow { color: #c0c4cc; }

.stat-grid { margin-bottom: 12px; }
.mini-stat { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 14px 12px; text-align: center; cursor: pointer; transition: all .2s; margin-bottom: 8px; }
.mini-stat:hover { border-color: var(--color-primary); transform: translateY(-1px); }
.mini-value { font-size: 24px; font-weight: 700; color: var(--color-text); line-height: 1.2; }
.mini-label { font-size: 12px; color: var(--color-text-secondary); margin-top: 4px; }
.mini-stat.green .mini-value { color: #10b981; }
.mini-stat.orange .mini-value { color: #f59e0b; }
.mini-stat.purple .mini-value { color: #8b5cf6; }
.mini-stat.red .mini-value { color: #ef4444; }

.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 8px; }
.sys-name-cell { display: inline-flex; align-items: center; gap: 4px; max-width: 100%; }
.sys-name-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sys-edit-btn { opacity: 0; transition: opacity .15s ease; }
.sys-name-cell:hover .sys-edit-btn, .sys-edit-btn:focus { opacity: 1; }
@media (hover: none) { .sys-edit-btn { opacity: 1; } }
.task-overview .el-button.is-link + .el-button.is-link { margin-left: 6px; }
.sub-text { font-size: 11px; color: #909399; margin-left: 6px; }
.admin-collapse { margin-top: 28px; }
.collapse-title { font-weight: 600; }
.dialog-sub-title { font-size: 13px; font-weight: 600; margin: 0 0 8px; color: var(--color-text); }
</style>
