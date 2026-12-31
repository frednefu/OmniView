<template>
  <div class="vm-ops-page">
    <div class="page-header">
      <div>
        <h2>虚拟机运维</h2>
        <p class="page-desc">查看用户提交的虚拟机申请与办事流程进度；人工创建虚拟机后在此分配给申请人并完成认领</p>
      </div>
      <div class="header-actions">
        <el-button :icon="Refresh" :loading="loading" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <div class="summary-row">
      <div class="summary-card" @click="setStatus('')">
        <div class="summary-icon all"><el-icon :size="18"><Tickets /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.total || 0 }}</div>
          <div class="summary-label">全部虚拟机申请</div>
        </div>
      </div>
      <div class="summary-card warning" @click="setStatus('submitted')">
        <div class="summary-icon warning"><el-icon :size="18"><Clock /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.submitted || 0 }}</div>
          <div class="summary-label">待发送 / 创建办事流程</div>
        </div>
      </div>
      <div class="summary-card" @click="setStatus('approving')">
        <div class="summary-icon all"><el-icon :size="18"><View /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ (summary.hall_created || 0) + (summary.approving || 0) }}</div>
          <div class="summary-label">办事流程处理中</div>
        </div>
      </div>
      <div class="summary-card warning" @click="setStatus('approved')">
        <div class="summary-icon warning"><el-icon :size="18"><Monitor /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.pending_assign || 0 }}</div>
          <div class="summary-label">待分配虚拟机</div>
        </div>
      </div>
      <div class="summary-card success" @click="setStatus('completed')">
        <div class="summary-icon success"><el-icon :size="18"><CircleCheck /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.completed || 0 }}</div>
          <div class="summary-label">已办结并认领</div>
        </div>
      </div>
      <div class="summary-card danger" @click="setStatus('rejected')">
        <div class="summary-icon danger"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.rejected || 0 }}</div>
          <div class="summary-label">已驳回</div>
        </div>
      </div>
    </div>

    <div class="table-card">
      <div class="filter-bar">
        <el-input v-model="filters.search" placeholder="搜索申请编号 / 申请人 / 部门 / 业务系统 / 虚拟机" clearable style="width: 340px" @keyup.enter="search" @clear="search">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="filters.status" placeholder="流程状态" clearable style="width: 170px" @change="search">
          <el-option label="全部状态" value="" />
          <el-option v-for="(label, key) in STATUS_MAP" :key="key" :label="label" :value="key" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetFilters">重置</el-button>
        <span class="total-hint">共 {{ page.total }} 条申请</span>
      </div>

      <el-table :data="page.items" stripe v-loading="loading" style="width: 100%" row-key="id">
        <template #empty><el-empty description="暂无虚拟机申请" :image-size="70" /></template>
        <el-table-column label="申请编号 / 时间" width="190">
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
        <el-table-column label="业务系统 / 用途" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="strong-name">{{ row.system_name || '-' }}<el-tag v-if="row.system_newly_created" size="small" type="warning" effect="plain" style="margin-left: 4px">新增</el-tag></div>
            <div class="sub-line">{{ row.purpose || '-' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="供应链单位 / 联系人" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <div>{{ row.vendor_name || '-' }}</div>
            <div class="sub-line">{{ row.vendor_contact || '-' }}<span v-if="row.vendor_phone"> {{ row.vendor_phone }}</span></div>
          </template>
        </el-table-column>
        <el-table-column label="虚拟机配置" min-width="180">
          <template #default="{ row }">
            <div>{{ row.cpu_cores }} 核 / {{ row.memory_gb }} GB / {{ row.os_name }}</div>
            <div class="sub-line">{{ storageText(row.storage) }} · {{ row.vm_role }}</div>
          </template>
        </el-table-column>
        <el-table-column label="流程状态" width="160">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small" :effect="row.status === 'completed' ? 'dark' : 'plain'">{{ row.status_label }}</el-tag>
            <div v-if="row.status_note" class="sub-line ellipsis" :title="row.status_note">{{ row.status_note }}</div>
          </template>
        </el-table-column>
        <el-table-column label="分配虚拟机" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <template v-if="row.vm_name">
              <div class="strong-name">{{ row.vm_name }}</div>
              <div class="sub-line">{{ row.assigned_by_name || '-' }} · {{ formatTs(row.assigned_at) }}</div>
            </template>
            <span v-else class="text-muted">未分配</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="210" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" :icon="View" @click="openDetail(row)">详情</el-button>
            <el-button v-if="!['completed', 'withdrawn'].includes(row.status)" link type="warning" size="small" :icon="Edit" @click="openStatusDialog(row)">更新进度</el-button>
            <el-button v-if="!['rejected', 'completed', 'withdrawn'].includes(row.status)" link type="success" size="small" :icon="Monitor" @click="openAssignDialog(row)">分配虚拟机</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-wrap" v-if="page.total > 0">
        <el-pagination v-model:current-page="page.page" v-model:page-size="page.size" :total="page.total"
          :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
          @size-change="search" @current-change="fetchList" />
      </div>
    </div>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detail.visible" :title="detail.app ? `虚拟机申请详情 - ${detail.app.application_no}` : '虚拟机申请详情'" size="74%" destroy-on-close>
      <div v-loading="detail.loading">
        <template v-if="detail.app">
          <div class="detail-actions">
            <el-button v-if="!['completed', 'withdrawn'].includes(detail.app.status)" type="warning" :icon="Edit" @click="openStatusDialog(detail.app)">更新流程进度</el-button>
            <el-button v-if="!['rejected', 'completed', 'withdrawn'].includes(detail.app.status)" type="success" :icon="Monitor" @click="openAssignDialog(detail.app)">分配虚拟机并办结</el-button>
          </div>
          <el-descriptions :column="2" border size="small" class="detail-desc">
            <el-descriptions-item label="申请编号">{{ detail.app.application_no }}</el-descriptions-item>
            <el-descriptions-item label="当前状态"><el-tag :type="statusTag(detail.app.status)" size="small">{{ detail.app.status_label }}</el-tag></el-descriptions-item>
            <el-descriptions-item label="申请人">{{ detail.app.applicant_name }}（{{ detail.app.applicant_gh || '-' }}） {{ detail.app.applicant_phone || '' }}</el-descriptions-item>
            <el-descriptions-item label="所属部门">{{ detail.app.applicant_dept_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="虚拟机用途" :span="2">{{ detail.app.purpose || '-' }}</el-descriptions-item>
            <el-descriptions-item label="业务系统">{{ detail.app.system_name || '-' }}（{{ detail.app.system_snapshot?.dept_name || '-' }}）</el-descriptions-item>
            <el-descriptions-item label="系统管理员">{{ detail.app.system_snapshot?.manager_name || '-' }} {{ detail.app.system_snapshot?.manager_gh || '' }}</el-descriptions-item>
            <el-descriptions-item label="供应链单位">{{ detail.app.vendor_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="供应链联系人">{{ detail.app.vendor_contact || '-' }} {{ detail.app.vendor_phone || '' }}<span v-if="detail.app.supply_chain_snapshot?.filer_name" class="sub-inline">填报人：{{ detail.app.supply_chain_snapshot.filer_name }}</span></el-descriptions-item>
            <el-descriptions-item label="虚拟机角色">{{ detail.app.vm_role || '-' }}</el-descriptions-item>
            <el-descriptions-item label="CPU / 内存">{{ detail.app.cpu_cores }} 核 / {{ detail.app.memory_gb }} GB</el-descriptions-item>
            <el-descriptions-item label="操作系统">{{ detail.app.os_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="存储配置" :span="2">
              <div v-for="(d, i) in (detail.app.storage || [])" :key="i">{{ d.mount_point }}：{{ d.capacity_gb }} GB</div>
            </el-descriptions-item>
            <el-descriptions-item label="已分配虚拟机" :span="2">
              <template v-if="detail.app.vm_name">
                <b>{{ detail.app.vm_name }}</b>
                <span class="sub-inline">分配人：{{ detail.app.assigned_by_name || '-' }} · {{ formatTs(detail.app.assigned_at) }} · 已认领</span>
              </template>
              <span v-else class="text-muted">尚未分配虚拟机</span>
            </el-descriptions-item>
            <el-descriptions-item label="办事大厅入口" :span="2">{{ detail.app.hall_url || '-' }}</el-descriptions-item>
          </el-descriptions>
          <div class="section-title">流程记录</div>
          <el-timeline v-if="detail.app.logs && detail.app.logs.length">
            <el-timeline-item v-for="log in detail.app.logs" :key="log.id" :timestamp="formatTs(log.created_at)" placement="top" :type="log.status === 'rejected' ? 'danger' : log.status === 'completed' ? 'success' : 'primary'">
              <div class="log-title">{{ log.action || log.status_label }}</div>
              <div class="log-remark">{{ log.remark || '-' }}</div>
              <div class="log-operator">操作人：{{ log.operator_name || '系统' }}</div>
            </el-timeline-item>
          </el-timeline>
          <div v-else class="text-muted">暂无流程记录</div>
        </template>
      </div>
    </el-drawer>

    <!-- 更新流程状态 -->
    <el-dialog v-model="statusDlg.visible" :title="`更新流程进度 - ${statusDlg.app?.application_no || ''}`" width="520px" destroy-on-close>
      <el-form label-width="110px">
        <el-form-item label="当前状态">
          <el-tag :type="statusTag(statusDlg.app?.status)" size="small">{{ statusDlg.app?.status_label }}</el-tag>
        </el-form-item>
        <el-form-item label="更新为" required>
          <el-select v-model="statusDlg.status" placeholder="请选择下一流程状态" style="width: 100%">
            <el-option v-for="s in statusOptions" :key="s" :label="STATUS_MAP[s]" :value="s" />
          </el-select>
          <div class="field-tip">办事大厅创建流程、审批中、审批通过、驳回等状态由虚拟机管理员根据实际办理进度更新。</div>
        </el-form-item>
        <el-form-item label="审批/进度说明">
          <el-input v-model="statusDlg.remark" type="textarea" :rows="3" maxlength="1000" show-word-limit placeholder="选填，例如：办事大厅已受理 / 审批意见等" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="statusDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="statusDlg.saving" :disabled="!statusDlg.status" @click="submitStatus">保存进度</el-button>
      </template>
    </el-dialog>

    <!-- 分配虚拟机 -->
    <el-dialog v-model="assignDlg.visible" :title="`分配虚拟机 - ${assignDlg.app?.application_no || ''}`" width="860px" destroy-on-close>
      <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px"
        :title="`申请人：${assignDlg.app?.applicant_name || '-'}（${assignDlg.app?.applicant_dept_name || '-'}）。请在下方选择人工创建好的虚拟机，分配后将自动把该虚拟机负责人设为申请人并完成认领，同时办结本次申请。`" />
      <div class="filter-bar">
        <el-input v-model="assignDlg.search" placeholder="搜索虚拟机名称 / IP / 操作系统 / 文件夹 / 当前负责人" clearable style="width: 320px" @keyup.enter="searchAssignVms" @clear="searchAssignVms">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button type="primary" @click="searchAssignVms">查询</el-button>
        <span class="total-hint">共 {{ assignDlg.total }} 台</span>
      </div>
      <el-table :data="assignDlg.items" stripe v-loading="assignDlg.loading" highlight-current-row style="width: 100%"
        max-height="380" @current-change="onSelectAssignVm">
        <el-table-column width="48" align="center">
          <template #default="{ row }">
            <el-radio v-model="assignDlg.selectedId" :label="row.vm_id" @change="assignDlg.selectedVm = row"><span></span></el-radio>
          </template>
        </el-table-column>
        <el-table-column label="虚拟机" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="strong-name">{{ row.vm_name }}</div>
            <div class="sub-line">{{ row.ip_address || '-' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="电源" width="70">
          <template #default="{ row }">
            <el-tag :type="row.power_state === 'poweredOn' ? 'success' : 'info'" size="small">{{ row.power_state === 'poweredOn' ? '开机' : '关机' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="os_name" label="操作系统" min-width="150" show-overflow-tooltip />
        <el-table-column prop="vm_folder" label="文件夹" min-width="180" show-overflow-tooltip />
        <el-table-column label="当前归属" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <div>{{ row.owner_name || '未认领' }}</div>
            <div class="sub-line">{{ row.department_name || '-' }}</div>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-wrap" v-if="assignDlg.total > assignDlg.size">
        <el-pagination small background layout="total, prev, pager, next" :total="assignDlg.total" :page-size="assignDlg.size"
          v-model:current-page="assignDlg.page" @current-change="fetchAssignVms" />
      </div>
      <el-alert v-if="assignDlg.selectedVm && assignDlg.selectedVm.owner_name && assignDlg.selectedVm.owner_user_id !== assignDlg.app?.applicant_id"
        type="warning" :closable="false" show-icon style="margin-top: 10px"
        :title="`注意：虚拟机「${assignDlg.selectedVm.vm_name}」当前归属 ${assignDlg.selectedVm.owner_name}，分配后将转移给申请人 ${assignDlg.app?.applicant_name}。`" />
      <template #footer>
        <el-button @click="assignDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="assignDlg.saving" :disabled="!assignDlg.selectedId" @click="submitAssign">确认分配并办结</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Search, View, Edit, Monitor, Tickets, Clock, CircleCheck, Warning } from '@element-plus/icons-vue'
import api from '@/api'

const STATUS_MAP = {
  submitted: '发起申请',
  hall_created: '办事大厅创建流程',
  approving: '审批中',
  approved: '审批通过',
  completed: '已办结',
  rejected: '已驳回',
  withdrawn: '已撤销',
}
const STATUS_ORDER = ['submitted', 'hall_created', 'approving', 'approved', 'completed']
const loading = ref(false)
const filters = reactive({ status: '', search: '' })
const page = reactive({ items: [], total: 0, page: 1, size: 20 })
const summary = ref({})
const detail = reactive({ visible: false, loading: false, app: null })
const statusDlg = reactive({ visible: false, app: null, status: '', remark: '', saving: false })
const assignDlg = reactive({
  visible: false, app: null, items: [], total: 0, page: 1, size: 10, search: '',
  loading: false, saving: false, selectedId: null, selectedVm: null,
})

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
function storageText(storage) {
  if (!storage || !storage.length) return '-'
  return storage.map(d => `${d.mount_point} ${d.capacity_gb}G`).join('、')
}
function errText(e, fallback) {
  const detail = e?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}

async function fetchList() {
  loading.value = true
  try {
    const { data } = await api.get('/ops/vm/applications', {
      params: { page: page.page, size: page.size, status: filters.status || '', search: filters.search || '' },
    })
    page.items = data.items || []
    page.total = data.total || 0
    summary.value = data.summary || {}
  } catch (e) {
    ElMessage.error(errText(e, '加载虚拟机申请失败'))
  } finally {
    loading.value = false
  }
}
function search() { page.page = 1; fetchList() }
function resetFilters() { filters.status = ''; filters.search = ''; search() }
function setStatus(s) { filters.status = s; page.page = 1; fetchList() }
async function refreshAll() { await fetchList() }

async function openDetail(row) {
  detail.visible = true
  detail.loading = true
  detail.app = null
  try {
    const { data } = await api.get(`/ops/vm/applications/${row.id}`)
    detail.app = data
  } catch (e) {
    ElMessage.error(errText(e, '加载申请详情失败'))
  } finally {
    detail.loading = false
  }
}

const statusOptions = computed(() => {
  const app = statusDlg.app
  if (!app) return []
  const current = app.status || 'submitted'
  if (current === 'completed' || current === 'withdrawn') return []
  if (current === 'rejected') return ['approving', 'approved']
  const idx = STATUS_ORDER.indexOf(current)
  const opts = STATUS_ORDER.slice(idx + 1).filter(s => s !== 'completed' || app.vm_name)
  opts.push('rejected')
  return opts
})
function openStatusDialog(row) {
  statusDlg.app = row
  statusDlg.status = statusOptions.value[0] || ''
  statusDlg.remark = ''
  statusDlg.visible = true
}
async function submitStatus() {
  if (!statusDlg.app || !statusDlg.status) return
  statusDlg.saving = true
  try {
    const { data } = await api.put(`/ops/vm/applications/${statusDlg.app.id}/status`, {
      status: statusDlg.status, remark: statusDlg.remark,
    })
    ElMessage.success(data.message || '流程状态已更新')
    statusDlg.visible = false
    if (detail.visible && detail.app?.id === statusDlg.app.id) detail.app = data.application
    await fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '更新流程状态失败'))
  } finally {
    statusDlg.saving = false
  }
}

function openAssignDialog(row) {
  assignDlg.app = row
  assignDlg.items = []
  assignDlg.total = 0
  assignDlg.page = 1
  assignDlg.search = ''
  assignDlg.selectedId = null
  assignDlg.selectedVm = null
  assignDlg.visible = true
  fetchAssignVms()
}
function searchAssignVms() { assignDlg.page = 1; fetchAssignVms() }
async function fetchAssignVms() {
  assignDlg.loading = true
  try {
    const { data } = await api.get('/ops/vm/vms', {
      params: { page: assignDlg.page, size: assignDlg.size, search: assignDlg.search || '' },
    })
    assignDlg.items = data.items || []
    assignDlg.total = data.total || 0
  } catch (e) {
    ElMessage.error(errText(e, '加载虚拟机列表失败'))
  } finally {
    assignDlg.loading = false
  }
}
function onSelectAssignVm(row) {
  if (!row) return
  assignDlg.selectedId = row.vm_id
  assignDlg.selectedVm = row
}
async function submitAssign() {
  if (!assignDlg.app || !assignDlg.selectedId) return
  assignDlg.saving = true
  try {
    const { data } = await api.post(`/ops/vm/applications/${assignDlg.app.id}/assign-vm`, {
      vm_id: assignDlg.selectedId,
    })
    ElMessage.success(data.message || '虚拟机已分配并办结')
    assignDlg.visible = false
    if (detail.visible && detail.app?.id === assignDlg.app.id) detail.app = data.application
    await fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '分配虚拟机失败'))
  } finally {
    assignDlg.saving = false
  }
}

onMounted(fetchList)
</script>

<style scoped>
.vm-ops-page { max-width: 1560px; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
.page-header h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.summary-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; margin-bottom: 14px; }
.summary-card { display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer; background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; transition: all .2s; min-width: 0; }
.summary-card:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(15, 23, 42, .06); border-color: var(--color-primary); }
.summary-card.danger { border-color: rgba(239, 68, 68, .2); }
.summary-card.warning { border-color: rgba(245, 158, 11, .25); }
.summary-card.success { border-color: rgba(16, 185, 129, .2); }
.summary-icon { width: 32px; height: 32px; border-radius: 9px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.summary-icon.all { background: rgba(99, 102, 241, .12); color: #6366f1; }
.summary-icon.danger { background: rgba(239, 68, 68, .12); color: #ef4444; }
.summary-icon.warning { background: rgba(245, 158, 11, .14); color: #d97706; }
.summary-icon.success { background: rgba(16, 185, 129, .12); color: #059669; }
.summary-info { min-width: 0; }
.summary-value { font-size: 18px; font-weight: 800; line-height: 1.15; color: var(--color-text); }
.summary-label { font-size: 11px; color: var(--color-text-secondary); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px; padding: 10px 14px 14px; }
.filter-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.total-hint { margin-left: auto; font-size: 13px; color: var(--color-text-muted); white-space: nowrap; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }
.strong-name { font-weight: 600; color: var(--color-text); }
.sub-line { font-size: 11px; color: #909399; margin-top: 2px; line-height: 1.4; word-break: break-all; }
.sub-inline { font-size: 11px; color: #909399; margin-left: 4px; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.text-muted { color: var(--color-text-muted); font-size: 12px; }
.detail-actions { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
.detail-desc { margin-bottom: 6px; }
.section-title { font-weight: 700; font-size: 14px; margin: 16px 0 10px; color: var(--color-text); }
.log-title { font-weight: 600; font-size: 13px; color: var(--color-text); }
.log-remark { font-size: 12px; color: #606266; margin-top: 3px; line-height: 1.6; }
.log-operator { font-size: 11px; color: #909399; margin-top: 2px; }
.field-tip { font-size: 12px; color: #909399; margin-top: 4px; line-height: 1.5; }
@media (max-width: 700px) {
  .page-header { flex-direction: column; }
  .filter-bar :deep(.el-input), .filter-bar :deep(.el-select) { width: 100% !important; }
  .total-hint { margin-left: 0; }
}
</style>
