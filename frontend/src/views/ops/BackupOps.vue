<template>
  <div class="backup-ops-page">
    <div class="page-header">
      <div>
        <h2>备份运维</h2>
        <p class="page-desc">鼎甲备份信息 · 全部备份版本 · 未备份 / 超时 / 失败监测 · 备份规则与容量统计</p>
      </div>
      <div class="header-actions">
        <el-button v-if="authStore.can('dingjia', 'view')" :icon="FolderOpened" @click="$router.push('/dingjia')">鼎甲管理</el-button>
        <el-button :icon="Refresh" :loading="loadingOverview" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <!-- 概览卡片 -->
    <div class="summary-row">
      <div class="summary-card request" @click="switchRequests">
        <div class="summary-icon request"><el-icon :size="18"><Tickets /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.backup_requested_total || 0 }}</div>
          <div class="summary-label">用户备份申请 · 优先处理</div>
        </div>
      </div>
      <div class="summary-card exemption" @click="switchExemptions">
        <div class="summary-icon exemption"><el-icon :size="18"><CircleCheck /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.backup_exemption_pending_total || 0 }}</div>
          <div class="summary-label">无需备份申请 · 待处理 {{ summary.backup_exemption_processed_total || 0 }} 已处理</div>
        </div>
      </div>
      <div class="summary-card primary" @click="switchVms('required')">
        <div class="summary-icon primary"><el-icon :size="18"><Monitor /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.required_vm_total || 0 }}</div>
          <div class="summary-label">应备份虚拟机 · 资产 {{ summary.asset_vm_total || 0 }} · 无需 {{ summary.not_required_vm_total || 0 }}</div>
        </div>
      </div>
      <div class="summary-card" @click="activeTab = 'records'">
        <div class="summary-icon all"><el-icon :size="18"><FolderOpened /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.backup_vm_total || 0 }}</div>
          <div class="summary-label">备份虚拟机 · 匹配资产 {{ summary.backup_matched_vm_total || 0 }} · 版本 {{ summary.backup_versions_total || 0 }}</div>
        </div>
      </div>
      <div class="summary-card success" @click="switchVms('normal')">
        <div class="summary-icon success"><el-icon :size="18"><CircleCheck /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.normal_vm_total || 0 }}</div>
          <div class="summary-label">正常备份 · {{ summary.overdue_days || 7 }} 天内成功</div>
        </div>
      </div>
      <div class="summary-card danger" @click="switchVms('no_backup')">
        <div class="summary-icon danger"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.no_backup_total || 0 }}</div>
          <div class="summary-label">未备份虚拟机</div>
        </div>
      </div>
      <div class="summary-card warning" @click="switchVms('overdue')">
        <div class="summary-icon warning"><el-icon :size="18"><Clock /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.overdue_total || 0 }}</div>
          <div class="summary-label">备份超时 · 超过 {{ summary.overdue_days || 7 }} 天</div>
        </div>
      </div>
      <div class="summary-card danger" @click="switchVms('failed')">
        <div class="summary-icon danger"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.failed_total || 0 }}</div>
          <div class="summary-label">备份失败</div>
        </div>
      </div>
      <div class="summary-card capacity" @click="activeTab = 'versions'">
        <div class="summary-icon all"><el-icon :size="18"><Coin /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ formatGb(summary.backup_total_gb) }}</div>
          <div class="summary-label">备份总容量 · 全部版本累计 {{ formatGb(summary.backup_versions_size_gb) }}</div>
        </div>
      </div>
    </div>

    <div class="table-card">
      <el-tabs v-model="activeTab" class="ops-tabs">
        <!-- ═══════════ 备份申请（用户发起，优先展示） ═══════════ -->
        <el-tab-pane label="备份申请" name="requests">
          <div class="filter-bar">
            <el-input v-model="requestFilters.search" placeholder="搜索虚拟机 / IP / 申请人 / 系统 / 负责人 / 部门" clearable style="width: 340px" @keyup.enter="searchRequests" @clear="searchRequests">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-button type="primary" @click="searchRequests">查询</el-button>
            <el-button @click="resetRequestFilters">重置</el-button>
            <span class="request-tip">以下为「我的虚拟机」页面中用户提交的备份申请，按申请时间倒序优先展示</span>
            <span class="total-hint">共 {{ requestPage.total }} 条用户备份申请</span>
          </div>
          <el-table :data="requestPage.items" stripe v-loading="loadingRequests" style="width: 100%" row-key="vm_id">
            <template #empty><el-empty description="暂无用户备份申请" :image-size="70" /></template>
            <el-table-column label="申请信息" width="165">
              <template #default="{ row }">
                <div class="strong-name">{{ row.backup_requested_by_name || '-' }}</div>
                <div class="sub-line">{{ formatTs(row.backup_requested_at) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="申请备份虚拟机" min-width="210" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.vm_name }}</div>
                <div class="sub-line">{{ row.ip_address || '-' }} · {{ row.os_name || '-' }}</div>
                <div class="sub-line">
                  <el-tag size="small" :type="row.power_state === 'poweredOn' ? 'success' : 'info'" effect="plain">{{ powerLabel(row.power_state) }}</el-tag>
                  <span class="sub-inline">{{ row.vm_folder || '-' }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="所属部门" min-width="145" show-overflow-tooltip>
              <template #default="{ row }">{{ row.department_name || '-' }}</template>
            </el-table-column>
            <el-table-column label="关联信息系统" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">{{ row.system_names || '-' }}</template>
            </el-table-column>
            <el-table-column label="管理员" width="120" show-overflow-tooltip>
              <template #default="{ row }">{{ row.system_managers || '-' }}</template>
            </el-table-column>
            <el-table-column label="负责人" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.owner_name || row.system_owners || '-' }}<span v-if="row.owner_gh && row.owner_name" class="sub-inline">({{ row.owner_gh }})</span></div>
                <div v-if="row.system_owners && row.system_owners !== row.owner_name" class="sub-line">系统负责人: {{ row.system_owners }}</div>
              </template>
            </el-table-column>
            <el-table-column label="当前备份状态" min-width="190" show-overflow-tooltip>
              <template #default="{ row }">
                <el-tag :type="statusTag(row.backup_status)" size="small">{{ row.status_label }}</el-tag>
                <div v-if="row.status_reason" class="sub-line">{{ row.status_reason }}</div>
                <div v-if="row.has_backup" class="sub-line">最近备份：{{ formatTs(row.last_completed_time || row.last_run_time) }} · {{ row.backup_versions }} 个版本</div>
                <div v-else class="sub-line">暂无备份记录</div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="110" fixed="right" align="center">
              <template #default="{ row }">
                <div class="action-icons">
                  <el-tooltip content="查看备份详情" placement="top">
                    <el-button link type="primary" :icon="View" size="small" @click="openVmDetail(row)" />
                  </el-tooltip>
                  <el-tooltip v-if="canGoVm(row)" content="查看虚拟机详情" placement="top">
                    <el-button link type="success" :icon="Monitor" size="small" @click="goVm(row)" />
                  </el-tooltip>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="requestPage.total > 0">
            <el-pagination v-model:current-page="requestPage.page" v-model:page-size="requestPage.size" :total="requestPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchRequests" @current-change="fetchRequests" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 无需备份（用户对已备份虚拟机标记，备份管理员撤销备份） ═══════════ -->
        <el-tab-pane label="无需备份" name="exemptions">
          <div class="filter-bar">
            <el-input v-model="exemptionFilters.search" placeholder="搜索虚拟机 / IP / 标记人 / 部门 / 负责人" clearable style="width: 340px" @keyup.enter="searchExemptions" @clear="searchExemptions">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select v-model="exemptionFilters.status" placeholder="处理状态" clearable style="width: 140px" @change="searchExemptions">
              <el-option label="全部状态" value="" />
              <el-option label="待处理" value="pending" />
              <el-option label="已撤销备份" value="processed" />
            </el-select>
            <el-button type="primary" @click="searchExemptions">查询</el-button>
            <el-button @click="resetExemptionFilters">重置</el-button>
            <span class="total-hint">共 {{ exemptionPage.total }} 条无需备份记录</span>
          </div>
          <el-table :data="exemptionPage.items" stripe v-loading="loadingExemptions" style="width: 100%" row-key="exemption_id">
            <template #empty><el-empty description="暂无用户标记的无需备份虚拟机" :image-size="70" /></template>
            <el-table-column label="标记信息" width="155">
              <template #default="{ row }">
                <div class="strong-name">{{ row.marked_by_name || '-' }}</div>
                <div class="sub-line">{{ formatTs(row.marked_at) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="虚拟机" min-width="205" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.vm_name }}</div>
                <div class="sub-line">{{ row.ip_address || '-' }} · {{ row.os_name || '-' }}</div>
                <div class="sub-line">
                  <el-tag size="small" :type="row.power_state === 'poweredOn' ? 'success' : 'info'" effect="plain">{{ powerLabel(row.power_state) }}</el-tag>
                  <span class="sub-inline">{{ row.vm_folder || '-' }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="所属部门 / 负责人" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.department_name || '-' }}</div>
                <div class="sub-line">{{ row.owner_name || '-' }}<span v-if="row.owner_gh">({{ row.owner_gh }})</span></div>
              </template>
            </el-table-column>
            <el-table-column label="关联系统 / 管理员" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.system_names || '-' }}</div>
                <div class="sub-line">{{ row.system_managers || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="备份情况" min-width="170">
              <template #default="{ row }">
                <template v-if="row.has_backup">
                  <div>{{ formatTs(row.last_completed_time || row.last_run_time) }}</div>
                  <div class="sub-line">{{ row.backup_versions }} 个版本 · {{ formatGb(row.vm_size_gb) }} · {{ row.backup_type_label }}</div>
                </template>
                <span v-else class="text-muted">无备份记录</span>
              </template>
            </el-table-column>
            <el-table-column label="处理状态" width="180">
              <template #default="{ row }">
                <el-tag :type="row.exemption_status === 'pending' ? 'warning' : 'info'" size="small">{{ row.exemption_status_label }}</el-tag>
                <template v-if="row.exemption_status === 'processed'">
                  <div class="sub-line">{{ row.processed_by_name || '-' }} · {{ formatTs(row.processed_at) }}</div>
                </template>
                <div v-if="row.exemption_remark" class="sub-line ellipsis" :title="row.exemption_remark">{{ row.exemption_remark }}</div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="170" fixed="right" align="center">
              <template #default="{ row }">
                <el-button v-if="row.vm_id" link type="primary" size="small" :icon="View" @click="openVmDetail(row)">详情</el-button>
                <el-button v-if="row.exemption_status === 'pending'" link type="danger" size="small" :icon="Warning" :loading="exemptionSendingId === row.exemption_id" @click="processExemption(row)">撤销备份</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="exemptionPage.total > 0">
            <el-pagination v-model:current-page="exemptionPage.page" v-model:page-size="exemptionPage.size" :total="exemptionPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchExemptions" @current-change="fetchExemptions" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 虚拟机备份状态 ═══════════ -->
        <el-tab-pane label="虚拟机备份状态" name="vms">
          <div class="filter-bar">
            <el-input v-model="vmFilters.search" placeholder="搜索虚拟机 / IP / 系统 / 管理员 / 负责人 / 部门" clearable style="width: 340px" @keyup.enter="searchVms" @clear="searchVms">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select v-model="vmFilters.status" placeholder="备份状态" clearable style="width: 140px" @change="searchVms">
              <el-option label="全部状态" value="" />
              <el-option label="已申请备份" value="backup_requested" />
              <el-option label="已标记无需备份" value="backup_exempted" />
              <el-option label="无需备份" value="no_need" />
              <el-option label="存在问题" value="issue" />
              <el-option label="应备份" value="required" />
              <el-option label="正常" value="normal" />
              <el-option label="未备份" value="no_backup" />
              <el-option label="备份超时" value="overdue" />
              <el-option label="备份失败" value="failed" />
              <el-option label="无需备份" value="not_required" />
            </el-select>
            <el-select v-model="vmFilters.power_state" placeholder="电源状态" clearable style="width: 120px" @change="searchVms">
              <el-option label="开机" value="poweredOn" />
              <el-option label="关机" value="poweredOff" />
            </el-select>
            <el-button type="primary" @click="searchVms">查询</el-button>
            <el-button @click="resetVmFilters">重置</el-button>
            <span class="total-hint">共 {{ vmPage.total }} 台</span>
          </div>
          <el-table :data="vmPage.items" stripe v-loading="loadingVms" style="width: 100%" row-key="vm_id">
            <template #empty><el-empty description="暂无虚拟机数据" :image-size="70" /></template>
            <el-table-column label="状态" width="142">
              <template #default="{ row }">
                <el-tag :type="statusTag(row.backup_status)" size="small" :effect="row.backup_status === 'normal' ? 'dark' : 'plain'">{{ row.status_label }}</el-tag>
                <div v-if="row.backup_requested" class="request-line">
                  <el-tag type="warning" size="small" effect="dark">已申请备份</el-tag>
                  <span class="sub-inline">{{ row.backup_requested_by_name || '' }}</span>
                </div>
                <div v-if="row.backup_exemption_pending" class="request-line">
                  <el-tag type="warning" size="small">已标记无需备份</el-tag>
                  <span class="sub-inline">{{ row.backup_exemption_marked_by_name || '' }}</span>
                </div>
                <div v-else-if="row.backup_exemption_processed" class="request-line">
                  <el-tag type="info" size="small" effect="dark">无需备份（已撤销备份）</el-tag>
                </div>
                <div v-if="row.status_reason" class="sub-line ellipsis" :title="row.status_reason">{{ row.status_reason }}</div>
              </template>
            </el-table-column>
            <el-table-column label="虚拟机" min-width="210" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.vm_name }}</div>
                <div class="sub-line">
                  {{ row.ip_address || '-' }} · {{ row.os_name || '-' }}
                  <span v-if="row.os_source === 'qax'" class="qax-mark">椒图</span>
                </div>
                <div class="sub-line">
                  <el-tag size="small" :type="row.power_state === 'poweredOn' ? 'success' : 'info'" effect="plain">{{ powerLabel(row.power_state) }}</el-tag>
                  <span class="sub-inline">{{ row.vm_folder || row.cluster || '-' }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="所属部门" min-width="145" show-overflow-tooltip>
              <template #default="{ row }">{{ row.department_name || '-' }}</template>
            </el-table-column>
            <el-table-column label="关联信息系统" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">{{ row.system_names || '-' }}</template>
            </el-table-column>
            <el-table-column label="管理员" width="120" show-overflow-tooltip>
              <template #default="{ row }">{{ row.system_managers || '-' }}</template>
            </el-table-column>
            <el-table-column label="负责人" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.owner_name || row.system_owners || '-' }}<span v-if="row.owner_gh && row.owner_name" class="sub-inline">({{ row.owner_gh }})</span></div>
                <div v-if="row.system_owners && row.system_owners !== row.owner_name" class="sub-line">系统负责人: {{ row.system_owners }}</div>
              </template>
            </el-table-column>
            <el-table-column label="最近备份" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <template v-if="row.has_backup">
                  <div>{{ formatTs(row.last_completed_time || row.last_run_time) }}</div>
                  <div class="sub-line">{{ row.backup_versions }} 个版本 · {{ formatGb(row.vm_size_gb) }}<span v-if="row.days_since_last_backup != null"> · {{ row.days_since_last_backup }} 天前</span></div>
                </template>
                <span v-else class="text-muted">无备份记录</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="110" fixed="right" align="center">
              <template #default="{ row }">
                <div class="action-icons">
                  <el-tooltip content="查看备份详情" placement="top">
                    <el-button link type="primary" :icon="View" size="small" @click="openVmDetail(row)" />
                  </el-tooltip>
                  <el-tooltip v-if="canGoVm(row)" content="查看虚拟机详情" placement="top">
                    <el-button link type="success" :icon="Monitor" size="small" @click="goVm(row)" />
                  </el-tooltip>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="vmPage.total > 0">
            <el-pagination v-model:current-page="vmPage.page" v-model:page-size="vmPage.size" :total="vmPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchVms" @current-change="fetchVms" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 全部备份记录 ═══════════ -->
        <el-tab-pane label="全部备份记录" name="records">
          <div class="filter-bar">
            <el-input v-model="recordFilters.search" placeholder="搜索虚拟机 / 作业 / 主机 / 系统 / 负责人 / 部门" clearable style="width: 340px" @keyup.enter="searchRecords" @clear="searchRecords">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select v-model="recordFilters.result" placeholder="备份结果" clearable style="width: 120px" @change="searchRecords">
              <el-option label="成功" value="success" />
              <el-option label="失败" value="failed" />
            </el-select>
            <el-select v-model="recordFilters.backup_type" placeholder="备份类型" clearable style="width: 120px" @change="searchRecords">
              <el-option label="全量" value="full" />
              <el-option label="增量" value="incremental" />
            </el-select>
            <el-button type="primary" @click="searchRecords">查询</el-button>
            <el-button @click="resetRecordFilters">重置</el-button>
            <span class="total-hint">共 {{ recordPage.total }} 条备份记录</span>
          </div>
          <el-table :data="recordPage.items" stripe v-loading="loadingRecords" style="width: 100%" row-key="id">
            <template #empty><el-empty description="暂无备份记录" :image-size="70" /></template>
            <el-table-column type="expand" width="46">
              <template #default="{ row }">
                <div class="version-panel">
                  <div class="version-title">备份版本明细（共 {{ row.versions?.length || 0 }} 个版本，累计大小 {{ formatGb(row.versions_size_gb) }}）</div>
                  <el-table v-if="row.versions && row.versions.length" :data="row.versions" size="small" border>
                    <el-table-column prop="time" label="开始时间" width="165" />
                    <el-table-column label="结束时间" width="165"><template #default="{ row: v }">{{ v.end_time || '-' }}</template></el-table-column>
                    <el-table-column label="持续时间" width="105"><template #default="{ row: v }">{{ formatDuration(v.duration_seconds) }}</template></el-table-column>
                    <el-table-column label="类型" width="85">
                      <template #default="{ row: v }"><el-tag size="small" :type="v.type === 'full' ? 'success' : ''" effect="plain">{{ v.type_label }}</el-tag></template>
                    </el-table-column>
                    <el-table-column label="大小" width="105"><template #default="{ row: v }">{{ formatGb(v.size_gb) }}</template></el-table-column>
                  </el-table>
                  <div v-else class="text-muted" style="padding: 8px 0">暂无版本明细</div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="虚拟机 / 主机" min-width="205" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.vm_name || '-' }}<el-tag v-if="!row.asset_matched" size="small" type="warning" effect="plain" class="unmatched-tag">未匹配资产</el-tag></div>
                <div class="sub-line">{{ row.host_name || '-' }} · {{ row.host_ip || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="所属部门 / 负责人" min-width="165" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.department_name || '-' }}</div>
                <div class="sub-line">{{ row.owner_name || '-' }}<span v-if="row.owner_gh">({{ row.owner_gh }})</span></div>
              </template>
            </el-table-column>
            <el-table-column label="关联系统 / 管理员" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.system_names || '-' }}</div>
                <div class="sub-line">管理员: {{ row.system_managers || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="结果" width="92">
              <template #default="{ row }">
                <el-tag :type="row.result_success ? 'success' : 'danger'" size="small" :effect="row.result_success ? 'dark' : 'plain'">{{ row.result_label }}</el-tag>
                <div class="sub-line">{{ row.state || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="类型 / 版本" width="110">
              <template #default="{ row }">
                <el-tag size="small" :type="row.backup_type === 'full' ? 'success' : ''" effect="plain">{{ row.backup_type_label }}</el-tag>
                <div class="sub-line">{{ row.backup_versions }} 个版本</div>
              </template>
            </el-table-column>
            <el-table-column label="最近备份时间" width="165">
              <template #default="{ row }">
                <div>{{ formatTs(row.last_run_time) }}</div>
                <div class="sub-line">结束 {{ formatTs(row.last_completed_time) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="持续时间" width="92">
              <template #default="{ row }">{{ formatDuration(row.duration_seconds) }}</template>
            </el-table-column>
            <el-table-column label="大小" width="105">
              <template #default="{ row }">
                <div>{{ formatGb(row.vm_size_gb) }}</div>
                <div class="sub-line">累计 {{ formatGb(row.versions_size_gb) }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="job_name" label="作业名称" min-width="160" show-overflow-tooltip />
          </el-table>
          <div class="pagination-wrap" v-if="recordPage.total > 0">
            <el-pagination v-model:current-page="recordPage.page" v-model:page-size="recordPage.size" :total="recordPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchRecords" @current-change="fetchRecords" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 全部备份版本 ═══════════ -->
        <el-tab-pane label="全部备份版本" name="versions">
          <div class="filter-bar">
            <el-input v-model="versionFilters.search" placeholder="搜索虚拟机 / 系统 / 负责人 / 部门 / 作业" clearable style="width: 320px" @keyup.enter="searchVersions" @clear="searchVersions">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select v-model="versionFilters.version_type" placeholder="版本类型" clearable style="width: 120px" @change="searchVersions">
              <el-option label="全量" value="full" />
              <el-option label="增量" value="incremental" />
            </el-select>
            <el-button type="primary" @click="searchVersions">查询</el-button>
            <el-button @click="resetVersionFilters">重置</el-button>
            <span class="total-hint">共 {{ versionPage.total }} 个版本 · 累计 {{ formatGb(versionPage.total_size_gb) }}</span>
          </div>
          <el-table :data="versionPage.items" stripe v-loading="loadingVersions" style="width: 100%">
            <template #empty><el-empty description="暂无备份版本" :image-size="70" /></template>
            <el-table-column prop="start_time" label="开始时间" width="165" />
            <el-table-column label="结束时间" width="165"><template #default="{ row }">{{ row.end_time || '-' }}</template></el-table-column>
            <el-table-column label="持续时间" width="100"><template #default="{ row }">{{ formatDuration(row.duration_seconds) }}</template></el-table-column>
            <el-table-column label="类型" width="82">
              <template #default="{ row }"><el-tag size="small" :type="row.type === 'full' ? 'success' : ''" effect="plain">{{ row.type_label }}</el-tag></template>
            </el-table-column>
            <el-table-column label="大小" width="100"><template #default="{ row }">{{ formatGb(row.size_gb) }}</template></el-table-column>
            <el-table-column label="虚拟机" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.vm_name || '-' }}</div>
                <div class="sub-line">{{ row.host_ip || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="所属部门" min-width="140" show-overflow-tooltip><template #default="{ row }">{{ row.department_name || '-' }}</template></el-table-column>
            <el-table-column label="负责人" width="110" show-overflow-tooltip><template #default="{ row }">{{ row.owner_name || '-' }}</template></el-table-column>
            <el-table-column label="关联系统 / 管理员" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.system_names || '-' }}</div>
                <div class="sub-line">{{ row.system_managers || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="job_name" label="作业名称" min-width="150" show-overflow-tooltip />
          </el-table>
          <div class="pagination-wrap" v-if="versionPage.total > 0">
            <el-pagination v-model:current-page="versionPage.page" v-model:page-size="versionPage.size" :total="versionPage.total"
              :page-sizes="[20, 50, 100, 200]" layout="total, sizes, prev, pager, next" background
              @size-change="searchVersions" @current-change="fetchVersions" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 备份筛选规则 ═══════════ -->
        <el-tab-pane label="备份筛选规则" name="rules">
          <div class="rules-layout">
            <div class="rules-main">
              <el-form :model="rulesForm" label-width="160px" class="rules-form">
                <el-form-item label="需要备份的范围">
                  <el-radio-group v-model="rulesForm.require_power_on_only" :disabled="!canEdit">
                    <el-radio :label="true">仅开机运行的虚拟机需要备份（当前规则）</el-radio>
                    <el-radio :label="false">全部虚拟机资产都需要备份</el-radio>
                  </el-radio-group>
                  <div class="field-tip">当前规则：开机运行（poweredOn）的虚拟机都必须存在有效备份；关机虚拟机不纳入未备份/超时统计。</div>
                </el-form-item>

                <el-form-item label="备份超时天数">
                  <el-input-number v-model="rulesForm.overdue_days" :min="1" :max="365" :disabled="!canEdit" />
                  <span class="switch-hint">天</span>
                  <div class="field-tip">最近一次成功备份的完成时间超过该天数，判定为“备份超时”。</div>
                </el-form-item>

                <el-form-item label="排除部门">
                  <el-tree-select
                    v-model="rulesForm.exclude_dept_ids"
                    :data="deptTree"
                    :props="{ label: 'dwmc', value: 'id', children: 'children' }"
                    multiple
                    show-checkbox
                    check-strictly
                    filterable
                    clearable
                    collapse-tags
                    collapse-tags-tooltip
                    placeholder="不选择表示不排除任何部门"
                    :disabled="!canEdit"
                    style="width: 100%"
                  />
                  <div class="field-tip">所选部门及其下级部门的虚拟机不要求备份（例如测试环境、非业务部门）。</div>
                </el-form-item>

                <el-form-item label="排除关键字">
                  <el-input
                    v-model="rulesForm.exclude_keywords"
                    type="textarea"
                    :rows="2"
                    maxlength="500"
                    show-word-limit
                    placeholder="多个关键字用逗号分隔，例如：vCLS, vcenter8, 测试"
                    :disabled="!canEdit"
                  />
                  <div class="field-tip">按虚拟机名称或文件夹名称模糊匹配（不区分大小写），命中的虚拟机不要求备份。</div>
                </el-form-item>

                <el-form-item>
                  <el-button type="primary" :loading="rulesSaving" :disabled="!canEdit" @click="saveRules">保存规则</el-button>
                  <el-button @click="resetRulesForm">重置</el-button>
                </el-form-item>
              </el-form>
            </div>

            <div class="rules-side">
              <div class="side-card">
                <div class="side-title">规则说明</div>
                <ul class="rule-list">
                  <li>仅统计当前 vCenter 资产清单中状态正常的虚拟机（不含已从 vCenter 删除的软标记虚拟机）。</li>
                  <li>备份记录按虚拟机名称匹配；名称未匹配时，尝试用备份主机 IP 与虚拟机 IP 唯一匹配。</li>
                  <li>状态判定优先级：备份失败 → 未备份 → 备份超时 → 正常；无需备份单独统计。</li>
                  <li>备份失败：最近备份结果/状态不是成功；备份超时：最近成功备份超过设定天数。</li>
                  <li>操作系统优先使用椒图采集值，其次使用 vCenter 采集值。</li>
                  <li>备份数据来源于鼎甲备份系统扫描，可在「鼎甲管理」中触发扫描更新。</li>
                </ul>
              </div>
              <div class="side-card">
                <div class="side-title">备份设备状态</div>
                <div v-if="!devices.length" class="text-muted">暂无鼎甲设备</div>
                <div v-for="d in devices" :key="d.id" class="device-row">
                  <div class="device-head">
                    <span class="strong-name">{{ d.name }}</span>
                    <el-tag :type="d.last_scan_status === 'success' ? 'success' : d.last_scan_status === 'failed' ? 'danger' : 'info'" size="small">
                      {{ d.last_scan_status === 'success' ? '扫描成功' : d.last_scan_status === 'failed' ? '扫描失败' : '未扫描' }}
                    </el-tag>
                  </div>
                  <div class="sub-line">{{ d.host }} · 备份记录 {{ d.record_count }} 条</div>
                  <div class="sub-line">最近扫描：{{ formatTs(d.last_scan_time) }}</div>
                </div>
              </div>
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 虚拟机备份详情抽屉 -->
    <el-drawer v-model="detail.visible" :title="detail.item ? `虚拟机备份详情 - ${detail.item.vm_name}` : '虚拟机备份详情'" size="72%" destroy-on-close>
      <div v-loading="detail.loading">
        <template v-if="detail.item">
          <div class="drawer-actions">
            <el-button v-if="canGoVm(detail.item)" type="primary" :icon="Monitor" @click="goVm(detail.item)">查看虚拟机详情</el-button>
            <el-button v-if="detail.item.backup_status !== 'normal'" :icon="Warning" plain @click="switchVms(detail.item.backup_status); detail.visible = false">
              {{ detail.item.status_label }}虚拟机列表
            </el-button>
          </div>

          <el-alert
            v-if="detail.item.backup_requested"
            :title="`用户备份申请：${detail.item.backup_requested_by_name || '-'} 于 ${formatTs(detail.item.backup_requested_at)} 申请备份该虚拟机`"
            type="warning"
            :closable="false"
            show-icon
            style="margin-bottom: 12px"
          />
          <el-alert
            v-if="detail.item.backup_exemption_processed"
            :title="`无需备份：用户 ${detail.item.backup_exemption_marked_by_name || '-'} 于 ${formatTs(detail.item.backup_exemption_marked_at)} 标记无需备份，备份管理员 ${detail.item.backup_exemption_processed_by_name || '-'} 已撤销备份（${formatTs(detail.item.backup_exemption_processed_at)}）`"
            type="info"
            :closable="false"
            show-icon
            style="margin-bottom: 12px"
          />
          <el-alert
            v-else-if="detail.item.backup_exemption_pending"
            :title="`无需备份申请：用户 ${detail.item.backup_exemption_marked_by_name || '-'} 于 ${formatTs(detail.item.backup_exemption_marked_at)} 标记该虚拟机无需备份，等待备份管理员处理撤销备份`"
            type="warning"
            :closable="false"
            show-icon
            style="margin-bottom: 12px"
          />
          <el-alert
            v-if="detail.item.backup_status !== 'normal'"
            :title="`${detail.item.status_label}：${detail.item.status_reason || '-'}`"
            :type="detail.item.backup_status === 'not_required' ? 'info' : detail.item.backup_status === 'overdue' ? 'warning' : 'error'"
            :closable="false"
            show-icon
            style="margin-bottom: 12px"
          />

          <el-descriptions :column="3" border size="small" class="detail-desc">
            <el-descriptions-item label="虚拟机名称">{{ detail.item.vm_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="IP 地址">{{ detail.item.ip_address || '-' }}</el-descriptions-item>
            <el-descriptions-item label="电源状态">
              <el-tag :type="detail.item.power_state === 'poweredOn' ? 'success' : 'info'" size="small">{{ powerLabel(detail.item.power_state) }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="操作系统">{{ detail.item.os_name || '-' }}<span v-if="detail.item.os_source" class="sub-inline">({{ detail.item.os_source === 'qax' ? '椒图' : 'vCenter' }})</span></el-descriptions-item>
            <el-descriptions-item label="所属部门">{{ detail.item.department_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="虚拟机负责人">{{ detail.item.owner_name || '-' }}<span v-if="detail.item.owner_gh">({{ detail.item.owner_gh }})</span></el-descriptions-item>
            <el-descriptions-item label="文件夹">{{ detail.item.vm_folder || '-' }}</el-descriptions-item>
            <el-descriptions-item label="集群 / ESXi">{{ detail.item.cluster || '-' }} / {{ detail.item.esxi_host || '-' }}</el-descriptions-item>
            <el-descriptions-item label="置备 / 已用">{{ formatGb(detail.item.provisioned_gb) }} / {{ formatGb(detail.item.used_gb) }}</el-descriptions-item>
            <el-descriptions-item label="系统管理员">{{ detail.item.system_managers || '-' }}</el-descriptions-item>
            <el-descriptions-item label="系统负责人">{{ detail.item.system_owners || '-' }}</el-descriptions-item>
            <el-descriptions-item label="备份状态">
              <el-tag :type="statusTag(detail.item.backup_status)" size="small">{{ detail.item.status_label }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="备注" :span="3">{{ detail.item.remark || '-' }}</el-descriptions-item>
          </el-descriptions>

          <div class="section-title">关联信息系统</div>
          <el-table :data="detail.item.systems || []" size="small" border>
            <template #empty><span class="text-muted">未关联信息系统</span></template>
            <el-table-column prop="system_name" label="信息系统" min-width="180" show-overflow-tooltip />
            <el-table-column label="管理员" width="150">
              <template #default="{ row }">{{ row.manager_name || '-' }}<span v-if="row.manager_gh">({{ row.manager_gh }})</span></template>
            </el-table-column>
            <el-table-column label="负责人" width="150">
              <template #default="{ row }">{{ row.owner_name || '-' }}<span v-if="row.owner_gh">({{ row.owner_gh }})</span></template>
            </el-table-column>
          </el-table>

          <div class="section-title">最近备份信息</div>
          <template v-if="detail.item.record">
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="作业名称">{{ detail.item.record.job_name || '-' }}</el-descriptions-item>
              <el-descriptions-item label="备份设备">{{ detail.item.record.device_name || '-' }}</el-descriptions-item>
              <el-descriptions-item label="备份结果">
                <el-tag :type="detail.item.record.result_success ? 'success' : 'danger'" size="small">{{ detail.item.record.result_label }}</el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="开始时间">{{ formatTs(detail.item.record.last_run_time) }}</el-descriptions-item>
              <el-descriptions-item label="结束时间">{{ formatTs(detail.item.record.last_completed_time) }}</el-descriptions-item>
              <el-descriptions-item label="持续时间">{{ formatDuration(detail.item.record.duration_seconds) }}</el-descriptions-item>
              <el-descriptions-item label="备份类型">{{ detail.item.record.backup_type_label }}</el-descriptions-item>
              <el-descriptions-item label="备份大小">{{ formatGb(detail.item.record.vm_size_gb) }}</el-descriptions-item>
              <el-descriptions-item label="版本数">{{ detail.item.record.backup_versions }}</el-descriptions-item>
              <el-descriptions-item label="主机 IP">{{ detail.item.record.host_ip || '-' }}</el-descriptions-item>
              <el-descriptions-item label="匹配方式">{{ detail.item.record.match_method === 'name' || detail.item.record.match_method === 'name_ci' ? '虚拟机名称匹配' : detail.item.record.match_method === 'ip' ? 'IP 匹配' : '-' }}</el-descriptions-item>
              <el-descriptions-item label="全部版本累计">{{ formatGb(detail.item.record.versions_size_gb) }}</el-descriptions-item>
            </el-descriptions>
          </template>
          <el-alert v-else title="未找到该虚拟机的鼎甲备份记录" type="error" :closable="false" show-icon />

          <div class="section-title">全部备份版本（{{ detail.item.versions?.length || 0 }} 个）</div>
          <el-table :data="detail.item.versions || []" size="small" border v-if="detail.item.versions && detail.item.versions.length">
            <el-table-column prop="time" label="开始时间" width="165" />
            <el-table-column label="结束时间" width="165"><template #default="{ row }">{{ row.end_time || '-' }}</template></el-table-column>
            <el-table-column label="持续时间" width="105"><template #default="{ row }">{{ formatDuration(row.duration_seconds) }}</template></el-table-column>
            <el-table-column label="类型" width="85">
              <template #default="{ row }"><el-tag size="small" :type="row.type === 'full' ? 'success' : ''" effect="plain">{{ row.type_label }}</el-tag></template>
            </el-table-column>
            <el-table-column label="大小" width="105"><template #default="{ row }">{{ formatGb(row.size_gb) }}</template></el-table-column>
          </el-table>
          <div v-else class="text-muted">暂无备份版本明细</div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Refresh, Search, View, Monitor, Warning, CircleCheck, Clock,
  FolderOpened, Coin, Tickets,
} from '@element-plus/icons-vue'
import api from '@/api'
import { useAuthStore } from '@/store/auth'
import { getDepartmentTree } from '@/api/departments'

const router = useRouter()
const authStore = useAuthStore()
const activeTab = ref('requests')
const canEdit = computed(() => authStore.can('backup_ops', 'edit'))

const loadingOverview = ref(false)
const summary = ref({})
const devices = ref([])
const deptTree = ref([])

const requestFilters = reactive({ search: '' })
const requestPage = reactive({ items: [], total: 0, page: 1, size: 20 })
const loadingRequests = ref(false)

const exemptionFilters = reactive({ search: '', status: '' })
const exemptionPage = reactive({ items: [], total: 0, page: 1, size: 20 })
const loadingExemptions = ref(false)
const exemptionSendingId = ref(null)

const vmFilters = reactive({ search: '', status: '', power_state: '' })
const vmPage = reactive({ items: [], total: 0, page: 1, size: 20 })
const loadingVms = ref(false)

const recordFilters = reactive({ search: '', result: '', backup_type: '' })
const recordPage = reactive({ items: [], total: 0, page: 1, size: 20 })
const loadingRecords = ref(false)

const versionFilters = reactive({ search: '', version_type: '' })
const versionPage = reactive({ items: [], total: 0, total_size_gb: 0, page: 1, size: 20 })
const loadingVersions = ref(false)

const rulesForm = reactive({
  require_power_on_only: true,
  overdue_days: 7,
  exclude_dept_ids: [],
  exclude_keywords: '',
})
const rulesSaving = ref(false)

const detail = reactive({ visible: false, loading: false, item: null })

function pad(n) { return String(n).padStart(2, '0') }
function formatTs(val) {
  if (!val) return '-'
  const s = String(val)
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) return s.slice(0, 16)
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return s
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
function formatDuration(s) {
  if (s === null || s === undefined || s === '') return '-'
  const n = Number(s)
  if (!Number.isFinite(n) || n < 0) return '-'
  const h = Math.floor(n / 3600)
  const m = Math.floor((n % 3600) / 60)
  const sec = Math.floor(n % 60)
  if (h > 0) return `${h}:${pad(m)}:${pad(sec)}`
  if (m > 0) return `${m}:${pad(sec)}`
  return `0:${pad(sec)}`
}
function formatGb(v) {
  if (v === null || v === undefined || v === '') return '-'
  const n = Number(v)
  if (!Number.isFinite(n)) return '-'
  if (n >= 1024) return (n / 1024).toFixed(2) + ' TB'
  return n.toFixed(1) + ' GB'
}
function powerLabel(p) {
  if (p === 'poweredOn') return '开机'
  if (p === 'poweredOff') return '关机'
  if (p === 'suspended') return '挂起'
  return p || '-'
}
function statusTag(s) {
  if (s === 'normal') return 'success'
  if (s === 'failed') return 'danger'
  if (s === 'no_backup') return 'danger'
  if (s === 'overdue') return 'warning'
  return 'info'
}
function errText(e, fallback) {
  const detail = e?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}
function showActionError(e, fallback) {
  const status = e?.response?.status
  if (status && status >= 500) return
  ElMessage.error(errText(e, fallback))
}
function syncRulesForm(r) {
  rulesForm.require_power_on_only = r?.require_power_on_only !== false
  rulesForm.overdue_days = r?.overdue_days ?? 7
  rulesForm.exclude_dept_ids = Array.isArray(r?.exclude_dept_ids) ? [...r.exclude_dept_ids] : []
  rulesForm.exclude_keywords = r?.exclude_keywords || ''
}
function resetRulesForm() {
  syncRulesForm(summaryRules.value)
  ElMessage.info('已恢复为当前已保存的规则')
}
const summaryRules = ref({})

async function fetchOverview() {
  loadingOverview.value = true
  try {
    const { data } = await api.get('/ops/backup/overview')
    summary.value = data.summary || {}
    summaryRules.value = data.rules || {}
    devices.value = data.devices || []
    syncRulesForm(summaryRules.value)
  } catch (e) {
    showActionError(e, '加载备份概览失败')
  } finally {
    loadingOverview.value = false
  }
}

async function fetchRequests() {
  loadingRequests.value = true
  try {
    const { data } = await api.get('/ops/backup/requests', {
      params: {
        page: requestPage.page, size: requestPage.size,
        search: requestFilters.search || '',
      },
    })
    requestPage.items = data.items || []
    requestPage.total = data.total || 0
    if (data.summary) summary.value = data.summary
  } catch (e) {
    showActionError(e, '加载用户备份申请失败')
  } finally {
    loadingRequests.value = false
  }
}
function searchRequests() { requestPage.page = 1; fetchRequests() }
function resetRequestFilters() { requestFilters.search = ''; searchRequests() }
function switchRequests() {
  activeTab.value = 'requests'
  requestPage.page = 1
  fetchRequests()
}

async function fetchExemptions() {
  loadingExemptions.value = true
  try {
    const { data } = await api.get('/ops/backup/exemptions', {
      params: {
        page: exemptionPage.page, size: exemptionPage.size,
        search: exemptionFilters.search || '', status: exemptionFilters.status || '',
      },
    })
    exemptionPage.items = data.items || []
    exemptionPage.total = data.total || 0
    if (data.summary) summary.value = data.summary
  } catch (e) {
    showActionError(e, '加载无需备份列表失败')
  } finally {
    loadingExemptions.value = false
  }
}
function searchExemptions() { exemptionPage.page = 1; fetchExemptions() }
function resetExemptionFilters() { exemptionFilters.search = ''; exemptionFilters.status = ''; searchExemptions() }
function switchExemptions() {
  activeTab.value = 'exemptions'
  exemptionPage.page = 1
  fetchExemptions()
}
async function processExemption(row) {
  try {
    await ElMessageBox.confirm(
      `确定撤销虚拟机「${row.vm_name}」的备份并标记为无需备份吗？请在鼎甲备份系统中同步撤销实际备份任务。`,
      '撤销备份确认',
      { type: 'warning', confirmButtonText: '撤销备份', cancelButtonText: '取消' },
    )
  } catch { return }
  exemptionSendingId.value = row.exemption_id
  try {
    const { data } = await api.post(`/ops/backup/exemptions/${row.exemption_id}/revoke-backup`)
    ElMessage.success(data.message || '已撤销备份')
    await Promise.all([fetchOverview(), fetchExemptions(), fetchVms(), fetchRecords()])
  } catch (e) {
    showActionError(e, '撤销备份失败')
  } finally {
    exemptionSendingId.value = null
  }
}

async function fetchVms() {
  loadingVms.value = true
  try {
    const { data } = await api.get('/ops/backup/vms', {
      params: {
        page: vmPage.page, size: vmPage.size,
        search: vmFilters.search || '', status: vmFilters.status || '',
        power_state: vmFilters.power_state || '',
      },
    })
    vmPage.items = data.items || []
    vmPage.total = data.total || 0
    if (data.summary) summary.value = data.summary
  } catch (e) {
    showActionError(e, '加载虚拟机备份状态失败')
  } finally {
    loadingVms.value = false
  }
}
function searchVms() { vmPage.page = 1; fetchVms() }
function resetVmFilters() {
  vmFilters.search = ''
  vmFilters.status = ''
  vmFilters.power_state = ''
  searchVms()
}
function switchVms(status) {
  activeTab.value = 'vms'
  vmFilters.status = status || ''
  vmPage.page = 1
  fetchVms()
}

async function fetchRecords() {
  loadingRecords.value = true
  try {
    const { data } = await api.get('/ops/backup/records', {
      params: {
        page: recordPage.page, size: recordPage.size,
        search: recordFilters.search || '', result: recordFilters.result || '',
        backup_type: recordFilters.backup_type || '',
      },
    })
    recordPage.items = data.items || []
    recordPage.total = data.total || 0
  } catch (e) {
    showActionError(e, '加载备份记录失败')
  } finally {
    loadingRecords.value = false
  }
}
function searchRecords() { recordPage.page = 1; fetchRecords() }
function resetRecordFilters() {
  recordFilters.search = ''
  recordFilters.result = ''
  recordFilters.backup_type = ''
  searchRecords()
}

async function fetchVersions() {
  loadingVersions.value = true
  try {
    const { data } = await api.get('/ops/backup/versions', {
      params: {
        page: versionPage.page, size: versionPage.size,
        search: versionFilters.search || '', version_type: versionFilters.version_type || '',
      },
    })
    versionPage.items = data.items || []
    versionPage.total = data.total || 0
    versionPage.total_size_gb = data.total_size_gb || 0
  } catch (e) {
    showActionError(e, '加载备份版本失败')
  } finally {
    loadingVersions.value = false
  }
}
function searchVersions() { versionPage.page = 1; fetchVersions() }
function resetVersionFilters() {
  versionFilters.search = ''
  versionFilters.version_type = ''
  searchVersions()
}

async function openVmDetail(row) {
  detail.visible = true
  detail.loading = true
  detail.item = null
  try {
    const { data } = await api.get(`/ops/backup/vms/${row.vm_id}`)
    detail.item = data
  } catch (e) {
    showActionError(e, '加载虚拟机备份详情失败')
  } finally {
    detail.loading = false
  }
}

function canGoVm(row) {
  return !!(row?.vm_name && (authStore.can('task_overview', 'view') || authStore.can('assets', 'view')))
}
function goVm(row) {
  if (!row?.vm_name) return
  if (authStore.can('task_overview', 'view')) router.push({ path: '/task-overview/vm', query: { name: row.vm_name } })
  else router.push({ path: '/sys/assets', query: { search: row.vm_name } })
}

async function saveRules() {
  if (rulesForm.overdue_days < 1 || rulesForm.overdue_days > 365) {
    ElMessage.warning('备份超时天数需在 1-365 之间')
    return
  }
  rulesSaving.value = true
  try {
    const { data } = await api.put('/ops/backup/rules', { ...rulesForm })
    summaryRules.value = data.rules || summaryRules.value
    syncRulesForm(summaryRules.value)
    ElMessage.success(data.message || '备份筛选规则已保存')
    await Promise.all([fetchOverview(), fetchVms()])
  } catch (e) {
    showActionError(e, '保存备份规则失败')
  } finally {
    rulesSaving.value = false
  }
}

async function refreshAll() {
  await fetchOverview()
  if (activeTab.value === 'requests') await fetchRequests()
  else if (activeTab.value === 'exemptions') await fetchExemptions()
  else if (activeTab.value === 'records') await fetchRecords()
  else if (activeTab.value === 'versions') await fetchVersions()
  else await fetchVms()
}

watch(activeTab, (tab) => {
  if (tab === 'requests' && requestPage.items.length === 0) fetchRequests()
  else if (tab === 'exemptions' && exemptionPage.items.length === 0) fetchExemptions()
  else if (tab === 'vms' && vmPage.items.length === 0) fetchVms()
  else if (tab === 'records' && recordPage.items.length === 0) fetchRecords()
  else if (tab === 'versions' && versionPage.items.length === 0) fetchVersions()
})

onMounted(async () => {
  fetchOverview()
  fetchRequests()
  try {
    deptTree.value = await getDepartmentTree(true)
  } catch { /* ignore */ }
})
</script>

<style scoped>
.backup-ops-page { max-width: 1560px; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; }
.page-header h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.header-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }

.summary-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr)); gap: 10px; margin-bottom: 14px; }
.summary-card {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer;
  background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px;
  transition: all .2s; min-width: 0;
}
.summary-card:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(15, 23, 42, .06); border-color: var(--color-primary); }
.summary-card.request { border-color: rgba(245, 158, 11, .35); background: linear-gradient(135deg, rgba(245, 158, 11, .08), var(--color-bg-card)); }
.summary-card.exemption { border-color: rgba(99, 102, 241, .3); background: linear-gradient(135deg, rgba(99, 102, 241, .07), var(--color-bg-card)); }
.summary-card.primary { border-color: rgba(15, 118, 110, .25); }
.summary-card.danger { border-color: rgba(239, 68, 68, .2); }
.summary-card.warning { border-color: rgba(245, 158, 11, .25); }
.summary-card.success { border-color: rgba(16, 185, 129, .2); }
.summary-card.capacity { border-color: rgba(99, 102, 241, .2); }
.summary-icon { width: 32px; height: 32px; border-radius: 9px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.summary-icon.all { background: rgba(99, 102, 241, .12); color: #6366f1; }
.summary-icon.primary { background: rgba(15, 118, 110, .12); color: #0f766e; }
.summary-icon.danger { background: rgba(239, 68, 68, .12); color: #ef4444; }
.summary-icon.warning { background: rgba(245, 158, 11, .14); color: #d97706; }
.summary-icon.success { background: rgba(16, 185, 129, .12); color: #059669; }
.summary-icon.request { background: rgba(245, 158, 11, .16); color: #d97706; }
.summary-icon.exemption { background: rgba(99, 102, 241, .14); color: #6366f1; }
.summary-info { min-width: 0; }
.summary-value { font-size: 18px; font-weight: 800; line-height: 1.15; color: var(--color-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.summary-label { font-size: 10px; color: var(--color-text-secondary); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px; padding: 10px 14px 14px; }
.ops-tabs :deep(.el-tabs__header) { margin-bottom: 12px; }
.filter-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.total-hint { margin-left: auto; font-size: 13px; color: var(--color-text-muted); white-space: nowrap; }
.request-tip { font-size: 12px; color: #b45309; background: rgba(245, 158, 11, .1); padding: 4px 8px; border-radius: 6px; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }

.strong-name { font-weight: 600; color: var(--color-text); }
.sub-line { font-size: 11px; color: #909399; margin-top: 2px; line-height: 1.4; word-break: break-all; }
.sub-inline { font-size: 11px; color: #909399; margin-left: 3px; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.text-muted { color: var(--color-text-muted); font-size: 12px; }
.qax-mark { display: inline-block; font-size: 10px; padding: 0 4px; border-radius: 3px; color: #0f766e; background: rgba(15, 118, 110, .1); margin-left: 4px; }
.unmatched-tag { margin-left: 6px; }
.request-line { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; margin-top: 3px; }
.action-icons { display: inline-flex; align-items: center; gap: 4px; }
.action-icons .el-button { margin-left: 0; }
.version-panel { padding: 6px 0 6px 26px; }
.version-title { font-size: 12px; color: #606266; margin-bottom: 6px; font-weight: 600; }

.rules-layout { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 16px; align-items: start; }
.rules-main { min-width: 0; }
.rules-side { display: flex; flex-direction: column; gap: 12px; }
.switch-hint { margin-left: 8px; font-size: 12px; color: #909399; }
.field-tip { font-size: 12px; color: #909399; margin-top: 4px; line-height: 1.5; width: 100%; }
.side-card { background: #fafbfc; border: 1px solid var(--color-border); border-radius: 10px; padding: 12px 14px; }
.side-title { font-weight: 700; font-size: 14px; margin-bottom: 8px; color: var(--color-text); }
.rule-list { margin: 0; padding-left: 18px; font-size: 12px; color: #606266; line-height: 1.85; }
.rule-list li { margin-bottom: 4px; }
.device-row { padding: 8px 0; border-bottom: 1px dashed #ebeef5; }
.device-row:last-child { border-bottom: none; padding-bottom: 0; }
.device-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }

.drawer-actions { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
.detail-desc { margin-bottom: 6px; }
.section-title { font-weight: 700; font-size: 14px; margin: 16px 0 8px; color: var(--color-text); }

@media (max-width: 1400px) {
  .summary-row { grid-template-columns: repeat(4, minmax(0, 1fr)); }
}
@media (max-width: 1100px) {
  .summary-row { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .rules-layout { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .summary-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .page-header { flex-direction: column; }
  .filter-bar :deep(.el-input), .filter-bar :deep(.el-select) { width: 100% !important; }
  .total-hint { margin-left: 0; width: 100%; }
  .rules-form :deep(.el-form-item__content) { flex-wrap: wrap; }
}
</style>
