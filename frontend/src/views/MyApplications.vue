<template>
  <div class="my-applications-page">
    <div class="page-header">
      <div>
        <h2>我的申请</h2>
        <p class="page-desc">集中查看虚拟机、域名、备份、安全组件等申请事项与办理状态；当前支持发起虚拟机申请及查看备份申请</p>
      </div>
      <div class="header-actions">
        <el-button v-if="canEdit" type="primary" :icon="Plus" @click="router.push('/my-applications/vm-apply')">发起虚拟机申请</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <div class="table-card">
      <el-tabs v-model="activeTab" class="app-tabs">
        <!-- ═══════════ 虚拟机申请 ═══════════ -->
        <el-tab-pane label="虚拟机申请" name="vm">
          <div class="summary-row">
            <div class="summary-chip" :class="{ active: filters.status === '' }" @click="setStatus('')">全部 <b>{{ summary.total || 0 }}</b></div>
            <div class="summary-chip" :class="{ active: filters.status === 'submitted' }" @click="setStatus('submitted')">发起申请 <b class="c-orange">{{ summary.submitted || 0 }}</b></div>
            <div class="summary-chip" :class="{ active: filters.status === 'hall_created' }" @click="setStatus('hall_created')">办事大厅已创建 <b>{{ summary.hall_created || 0 }}</b></div>
            <div class="summary-chip" :class="{ active: filters.status === 'approving' }" @click="setStatus('approving')">审批中 <b class="c-orange">{{ summary.approving || 0 }}</b></div>
            <div class="summary-chip" :class="{ active: filters.status === 'approved' }" @click="setStatus('approved')">审批通过 <b class="c-green">{{ summary.approved || 0 }}</b></div>
            <div class="summary-chip" :class="{ active: filters.status === 'completed' }" @click="setStatus('completed')">已办结 <b class="c-green">{{ summary.completed || 0 }}</b></div>
            <div class="summary-chip" :class="{ active: filters.status === 'rejected' }" @click="setStatus('rejected')">已驳回 <b class="c-red">{{ summary.rejected || 0 }}</b></div>
            <div class="summary-chip" :class="{ active: filters.status === 'withdrawn' }" @click="setStatus('withdrawn')">已撤销 <b>{{ summary.withdrawn || 0 }}</b></div>
          </div>
          <div class="filter-bar">
            <el-input v-model="filters.search" placeholder="搜索申请编号 / 业务系统 / 用途 / 供应链 / 虚拟机" clearable style="width: 320px" @keyup.enter="searchVm" @clear="searchVm">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-button type="primary" @click="searchVm">查询</el-button>
            <el-button @click="resetVmFilters">重置</el-button>
            <span class="total-hint">共 {{ page.total }} 条虚拟机申请</span>
          </div>
          <el-table :data="page.items" stripe v-loading="loading" style="width: 100%" row-key="id">
            <template #empty><el-empty description="暂无虚拟机申请，点击右上角发起申请" :image-size="70" /></template>
            <el-table-column label="申请编号" width="190">
              <template #default="{ row }">
                <div class="strong-name">{{ row.application_no }}</div>
                <div class="sub-line">{{ formatTs(row.created_at) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="申请人 / 部门" min-width="145" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.applicant_name || '-' }}<span v-if="row.applicant_gh" class="sub-inline">({{ row.applicant_gh }})</span></div>
                <div class="sub-line">{{ row.applicant_dept_name || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="虚拟机用途 / 业务系统" min-width="230" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.system_name || '-' }}<el-tag v-if="row.system_newly_created" size="small" type="warning" effect="plain" style="margin-left: 4px">流程新增</el-tag></div>
                <div class="sub-line">{{ row.purpose || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="供应链单位 / 联系人" min-width="190" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.vendor_name || '-' }}</div>
                <div class="sub-line">{{ row.vendor_contact || '-' }}<span v-if="row.vendor_phone"> {{ row.vendor_phone }}</span><span v-if="row.supply_chain_snapshot?.filer_name"> · 填报人：{{ row.supply_chain_snapshot.filer_name }}</span></div>
              </template>
            </el-table-column>
            <el-table-column label="虚拟机配置" min-width="180">
              <template #default="{ row }">
                <div>{{ row.cpu_cores }} 核 / {{ row.memory_gb }} GB / {{ row.os_name }}</div>
                <div class="sub-line">存储：{{ storageText(row.storage) }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="vm_role" label="角色" width="110" show-overflow-tooltip />
            <el-table-column label="流程状态" width="150">
              <template #default="{ row }">
                <el-tag :type="statusTag(row.status)" size="small" :effect="row.status === 'completed' ? 'dark' : 'plain'">{{ row.status_label }}</el-tag>
                <div v-if="row.status_note" class="sub-line ellipsis" :title="row.status_note">{{ row.status_note }}</div>
              </template>
            </el-table-column>
            <el-table-column label="办结虚拟机" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <el-link v-if="row.vm_name" type="primary" :underline="false" @click="goVm(row.vm_name)">{{ row.vm_name }}</el-link>
                <span v-else class="text-muted">-</span>
                <div v-if="row.assigned_at" class="sub-line">已认领 · {{ formatTs(row.assigned_at) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="320" fixed="right" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" :icon="View" @click="openDetail(row)">详情</el-button>
                <el-button v-if="row.status === 'submitted'" link type="warning" size="small" :icon="Promotion" @click="sendHall(row)">发送办事大厅</el-button>
                <el-button v-if="canEdit && row.status === 'submitted'" link type="info" size="small" :icon="RefreshLeft" @click="withdrawApp(row)">撤销</el-button>
                <el-button v-if="canEdit && row.status === 'rejected'" link type="primary" size="small" :icon="Edit" @click="resubmitApp(row)">修改重提</el-button>
                <el-button v-if="canEdit && ['submitted', 'withdrawn', 'rejected'].includes(row.status)" link type="danger" size="small" :icon="Delete" @click="deleteApp(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="page.total > 0">
            <el-pagination v-model:current-page="page.page" v-model:page-size="page.size" :total="page.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchVm" @current-change="fetchVm" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 备份申请 ═══════════ -->
        <el-tab-pane label="备份申请" name="backup">
          <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px"
            title="备份申请来源于「我的虚拟机」页面中对虚拟机发起的备份申请，可在此查看申请及处理状态；如需新增或撤销，请前往我的虚拟机操作。" />
          <el-table :data="backupRequests" stripe v-loading="loadingBackup" style="width: 100%">
            <template #empty><el-empty description="暂无备份申请" :image-size="70" /></template>
            <el-table-column prop="vm_name" label="虚拟机名称" min-width="200" show-overflow-tooltip>
              <template #default="{ row }">
                <el-link type="primary" :underline="false" @click="goVm(row.vm_name)">{{ row.vm_name }}</el-link>
              </template>
            </el-table-column>
            <el-table-column label="申请人" width="120">
              <template #default="{ row }">{{ row.requested_by_name || '-' }}</template>
            </el-table-column>
            <el-table-column label="申请时间" width="170">
              <template #default="{ row }">{{ formatTs(row.requested_at) }}</template>
            </el-table-column>
            <el-table-column label="处理状态" width="120">
              <template #default="{ row }">
                <el-tag :type="row.status === 'pending' ? 'warning' : 'info'" size="small">{{ row.status_label }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="撤销时间" width="170">
              <template #default="{ row }">{{ formatTs(row.revoked_at) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- ═══════════ 域名申请 / 安全组件申请 ═══════════ -->
        <el-tab-pane label="域名申请" name="domain">
          <el-empty description="域名申请流程正在建设中，后续将支持在线发起域名申请与办理进度查看" :image-size="80" />
        </el-tab-pane>
        <el-tab-pane label="安全组件申请" name="security">
          <el-empty description="安全组件申请流程正在建设中，后续将支持椒图、备份等安全组件的申请与办理进度查看" :image-size="80" />
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 申请详情抽屉 -->
    <el-drawer v-model="detail.visible" :title="detail.app ? `申请详情 - ${detail.app.application_no}` : '申请详情'" size="72%" destroy-on-close>
      <div v-loading="detail.loading">
        <template v-if="detail.app">
          <div class="detail-actions">
            <el-button v-if="detail.app.status === 'submitted'" type="warning" :icon="Promotion" :loading="detail.sending" @click="sendHall(detail.app, true)">发送到办事大厅</el-button>
            <el-button v-if="canEdit && detail.app.status === 'submitted'" type="info" plain :icon="RefreshLeft" @click="withdrawApp(detail.app, true)">撤销申请</el-button>
            <el-button v-if="canEdit && detail.app.status === 'rejected'" type="primary" :icon="Edit" @click="resubmitApp(detail.app, true)">修改并重新提交</el-button>
            <el-button v-if="canEdit && ['submitted', 'withdrawn', 'rejected'].includes(detail.app.status)" type="danger" plain :icon="Delete" @click="deleteApp(detail.app, true)">删除申请</el-button>
            <el-button v-if="detail.app.hall_url" :icon="Link" @click="openHall(detail.app.hall_url)">打开办事大厅入口</el-button>
            <el-button v-if="detail.app.vm_name" type="primary" :icon="Monitor" @click="goVm(detail.app.vm_name)">查看虚拟机</el-button>
          </div>

          <el-alert v-if="detail.app.status === 'withdrawn'" type="info" :closable="false" show-icon style="margin-bottom: 12px"
            title="该申请已由申请人撤销，尚未进入办事大厅及后续流程。" />
          <el-alert v-else-if="detail.app.status === 'rejected'" type="error" :closable="false" show-icon style="margin-bottom: 12px"
            :title="`申请已驳回：${detail.app.status_note || '请联系管理员了解原因'}`" />
          <el-alert v-else-if="detail.app.status === 'completed'" type="success" :closable="false" show-icon style="margin-bottom: 12px"
            :title="`申请已办结，虚拟机「${detail.app.vm_name || '-'}」已分配给您并完成认领`" />

          <div class="step-box">
            <el-steps :active="stepActive(detail.app.status)" :process-status="failedStep(detail.app.status) ? 'error' : 'process'" finish-status="success" align-center>
              <el-step title="发起申请" :description="formatTs(detail.app.created_at)" />
              <el-step title="办事大厅创建流程" :description="formatTs(detail.app.hall_created_at)" />
              <el-step title="审批" :description="detail.app.approved_at ? '审批通过' : detail.app.status === 'rejected' ? '已驳回' : detail.app.status === 'approving' ? '审批中' : ''" />
              <el-step title="办结并分配虚拟机" :description="detail.app.completed_at ? formatTs(detail.app.completed_at) : ''" />
            </el-steps>
          </div>

          <el-descriptions :column="2" border size="small" class="detail-desc">
            <el-descriptions-item label="申请编号">{{ detail.app.application_no }}</el-descriptions-item>
            <el-descriptions-item label="当前状态">
              <el-tag :type="statusTag(detail.app.status)" size="small">{{ detail.app.status_label }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="申请人">{{ detail.app.applicant_name }}（{{ detail.app.applicant_gh || '-' }}）</el-descriptions-item>
            <el-descriptions-item label="所属部门">{{ detail.app.applicant_dept_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="虚拟机用途" :span="2">{{ detail.app.purpose || '-' }}</el-descriptions-item>
            <el-descriptions-item label="业务系统">{{ detail.app.system_name || '-' }}<span v-if="detail.app.system_newly_created" class="sub-inline">（流程新增）</span></el-descriptions-item>
            <el-descriptions-item label="系统所属部门">{{ detail.app.system_snapshot?.dept_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="供应链单位">{{ detail.app.vendor_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="供应链联系人">{{ detail.app.vendor_contact || '-' }} {{ detail.app.vendor_phone || '' }}</el-descriptions-item>
            <el-descriptions-item label="供应链填报人">{{ detail.app.supply_chain_snapshot?.filer_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="虚拟机角色">{{ detail.app.vm_role || '-' }}</el-descriptions-item>
            <el-descriptions-item label="CPU / 内存">{{ detail.app.cpu_cores }} 核 / {{ detail.app.memory_gb }} GB</el-descriptions-item>
            <el-descriptions-item label="操作系统">{{ detail.app.os_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="存储配置" :span="2">
              <div v-for="(d, i) in (detail.app.storage || [])" :key="i">{{ d.mount_point }}：{{ d.capacity_gb }} GB</div>
            </el-descriptions-item>
            <el-descriptions-item label="办结虚拟机" :span="2">
              <template v-if="detail.app.vm_name">
                <el-link type="primary" :underline="false" @click="goVm(detail.app.vm_name)">{{ detail.app.vm_name }}</el-link>
                <span class="sub-inline">已分配给申请人并完成认领 · {{ formatTs(detail.app.assigned_at) }} · 分配人：{{ detail.app.assigned_by_name || '-' }}</span>
              </template>
              <span v-else class="text-muted">尚未分配虚拟机</span>
            </el-descriptions-item>
            <el-descriptions-item v-if="detail.app.hall_url" label="办事大厅入口" :span="2">
              <el-link type="primary" :href="detail.app.hall_url" target="_blank" rel="noopener">{{ detail.app.hall_url }}</el-link>
            </el-descriptions-item>
          </el-descriptions>

          <div class="section-title">办理流程记录</div>
          <el-timeline v-if="detail.app.logs && detail.app.logs.length">
            <el-timeline-item v-for="log in detail.app.logs" :key="log.id" :timestamp="formatTs(log.created_at)" placement="top" :type="log.status === 'rejected' ? 'danger' : log.status === 'completed' ? 'success' : 'primary'">
              <div class="log-title">{{ log.action || log.status_label }} <span class="log-status">{{ STATUS_MAP[log.status] || log.status }}</span></div>
              <div class="log-remark">{{ log.remark || '-' }}</div>
              <div class="log-operator">操作人：{{ log.operator_name || '系统' }}</div>
            </el-timeline-item>
          </el-timeline>
          <div v-else class="text-muted">暂无流程记录</div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Search, View, Promotion, Link, Monitor, RefreshLeft, Delete, Edit } from '@element-plus/icons-vue'
import api from '@/api'
import { useAuthStore } from '@/store/auth'

const router = useRouter()
const authStore = useAuthStore()
const canEdit = computed(() => authStore.can('my_applications', 'edit'))
const activeTab = ref('vm')
const loading = ref(false)
const loadingBackup = ref(false)
const filters = reactive({ status: '', search: '' })
const page = reactive({ items: [], total: 0, page: 1, size: 20 })
const summary = ref({})
const backupRequests = ref([])
const detail = reactive({ visible: false, loading: false, app: null, sending: false })
const STATUS_MAP = {
  submitted: '发起申请', hall_created: '办事大厅创建流程', approving: '审批中',
  approved: '审批通过', completed: '已办结', rejected: '已驳回', withdrawn: '已撤销',
}
function pad(n) { return String(n).padStart(2, '0') }
function formatTs(val) {
  if (!val) return ''
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return String(val)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
function statusTag(s) {
  if (s === 'completed' || s === 'approved') return 'success'
  if (s === 'rejected') return 'danger'
  if (s === 'submitted' || s === 'approving') return 'warning'
  return 'info'
}
function failedStep(s) { return s === 'rejected' || s === 'withdrawn' }
function storageText(storage) {
  if (!storage || !storage.length) return '-'
  return storage.map(d => `${d.mount_point} ${d.capacity_gb}G`).join('、')
}
function stepActive(status) {
  if (status === 'submitted') return 1
  if (status === 'withdrawn') return 1
  if (status === 'hall_created') return 2
  if (status === 'approving' || status === 'approved' || status === 'rejected') return 3
  if (status === 'completed') return 4
  return 0
}
function errText(e, fallback) {
  const detail = e?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}

async function fetchVm() {
  loading.value = true
  try {
    const { data } = await api.get('/my-applications/vm', {
      params: { page: page.page, size: page.size, status: filters.status || '', search: filters.search || '' },
    })
    page.items = data.items || []
    page.total = data.total || 0
    summary.value = data.summary || {}
  } catch (e) {
    ElMessage.error(errText(e, '加载申请列表失败'))
  } finally {
    loading.value = false
  }
}
function searchVm() { page.page = 1; fetchVm() }
function resetVmFilters() { filters.status = ''; filters.search = ''; searchVm() }
function setStatus(s) { filters.status = s; page.page = 1; fetchVm() }

async function fetchBackupRequests() {
  loadingBackup.value = true
  try {
    const { data } = await api.get('/my-applications/backup-requests')
    backupRequests.value = data.items || []
  } catch { backupRequests.value = [] } finally { loadingBackup.value = false }
}

async function openDetail(row) {
  detail.visible = true
  detail.loading = true
  detail.app = null
  try {
    const { data } = await api.get(`/my-applications/vm/${row.id}`)
    detail.app = data
  } catch (e) {
    ElMessage.error(errText(e, '加载申请详情失败'))
  } finally {
    detail.loading = false
  }
}

async function withdrawApp(row, fromDetail = false) {
  try {
    await ElMessageBox.confirm(
      `确定撤销申请「${row.application_no}」吗？撤销后申请状态变为“已撤销”，不能再发送办事大厅。`,
      '撤销申请确认',
      { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' },
    )
  } catch { return }
  try {
    const { data } = await api.post(`/my-applications/vm/${row.id}/withdraw`)
    ElMessage.success(data.message || '申请已撤销')
    if (fromDetail) detail.app = data.application || detail.app
    await fetchVm()
  } catch (e) {
    ElMessage.error(errText(e, '撤销申请失败'))
  }
}
function resubmitApp(row) {
  detail.visible = false
  router.push({ path: '/my-applications/vm-apply', query: { edit_id: row.id } })
}
async function deleteApp(row, fromDetail = false) {
  try {
    await ElMessageBox.confirm(
      `确定删除申请「${row.application_no}」吗？删除后不可恢复。`,
      '删除申请确认',
      { type: 'warning', confirmButtonText: '确定删除', cancelButtonText: '取消' },
    )
  } catch { return }
  try {
    const { data } = await api.post(`/my-applications/vm/${row.id}/delete`)
    ElMessage.success(data.message || '申请已删除')
    if (fromDetail) detail.visible = false
    await fetchVm()
  } catch (e) {
    ElMessage.error(errText(e, '删除申请失败'))
  }
}

async function sendHall(row, fromDetail = false) {
  if (fromDetail) detail.sending = true
  try {
    const { data } = await api.post(`/my-applications/vm/${row.id}/send-hall`)
    ElMessage.success(data.message || '已发送至办事大厅')
    if (fromDetail) detail.app = data.application || detail.app
    if (data.hall_url) window.open(data.hall_url, '_blank', 'noopener')
    await fetchVm()
  } catch (e) {
    ElMessage.error(errText(e, '发送办事大厅失败'))
  } finally {
    detail.sending = false
  }
}
function openHall(url) {
  if (url) window.open(url, '_blank', 'noopener')
}
function goVm(name) {
  if (!name) return
  if (authStore.can('task_overview', 'view')) router.push({ path: '/task-overview/vm', query: { name } })
  else router.push({ path: '/task-overview/vms', query: { search: name } })
}
async function refreshAll() {
  await fetchVm()
  if (activeTab.value === 'backup') await fetchBackupRequests()
}
watch(activeTab, (tab) => {
  if (tab === 'backup') fetchBackupRequests()
})
onMounted(() => {
  fetchVm()
})
</script>

<style scoped>
.my-applications-page { max-width: 1520px; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
.page-header h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.header-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px; padding: 10px 14px 14px; }
.app-tabs :deep(.el-tabs__header) { margin-bottom: 12px; }
.summary-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.summary-chip { padding: 6px 12px; border-radius: 8px; background: #fafbfc; border: 1px solid var(--color-border); font-size: 13px; cursor: pointer; transition: all .2s; }
.summary-chip:hover { border-color: var(--color-primary); }
.summary-chip.active { border-color: var(--color-primary); box-shadow: 0 0 0 2px rgba(64, 158, 255, .12); }
.summary-chip b { margin-left: 5px; }
.c-green { color: #10b981; }
.c-orange { color: #f59e0b; }
.c-red { color: #ef4444; }
.filter-bar { display: flex; gap: 10px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.total-hint { margin-left: auto; font-size: 13px; color: var(--color-text-muted); white-space: nowrap; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }
.strong-name { font-weight: 600; color: var(--color-text); }
.sub-line { font-size: 11px; color: #909399; margin-top: 2px; line-height: 1.4; word-break: break-all; }
.sub-inline { font-size: 11px; color: #909399; margin-left: 4px; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.text-muted { color: var(--color-text-muted); font-size: 12px; }
.detail-actions { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
.step-box { background: #fafbfc; border: 1px solid var(--color-border); border-radius: 10px; padding: 14px 8px 8px; margin-bottom: 14px; }
.detail-desc { margin-bottom: 6px; }
.section-title { font-weight: 700; font-size: 14px; margin: 16px 0 10px; color: var(--color-text); }
.log-title { font-weight: 600; font-size: 13px; color: var(--color-text); }
.log-status { font-size: 11px; color: #909399; margin-left: 6px; font-weight: 400; }
.log-remark { font-size: 12px; color: #606266; margin-top: 3px; line-height: 1.6; }
.log-operator { font-size: 11px; color: #909399; margin-top: 2px; }
@media (max-width: 700px) {
  .page-header { flex-direction: column; }
  .filter-bar :deep(.el-input) { width: 100% !important; }
  .total-hint { margin-left: 0; }
}
</style>
