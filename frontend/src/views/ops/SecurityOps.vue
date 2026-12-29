<template>
  <div class="security-ops-page">
    <div class="page-header">
      <div>
        <h2>安全运维</h2>
        <p class="page-desc">椒图主机安全 · 告警处置 · 进程与系统用户 · 虚拟机负责人关联</p>
      </div>
      <div class="header-actions">
        <el-button :icon="Refresh" :loading="loadingServers" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <!-- 安全指标概览 -->
    <div class="summary-row">
      <div class="summary-card" @click="switchToServers('')">
        <div class="summary-icon all"><el-icon :size="18"><Monitor /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.server_total || 0 }}</div>
          <div class="summary-label">纳管服务器</div>
        </div>
      </div>
      <div class="summary-card danger" @click="switchToAlerts(0)">
        <div class="summary-icon danger"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.alert_unhandled || 0 }}</div>
          <div class="summary-label">未处置告警</div>
        </div>
      </div>
      <div class="summary-card danger" @click="switchToAlerts(0, 'CRITICAL_RISK')">
        <div class="summary-icon danger"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.alert_critical_unhandled || 0 }}</div>
          <div class="summary-label">严重未处置</div>
        </div>
      </div>
      <div class="summary-card warning" @click="switchToAlerts(0, 'HIGH_RISK')">
        <div class="summary-icon warning"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.alert_high_unhandled || 0 }}</div>
          <div class="summary-label">高危未处置</div>
        </div>
      </div>
      <div class="summary-card warning" @click="switchToServers('high')">
        <div class="summary-icon warning"><el-icon :size="18"><Monitor /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.servers_with_unhandled || 0 }}</div>
          <div class="summary-label">存在未处置告警服务器</div>
        </div>
      </div>
      <div class="summary-card" @click="switchToAlerts(null)">
        <div class="summary-icon primary"><el-icon :size="18"><Search /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.alert_total || 0 }}</div>
          <div class="summary-label">告警总数</div>
        </div>
      </div>
    </div>

    <div class="table-card">
      <el-tabs v-model="activeTab" class="ops-tabs">
        <!-- ═══════════ 服务器安全 ═══════════ -->
        <el-tab-pane label="服务器安全" name="servers">
          <div class="filter-bar">
            <el-input v-model="serverFilters.search" placeholder="搜索服务器 / IP / 虚拟机 / 负责人 / 部门 / 分组" clearable style="width:340px" @keyup.enter="searchServers" @clear="searchServers">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select v-model="serverFilters.risk" placeholder="风险筛选" clearable style="width:150px" @change="searchServers">
              <el-option label="存在未处置告警" value="unhandled" />
              <el-option label="存在未处置高危/严重" value="high" />
              <el-option label="存在未处置严重" value="critical" />
              <el-option label="无未处置告警" value="normal" />
            </el-select>
            <el-button type="primary" @click="searchServers">查询</el-button>
            <el-button @click="resetServerFilters">重置</el-button>
            <span class="total-hint">共 {{ serverPage.total }} 台</span>
          </div>
          <el-table :data="serverPage.items" stripe v-loading="loadingServers" style="width:100%" row-key="id">
            <template #empty><el-empty description="暂无椒图服务器数据" :image-size="70" /></template>
            <el-table-column label="风险等级" width="96" fixed>
              <template #default="{ row }">
                <el-tag :type="riskTag(row.risk_level)" size="small" effect="dark">{{ riskLabel(row.risk_level) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="服务器" min-width="190" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.machine_name || '-' }}</div>
                <div class="sub-line">{{ row.ipv4 || '-' }}<span v-if="row.intranet_ip"> / {{ row.intranet_ip }}</span></div>
              </template>
            </el-table-column>
            <el-table-column label="虚拟机" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.vm_name">
                  <el-link type="primary" :underline="false" @click="goVM(row)">{{ row.vm_name }}</el-link>
                  <div class="sub-line">{{ row.vm_os_name || '-' }} · {{ row.vm_power_state === 'poweredOn' ? '开机' : '关机' }}</div>
                </template>
                <span v-else class="text-muted">未匹配虚拟机</span>
              </template>
            </el-table-column>
            <el-table-column label="负责人 / 归属" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.owner_name || row.system_owners">
                  <div class="strong-name">
                    {{ row.owner_name || row.system_owners }}
                    <span v-if="row.owner_gh && row.owner_name && !row.owner_name.includes(row.owner_gh)" class="sub-inline">({{ row.owner_gh }})</span>
                  </div>
                  <div class="sub-line">{{ row.department_name || '-' }}<span v-if="row.system_owners && row.owner_name && row.system_owners !== row.owner_name"> · 系统负责人: {{ row.system_owners }}</span></div>
                </template>
                <span v-else class="text-muted">未认领 / 未关联</span>
              </template>
            </el-table-column>
            <el-table-column label="安全问题" min-width="210">
              <template #default="{ row }">
                <div class="issue-tags">
                  <el-tag v-if="row.alert_critical_unhandled" type="danger" size="small" effect="dark">严重 {{ row.alert_critical_unhandled }}</el-tag>
                  <el-tag v-if="row.alert_high_unhandled" type="danger" size="small">高危 {{ row.alert_high_unhandled }}</el-tag>
                  <el-tag v-if="row.alert_middle_unhandled" type="warning" size="small">中危 {{ row.alert_middle_unhandled }}</el-tag>
                  <el-tag v-if="row.alert_low_unhandled" type="info" size="small">低危 {{ row.alert_low_unhandled }}</el-tag>
                  <el-tag v-if="!row.alert_unhandled" type="success" size="small" effect="plain">{{ row.alert_total ? '已处置' : '无告警' }}</el-tag>
                </div>
                <div class="sub-line">未处置 {{ row.alert_unhandled }} / 总告警 {{ row.alert_total }}<span v-if="row.latest_alert_ts"> · 最近 {{ formatTs(row.latest_alert_ts) }}</span></div>
              </template>
            </el-table-column>
            <el-table-column label="主机资产" min-width="150">
              <template #default="{ row }">
                <div class="asset-counts">
                  <span>进程 <b>{{ row.process_count }}</b></span>
                  <span>用户 <b>{{ row.system_user_count }}</b></span>
                  <span>端口 <b>{{ row.port_count }}</b></span>
                  <span>软件 <b>{{ row.software_count }}</b></span>
                </div>
                <div class="sub-line">{{ row.machine_group || '-' }} · {{ row.online_status === 1 && row.run_status === 1 ? '在线' : row.online_status === 1 ? 'Agent停' : '离线' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="122" fixed="right" align="center">
              <template #default="{ row }">
                <div class="action-icons">
                  <el-tooltip content="查看安全详情" placement="top">
                    <el-button link type="primary" :icon="View" size="small" @click="openServerDetail(row)" />
                  </el-tooltip>
                  <el-tooltip v-if="row.alert_total > 0" content="查看告警明细" placement="top">
                    <el-button link type="warning" :icon="Warning" size="small" @click="viewServerAlerts(row)" />
                  </el-tooltip>
                  <el-tooltip v-if="row.vm_name" content="查看虚拟机" placement="top">
                    <el-button link type="success" :icon="Monitor" size="small" @click="goVM(row)" />
                  </el-tooltip>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="serverPage.total > 0">
            <el-pagination v-model:current-page="serverPage.page" v-model:page-size="serverPage.size" :total="serverPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchServers" @current-change="fetchServers" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 告警明细 ═══════════ -->
        <el-tab-pane label="告警明细" name="alerts">
          <div class="filter-bar">
            <el-input v-model="alertFilters.search" placeholder="搜索服务器 / IP / 告警类型 / 威胁来源 / 描述" clearable style="width:320px" @keyup.enter="searchAlerts" @clear="searchAlerts">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select v-model="alertFilters.level" placeholder="风险等级" clearable style="width:120px" @change="searchAlerts">
              <el-option label="严重" value="CRITICAL_RISK" />
              <el-option label="高危" value="HIGH_RISK" />
              <el-option label="中危" value="MIDDLE_RISK" />
              <el-option label="低危" value="LOW_RISK" />
            </el-select>
            <el-select v-model="alertFilters.deal_status" placeholder="处置状态" clearable style="width:120px" @change="searchAlerts">
              <el-option label="未处置" :value="0" />
              <el-option label="已处置" :value="1" />
            </el-select>
            <el-tag v-if="alertFilters.server_id" closable type="primary" effect="plain" @close="clearAlertServer">服务器：{{ alertFilters.server_name }}</el-tag>
            <el-button type="primary" @click="searchAlerts">查询</el-button>
            <el-button @click="resetAlertFilters">重置</el-button>
            <span class="total-hint">共 {{ alertPage.total }} 条</span>
          </div>
          <el-table :data="alertPage.items" stripe v-loading="loadingAlerts" style="width:100%" row-key="id">
            <template #empty><el-empty description="暂无告警数据" :image-size="70" /></template>
            <el-table-column label="时间" width="150">
              <template #default="{ row }">{{ formatTs(row.standard_timestamp) }}</template>
            </el-table-column>
            <el-table-column label="风险等级" width="84" align="center">
              <template #default="{ row }">
                <el-tag :type="levelTag(row.level_desc)" size="small" effect="dark">{{ row.level_label || levelLabel(row.level_desc) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="服务器 / 虚拟机" min-width="190" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.machine_name || '-' }}</div>
                <div class="sub-line">{{ row.vm_name || '未匹配虚拟机' }} · {{ row.inner_ip || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="负责人" width="120" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.owner_name">
                  {{ row.owner_name }}<span v-if="row.owner_gh" class="sub-inline">({{ row.owner_gh }})</span>
                </template>
                <span v-else class="text-muted">-</span>
              </template>
            </el-table-column>
            <el-table-column label="告警类型 / 描述" min-width="260" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.type_name || '-' }}</div>
                <div class="sub-line">{{ row.text || row.description || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="threat_source" label="威胁来源" width="150" show-overflow-tooltip />
            <el-table-column prop="attack_ip" label="攻击 IP" width="130" show-overflow-tooltip />
            <el-table-column label="处置状态" width="86" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.deal_status === 1" type="success" size="small">已处置</el-tag>
                <el-tag v-else type="danger" size="small" effect="plain">未处置</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="60" fixed="right" align="center">
              <template #default="{ row }">
                <el-tooltip content="查看告警详情" placement="top">
                  <el-button link type="primary" :icon="View" size="small" @click="openAlertDetail(row)" />
                </el-tooltip>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="alertPage.total > 0">
            <el-pagination v-model:current-page="alertPage.page" v-model:page-size="alertPage.size" :total="alertPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchAlerts" @current-change="fetchAlerts" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 进程信息 ═══════════ -->
        <el-tab-pane label="进程信息" name="processes">
          <div class="filter-bar">
            <el-input v-model="processFilters.search" placeholder="搜索进程名 / PID / 启动用户 / 服务器 / 虚拟机 / 负责人" clearable style="width:360px" @keyup.enter="searchProcesses" @clear="searchProcesses">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-input v-model="processFilters.start_user" placeholder="启动用户（精确）" clearable style="width:150px" @keyup.enter="searchProcesses" @clear="searchProcesses" />
            <el-tag v-if="processFilters.server_id" closable type="primary" effect="plain" @close="clearProcessServer">服务器：{{ processFilters.server_name }}</el-tag>
            <el-button type="primary" @click="searchProcesses">查询</el-button>
            <el-button @click="resetProcessFilters">重置</el-button>
            <span class="total-hint">共 {{ processPage.total }} 条</span>
          </div>
          <el-table :data="processPage.items" stripe v-loading="loadingProcesses" style="width:100%">
            <template #empty><el-empty description="暂无进程数据" :image-size="70" /></template>
            <el-table-column label="服务器 / 虚拟机" min-width="190" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.server_name || '-' }}</div>
                <div class="sub-line">{{ row.vm_name || '未匹配虚拟机' }} · {{ row.server_ip || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="负责人" width="120" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.owner_name">{{ row.owner_name }}<span v-if="row.owner_gh" class="sub-inline">({{ row.owner_gh }})</span></template>
                <span v-else class="text-muted">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="process_name" label="进程名" min-width="180" show-overflow-tooltip />
            <el-table-column prop="pid" label="PID" width="80" />
            <el-table-column label="启动用户" width="130" show-overflow-tooltip>
              <template #default="{ row }"><el-tag size="small" type="info" effect="plain">{{ row.start_user || '-' }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="cpu_percent" label="CPU%" width="80" align="center" />
            <el-table-column prop="mem_percent" label="内存%" width="80" align="center" />
          </el-table>
          <div class="pagination-wrap" v-if="processPage.total > 0">
            <el-pagination v-model:current-page="processPage.page" v-model:page-size="processPage.size" :total="processPage.total"
              :page-sizes="[20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchProcesses" @current-change="fetchProcesses" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 系统用户 ═══════════ -->
        <el-tab-pane label="系统用户" name="users">
          <div class="filter-bar">
            <el-input v-model="userFilters.search" placeholder="搜索系统用户 / 服务器 / 虚拟机 / 负责人" clearable style="width:320px" @keyup.enter="searchUsers" @clear="searchUsers">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-tag v-if="userFilters.server_id" closable type="primary" effect="plain" @close="clearUserServer">服务器：{{ userFilters.server_name }}</el-tag>
            <el-button type="primary" @click="searchUsers">查询</el-button>
            <el-button @click="resetUserFilters">重置</el-button>
            <span class="total-hint">共 {{ userPage.total }} 个系统用户</span>
          </div>
          <el-table :data="userPage.items" stripe v-loading="loadingUsers" style="width:100%">
            <template #empty><el-empty description="暂无系统用户数据" :image-size="70" /></template>
            <el-table-column label="服务器 / 虚拟机" min-width="190" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.server_name || '-' }}</div>
                <div class="sub-line">{{ row.vm_name || '未匹配虚拟机' }} · {{ row.server_ip || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="负责人" width="120" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.owner_name">{{ row.owner_name }}<span v-if="row.owner_gh" class="sub-inline">({{ row.owner_gh }})</span></template>
                <span v-else class="text-muted">-</span>
              </template>
            </el-table-column>
            <el-table-column label="系统用户" width="150">
              <template #default="{ row }">
                <el-tag :type="isPrivilegedUser(row.start_user) ? 'danger' : 'info'" size="small" :effect="isPrivilegedUser(row.start_user) ? 'dark' : 'plain'">{{ row.start_user }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="process_count" label="进程数" width="90" align="center" />
            <el-table-column prop="port_count" label="端口数" width="90" align="center" />
            <el-table-column prop="total_count" label="资产总数" width="90" align="center" />
            <el-table-column prop="department_name" label="所属部门" min-width="160" show-overflow-tooltip />
          </el-table>
          <div class="pagination-wrap" v-if="userPage.total > 0">
            <el-pagination v-model:current-page="userPage.page" v-model:page-size="userPage.size" :total="userPage.total"
              :page-sizes="[20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchUsers" @current-change="fetchUsers" />
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- ═══════════ 服务器安全详情抽屉 ═══════════ -->
    <el-drawer v-model="drawer.visible" :title="drawer.server ? `服务器安全详情 - ${drawer.server.machine_name}` : '服务器安全详情'" size="76%" destroy-on-close>
      <div v-loading="drawer.loading">
        <template v-if="drawer.server">
          <div class="drawer-actions">
            <el-button v-if="drawer.server.vm_name" type="primary" :icon="Monitor" @click="goVM(drawer.server)">查看虚拟机详情</el-button>
            <el-button v-if="drawer.server.device_id && authStore.can('qax','view')" :icon="Link" @click="router.push(`/qax/${drawer.server.device_id}`)">查看椒图设备</el-button>
            <el-button v-if="drawer.server.alert_total > 0" type="warning" plain :icon="Warning" @click="viewServerAlerts(drawer.server)">查看全部告警</el-button>
          </div>
          <el-descriptions :column="3" border size="small" class="detail-desc">
            <el-descriptions-item label="服务器名称">{{ drawer.server.machine_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="IPv4">{{ drawer.server.ipv4 || '-' }}</el-descriptions-item>
            <el-descriptions-item label="内网 IP">{{ drawer.server.intranet_ip || '-' }}</el-descriptions-item>
            <el-descriptions-item label="操作系统">{{ drawer.server.operation_system || '-' }}</el-descriptions-item>
            <el-descriptions-item label="内核版本">{{ drawer.server.kernel_version || '-' }}</el-descriptions-item>
            <el-descriptions-item label="CPU / 内存">{{ drawer.server.cpu || '-' }} / {{ drawer.server.memory || '-' }}</el-descriptions-item>
            <el-descriptions-item label="磁盘">{{ drawer.server.disk_size_str || '-' }}</el-descriptions-item>
            <el-descriptions-item label="分组">{{ drawer.server.machine_group || '-' }}</el-descriptions-item>
            <el-descriptions-item label="在线状态">
              <el-tag :type="drawer.server.online_status === 1 && drawer.server.run_status === 1 ? 'success' : 'danger'" size="small">
                {{ drawer.server.online_status === 1 && drawer.server.run_status === 1 ? '在线' : drawer.server.online_status === 1 ? 'Agent停' : '离线' }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="虚拟机">
              <el-link v-if="drawer.server.vm_name" type="primary" :underline="false" @click="goVM(drawer.server)">{{ drawer.server.vm_name }}</el-link>
              <span v-else>-</span>
            </el-descriptions-item>
            <el-descriptions-item label="负责人">
              {{ drawer.server.owner_name || drawer.server.system_owners || '-' }}
              <span v-if="drawer.server.owner_gh">({{ drawer.server.owner_gh }})</span>
              <span v-if="drawer.server.owner_phone"> {{ drawer.server.owner_phone }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="所属部门">{{ drawer.server.department_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="关联信息系统" :span="2">{{ drawer.server.system_names || '-' }}</el-descriptions-item>
            <el-descriptions-item label="系统管理员">{{ drawer.server.system_managers || '-' }}</el-descriptions-item>
            <el-descriptions-item label="安全问题" :span="3">
              <div class="issue-tags">
                <el-tag v-if="drawer.server.alert_critical_unhandled" type="danger" size="small" effect="dark">严重 {{ drawer.server.alert_critical_unhandled }}</el-tag>
                <el-tag v-if="drawer.server.alert_high_unhandled" type="danger" size="small">高危 {{ drawer.server.alert_high_unhandled }}</el-tag>
                <el-tag v-if="drawer.server.alert_middle_unhandled" type="warning" size="small">中危 {{ drawer.server.alert_middle_unhandled }}</el-tag>
                <el-tag v-if="drawer.server.alert_low_unhandled" type="info" size="small">低危 {{ drawer.server.alert_low_unhandled }}</el-tag>
                <el-tag type="success" size="small" effect="plain">未处置 {{ drawer.server.alert_unhandled }} / 总计 {{ drawer.server.alert_total }}</el-tag>
              </div>
            </el-descriptions-item>
            <el-descriptions-item label="主机资产" :span="3">
              进程 {{ drawer.server.process_count }} / 系统用户 {{ drawer.server.system_user_count }} / 端口 {{ drawer.server.port_count }} / 软件 {{ drawer.server.software_count }}
            </el-descriptions-item>
          </el-descriptions>

          <el-tabs v-model="drawer.activeTab" style="margin-top:14px" @tab-change="loadDrawerTab">
            <el-tab-pane :label="`告警 (${drawer.alerts.total})`" name="alerts">
              <el-table :data="drawer.alerts.items" stripe size="small" v-loading="drawer.alerts.loading" max-height="360">
                <el-table-column label="时间" width="145"><template #default="{row}">{{ formatTs(row.standard_timestamp) }}</template></el-table-column>
                <el-table-column label="等级" width="74"><template #default="{row}"><el-tag :type="levelTag(row.level_desc)" size="small" effect="dark">{{ row.level_label || levelLabel(row.level_desc) }}</el-tag></template></el-table-column>
                <el-table-column prop="type_name" label="告警类型" width="130" show-overflow-tooltip />
                <el-table-column prop="text" label="告警描述" min-width="240" show-overflow-tooltip />
                <el-table-column label="状态" width="74"><template #default="{row}"><el-tag :type="row.deal_status === 1 ? 'success' : 'danger'" size="small">{{ row.deal_status === 1 ? '已处置' : '未处置' }}</el-tag></template></el-table-column>
                <el-table-column label="操作" width="58" align="center"><template #default="{row}"><el-button link type="primary" :icon="View" size="small" @click="openAlertDetail(row)" /></template></el-table-column>
              </el-table>
              <div class="drawer-pagination" v-if="drawer.alerts.total > drawer.alerts.size">
                <el-pagination small background layout="total, prev, pager, next" :total="drawer.alerts.total" :page-size="drawer.alerts.size" v-model:current-page="drawer.alerts.page" @current-change="fetchDrawerAlerts" />
              </div>
            </el-tab-pane>
            <el-tab-pane :label="`进程 (${drawer.processes.total})`" name="processes">
              <el-table :data="drawer.processes.items" stripe size="small" v-loading="drawer.processes.loading" max-height="360">
                <el-table-column prop="process_name" label="进程名" min-width="180" show-overflow-tooltip />
                <el-table-column prop="pid" label="PID" width="75" />
                <el-table-column label="启动用户" width="120"><template #default="{row}"><el-tag :type="isPrivilegedUser(row.start_user) ? 'danger' : 'info'" size="small" effect="plain">{{ row.start_user || '-' }}</el-tag></template></el-table-column>
                <el-table-column prop="cpu_percent" label="CPU%" width="75" align="center" />
                <el-table-column prop="mem_percent" label="内存%" width="75" align="center" />
              </el-table>
              <div class="drawer-pagination" v-if="drawer.processes.total > drawer.processes.size">
                <el-pagination small background layout="total, prev, pager, next" :total="drawer.processes.total" :page-size="drawer.processes.size" v-model:current-page="drawer.processes.page" @current-change="fetchDrawerProcesses" />
              </div>
            </el-tab-pane>
            <el-tab-pane :label="`系统用户 (${drawer.users.total})`" name="users">
              <el-table :data="drawer.users.items" stripe size="small" v-loading="drawer.users.loading" max-height="360">
                <el-table-column label="系统用户" width="140"><template #default="{row}"><el-tag :type="isPrivilegedUser(row.start_user) ? 'danger' : 'info'" size="small" effect="plain">{{ row.start_user }}</el-tag></template></el-table-column>
                <el-table-column prop="process_count" label="进程数" width="80" align="center" />
                <el-table-column prop="port_count" label="端口数" width="80" align="center" />
                <el-table-column prop="total_count" label="资产总数" width="90" align="center" />
              </el-table>
              <div class="drawer-pagination" v-if="drawer.users.total > drawer.users.size">
                <el-pagination small background layout="total, prev, pager, next" :total="drawer.users.total" :page-size="drawer.users.size" v-model:current-page="drawer.users.page" @current-change="fetchDrawerUsers" />
              </div>
            </el-tab-pane>
            <el-tab-pane :label="`端口 (${drawer.ports.total})`" name="ports">
              <el-table :data="drawer.ports.items" stripe size="small" v-loading="drawer.ports.loading" max-height="360">
                <el-table-column prop="port" label="端口" width="80" />
                <el-table-column prop="protocol" label="协议" width="70" />
                <el-table-column prop="process_name" label="进程名" min-width="180" show-overflow-tooltip />
                <el-table-column prop="start_user" label="启动用户" width="120" show-overflow-tooltip />
                <el-table-column prop="process_version" label="进程版本" width="130" show-overflow-tooltip />
              </el-table>
              <div class="drawer-pagination" v-if="drawer.ports.total > drawer.ports.size">
                <el-pagination small background layout="total, prev, pager, next" :total="drawer.ports.total" :page-size="drawer.ports.size" v-model:current-page="drawer.ports.page" @current-change="fetchDrawerPorts" />
              </div>
            </el-tab-pane>
            <el-tab-pane :label="`软件 (${drawer.software.total})`" name="software">
              <el-table :data="drawer.software.items" stripe size="small" v-loading="drawer.software.loading" max-height="360">
                <el-table-column prop="software_name" label="软件名" min-width="180" show-overflow-tooltip />
                <el-table-column prop="version" label="版本" width="130" show-overflow-tooltip />
                <el-table-column prop="install_path" label="安装路径" min-width="260" show-overflow-tooltip />
              </el-table>
              <div class="drawer-pagination" v-if="drawer.software.total > drawer.software.size">
                <el-pagination small background layout="total, prev, pager, next" :total="drawer.software.total" :page-size="drawer.software.size" v-model:current-page="drawer.software.page" @current-change="fetchDrawerSoftware" />
              </div>
            </el-tab-pane>
          </el-tabs>
        </template>
      </div>
    </el-drawer>

    <!-- 告警详情 -->
    <el-dialog v-model="alertDetail.visible" title="安全告警详情" width="780px" destroy-on-close>
      <template v-if="alertDetail.row">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="时间">{{ formatTs(alertDetail.row.standard_timestamp) }}</el-descriptions-item>
          <el-descriptions-item label="风险等级"><el-tag :type="levelTag(alertDetail.row.level_desc)" size="small" effect="dark">{{ alertDetail.row.level_label || levelLabel(alertDetail.row.level_desc) }}</el-tag></el-descriptions-item>
          <el-descriptions-item label="服务器">{{ alertDetail.row.machine_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="虚拟机">{{ alertDetail.row.vm_name || '未匹配虚拟机' }}</el-descriptions-item>
          <el-descriptions-item label="负责人">{{ alertDetail.row.owner_name ? `${alertDetail.row.owner_name}${alertDetail.row.owner_gh ? '(' + alertDetail.row.owner_gh + ')' : ''}` : '-' }}</el-descriptions-item>
          <el-descriptions-item label="所属部门">{{ alertDetail.row.department_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="内网 IP">{{ alertDetail.row.inner_ip || '-' }}</el-descriptions-item>
          <el-descriptions-item label="攻击 IP">{{ alertDetail.row.attack_ip || '-' }}</el-descriptions-item>
          <el-descriptions-item label="告警类型">{{ alertDetail.row.type_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="威胁类型">{{ alertDetail.row.threat_type || '-' }}</el-descriptions-item>
          <el-descriptions-item label="威胁来源">{{ alertDetail.row.threat_source || '-' }}</el-descriptions-item>
          <el-descriptions-item label="处置状态">{{ alertDetail.row.deal_status === 1 ? '已处置' : '未处置' }}</el-descriptions-item>
          <el-descriptions-item label="事件编号">{{ alertDetail.row.event_uuid || '-' }}</el-descriptions-item>
          <el-descriptions-item label="告警 UUID">{{ alertDetail.row.alert_uuid || '-' }}</el-descriptions-item>
          <el-descriptions-item label="首次 / 最近发生" :span="2">{{ formatTs(alertDetail.row.first_happen_time) }} / {{ formatTs(alertDetail.row.last_happen_time) }}</el-descriptions-item>
          <el-descriptions-item label="告警描述" :span="2">{{ alertDetail.row.text || '-' }}</el-descriptions-item>
          <el-descriptions-item label="告警说明" :span="2">{{ alertDetail.row.description || '-' }}</el-descriptions-item>
        </el-descriptions>
        <div style="margin-top:12px;display:flex;gap:8px" v-if="alertDetail.row.vm_name">
          <el-button type="primary" size="small" :icon="Monitor" @click="goVM(alertDetail.row)">查看虚拟机</el-button>
          <el-button v-if="alertDetail.row.server_id" size="small" :icon="View" @click="openAlertServer(alertDetail.row)">查看服务器安全详情</el-button>
        </div>
        <pre v-if="alertDetail.row.raw_json" class="raw-json">{{ prettyRaw(alertDetail.row.raw_json) }}</pre>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Search, Warning, View, Monitor, Link } from '@element-plus/icons-vue'
import api from '@/api'
import { useAuthStore } from '@/store/auth'

const router = useRouter()
const authStore = useAuthStore()
const activeTab = ref('servers')

const summary = ref({})
const loadingServers = ref(false)
const serverFilters = reactive({ search: '', risk: '' })
const serverPage = reactive({ items: [], total: 0, page: 1, size: 20 })

const loadingAlerts = ref(false)
const alertFilters = reactive({ search: '', level: '', deal_status: null, server_id: null, server_name: '' })
const alertPage = reactive({ items: [], total: 0, page: 1, size: 20 })

const loadingProcesses = ref(false)
const processFilters = reactive({ search: '', start_user: '', server_id: null, server_name: '' })
const processPage = reactive({ items: [], total: 0, page: 1, size: 20 })

const loadingUsers = ref(false)
const userFilters = reactive({ search: '', server_id: null, server_name: '' })
const userPage = reactive({ items: [], total: 0, page: 1, size: 20 })

const drawer = reactive({
  visible: false, loading: false, server: null, activeTab: 'alerts',
  alerts: { items: [], total: 0, page: 1, size: 20, loading: false },
  processes: { items: [], total: 0, page: 1, size: 20, loading: false },
  users: { items: [], total: 0, page: 1, size: 20, loading: false },
  ports: { items: [], total: 0, page: 1, size: 20, loading: false },
  software: { items: [], total: 0, page: 1, size: 20, loading: false },
})

const alertDetail = reactive({ visible: false, row: null })

const LEVEL_LABELS = { CRITICAL_RISK: '严重', HIGH_RISK: '高危', MIDDLE_RISK: '中危', LOW_RISK: '低危', INFO: '提示' }
const RISK_LABELS = { critical: '严重', high: '高危', medium: '中危', low: '低危', normal: '正常' }
function levelLabel(l) { return LEVEL_LABELS[l] || l || '-' }
function levelTag(l) {
  if (l === 'CRITICAL_RISK') return 'danger'
  if (l === 'HIGH_RISK') return 'danger'
  if (l === 'MIDDLE_RISK') return 'warning'
  if (l === 'LOW_RISK') return 'info'
  return 'info'
}
function riskLabel(r) { return RISK_LABELS[r] || '正常' }
function riskTag(r) {
  if (r === 'critical') return 'danger'
  if (r === 'high') return 'danger'
  if (r === 'medium') return 'warning'
  if (r === 'low') return 'info'
  return 'success'
}
function isPrivilegedUser(u) {
  return ['root', 'admin', 'administrator', 'system'].includes(String(u || '').trim().toLowerCase())
}
function formatTs(val) {
  if (!val) return '-'
  let n = Number(val)
  if (!Number.isFinite(n)) return String(val)
  const d = new Date(n > 1e12 ? n : n * 1000)
  if (Number.isNaN(d.getTime())) return '-'
  const pad = (x) => String(x).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
function prettyRaw(raw) {
  if (!raw) return ''
  try { return JSON.stringify(JSON.parse(raw), null, 2) } catch { return raw }
}
function goVM(row) {
  if (!row?.vm_name) return
  if (authStore.can('task_overview', 'view')) router.push({ path: '/task-overview/vm', query: { name: row.vm_name } })
  else if (authStore.can('assets', 'view')) router.push({ path: '/sys/assets', query: { search: row.vm_name } })
  else ElMessage.info('当前角色无虚拟机查看权限')
}

// ── 服务器列表 ──
async function fetchServers() {
  loadingServers.value = true
  try {
    const { data } = await api.get('/ops/security/servers', {
      params: { page: serverPage.page, size: serverPage.size, search: serverFilters.search, risk: serverFilters.risk },
    })
    serverPage.items = data.items || []
    serverPage.total = data.total || 0
    if (data.summary) summary.value = data.summary
  } catch { /* handled */ }
  finally { loadingServers.value = false }
}
function searchServers() { serverPage.page = 1; fetchServers() }
function resetServerFilters() { serverFilters.search = ''; serverFilters.risk = ''; searchServers() }
function switchToServers(risk) {
  activeTab.value = 'servers'
  serverFilters.risk = risk || ''
  searchServers()
}

// ── 告警列表 ──
async function fetchAlerts() {
  loadingAlerts.value = true
  try {
    const params = {
      page: alertPage.page, size: alertPage.size, search: alertFilters.search,
      level: alertFilters.level,
    }
    if (alertFilters.deal_status !== null && alertFilters.deal_status !== '') params.deal_status = alertFilters.deal_status
    if (alertFilters.server_id) params.server_id = alertFilters.server_id
    const { data } = await api.get('/ops/security/alerts', { params })
    alertPage.items = data.items || []
    alertPage.total = data.total || 0
  } catch { /* handled */ }
  finally { loadingAlerts.value = false }
}
function searchAlerts() { alertPage.page = 1; fetchAlerts() }
function resetAlertFilters() {
  alertFilters.search = ''; alertFilters.level = ''; alertFilters.deal_status = null
  alertFilters.server_id = null; alertFilters.server_name = ''
  searchAlerts()
}
function clearAlertServer() { alertFilters.server_id = null; alertFilters.server_name = ''; searchAlerts() }
function switchToAlerts(dealStatus, level = '') {
  activeTab.value = 'alerts'
  alertFilters.search = ''
  alertFilters.level = level || ''
  alertFilters.deal_status = dealStatus
  alertFilters.server_id = null; alertFilters.server_name = ''
  searchAlerts()
}
function viewServerAlerts(row) {
  activeTab.value = 'alerts'
  alertFilters.search = ''
  alertFilters.level = ''
  alertFilters.deal_status = 0
  alertFilters.server_id = row.id
  alertFilters.server_name = row.machine_name || row.ipv4 || String(row.id)
  searchAlerts()
}

// ── 进程列表 ──
async function fetchProcesses() {
  loadingProcesses.value = true
  try {
    const params = { page: processPage.page, size: processPage.size, search: processFilters.search }
    if (processFilters.start_user) params.start_user = processFilters.start_user
    if (processFilters.server_id) params.server_id = processFilters.server_id
    const { data } = await api.get('/ops/security/processes', { params })
    processPage.items = data.items || []
    processPage.total = data.total || 0
  } catch { /* handled */ }
  finally { loadingProcesses.value = false }
}
function searchProcesses() { processPage.page = 1; fetchProcesses() }
function resetProcessFilters() {
  processFilters.search = ''; processFilters.start_user = ''
  processFilters.server_id = null; processFilters.server_name = ''
  searchProcesses()
}
function clearProcessServer() { processFilters.server_id = null; processFilters.server_name = ''; searchProcesses() }

// ── 系统用户 ──
async function fetchUsers() {
  loadingUsers.value = true
  try {
    const params = { page: userPage.page, size: userPage.size, search: userFilters.search }
    if (userFilters.server_id) params.server_id = userFilters.server_id
    const { data } = await api.get('/ops/security/system-users', { params })
    userPage.items = data.items || []
    userPage.total = data.total || 0
  } catch { /* handled */ }
  finally { loadingUsers.value = false }
}
function searchUsers() { userPage.page = 1; fetchUsers() }
function resetUserFilters() {
  userFilters.search = ''; userFilters.server_id = null; userFilters.server_name = ''
  searchUsers()
}
function clearUserServer() { userFilters.server_id = null; userFilters.server_name = ''; searchUsers() }

// ── 服务器详情抽屉 ──
async function openServerDetail(row) {
  drawer.visible = true
  drawer.loading = true
  drawer.server = null
  drawer.activeTab = 'alerts'
  for (const k of ['alerts', 'processes', 'users', 'ports', 'software']) {
    drawer[k].items = []; drawer[k].total = 0; drawer[k].page = 1
  }
  try {
    const { data } = await api.get(`/ops/security/servers/${row.id}`)
    drawer.server = data.server || row
  } catch { drawer.server = row }
  finally { drawer.loading = false }
  await loadDrawerTab()
}
function loadDrawerTab() {
  const sid = drawer.server?.id
  if (!sid) return
  if (drawer.activeTab === 'alerts') fetchDrawerAlerts()
  else if (drawer.activeTab === 'processes') fetchDrawerProcesses()
  else if (drawer.activeTab === 'users') fetchDrawerUsers()
  else if (drawer.activeTab === 'ports') fetchDrawerPorts()
  else if (drawer.activeTab === 'software') fetchDrawerSoftware()
}
async function loadDrawerList(kind, path, extra = {}) {
  const st = drawer[kind]
  st.loading = true
  try {
    const { data } = await api.get(path, { params: { page: st.page, size: st.size, server_id: drawer.server.id, ...extra } })
    st.items = data.items || []
    st.total = data.total || 0
  } catch { st.items = []; st.total = 0 }
  finally { st.loading = false }
}
function fetchDrawerAlerts() { return loadDrawerList('alerts', '/ops/security/alerts') }
function fetchDrawerProcesses() { return loadDrawerList('processes', '/ops/security/processes') }
function fetchDrawerUsers() { return loadDrawerList('users', '/ops/security/system-users') }
function fetchDrawerPorts() { return loadDrawerList('ports', '/ops/security/ports') }
function fetchDrawerSoftware() { return loadDrawerList('software', '/ops/security/software') }

async function openAlertDetail(row) {
  alertDetail.row = row
  alertDetail.visible = true
  if (!row?.id) return
  try {
    const { data } = await api.get(`/ops/security/alerts/${row.id}`)
    alertDetail.row = data
  } catch { /* 保留列表数据 */ }
}
function openAlertServer(row) {
  alertDetail.visible = false
  if (!row.server_id) return
  openServerDetail({ id: row.server_id, machine_name: row.machine_name })
}

async function refreshAll() {
  await fetchServers()
  if (activeTab.value === 'alerts') await fetchAlerts()
  else if (activeTab.value === 'processes') await fetchProcesses()
  else if (activeTab.value === 'users') await fetchUsers()
}

watch(activeTab, (tab) => {
  if (tab === 'alerts' && alertPage.items.length === 0) fetchAlerts()
  else if (tab === 'processes' && processPage.items.length === 0) fetchProcesses()
  else if (tab === 'users' && userPage.items.length === 0) fetchUsers()
})

onMounted(fetchServers)
</script>

<style scoped>
.security-ops-page { max-width: 1520px; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; }
.page-header h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.header-actions { display: flex; gap: 10px; align-items: center; }

.summary-row { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
.summary-card {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer;
  background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px;
  transition: all .2s; min-width: 0;
}
.summary-card:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(15, 23, 42, .06); border-color: var(--color-primary); }
.summary-card.danger { border-color: rgba(239, 68, 68, .2); }
.summary-card.warning { border-color: rgba(245, 158, 11, .25); }
.summary-icon { width: 32px; height: 32px; border-radius: 9px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.summary-icon.all { background: rgba(99, 102, 241, .12); color: #6366f1; }
.summary-icon.danger { background: rgba(239, 68, 68, .12); color: #ef4444; }
.summary-icon.warning { background: rgba(245, 158, 11, .14); color: #d97706; }
.summary-icon.primary { background: rgba(15, 118, 110, .12); color: #0f766e; }
.summary-info { min-width: 0; }
.summary-value { font-size: 20px; font-weight: 800; line-height: 1.15; color: var(--color-text); }
.summary-label { font-size: 11px; color: var(--color-text-secondary); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px; padding: 10px 14px 14px; }
.ops-tabs :deep(.el-tabs__header) { margin-bottom: 12px; }
.filter-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.total-hint { margin-left: auto; font-size: 13px; color: var(--color-text-muted); white-space: nowrap; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }

.strong-name { font-weight: 600; color: var(--color-text); }
.sub-line { font-size: 11px; color: #909399; margin-top: 2px; line-height: 1.4; word-break: break-all; }
.sub-inline { font-size: 11px; color: #909399; margin-left: 3px; }
.text-muted { color: var(--color-text-muted); font-size: 12px; }
.issue-tags { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.asset-counts { display: flex; flex-wrap: wrap; gap: 6px 10px; font-size: 12px; color: var(--color-text-secondary); }
.asset-counts b { color: var(--color-text); }
.action-icons { display: inline-flex; align-items: center; gap: 4px; }
.action-icons .el-button { margin-left: 0; }

.drawer-actions { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
.detail-desc { margin-bottom: 6px; }
.drawer-pagination { display: flex; justify-content: center; margin-top: 10px; }
.raw-json { margin-top: 12px; background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; font-size: 12px; max-height: 240px; overflow: auto; }

@media (max-width: 1200px) {
  .summary-row { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 700px) {
  .summary-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .page-header { flex-direction: column; }
  .filter-bar :deep(.el-input), .filter-bar :deep(.el-select) { width: 100% !important; }
  .total-hint { margin-left: 0; width: 100%; }
}
</style>
