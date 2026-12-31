<template>
  <div class="vm-list-page">
    <div class="page-header">
      <div class="header-left">
        <el-button text @click="router.push('/task-overview')"><el-icon><ArrowLeft /></el-icon></el-button>
        <h2>我的虚拟机</h2>
        <span class="sub-tip">我认领/管理的虚拟机 · 分组、备份与安全状态</span>
      </div>
    </div>

    <div class="summary-row">
      <div class="summary-chip" :class="{ active: filter === '' }" @click="setFilter('')">
        全部 <b>{{ summary.total || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'backup' }" @click="setFilter('backup')">
        已备份 <b class="c-green">{{ summary.backed_up || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'no_backup' }" @click="setFilter('no_backup')">
        未备份 <b class="c-orange">{{ summary.not_backed_up || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'backup_requested' }" @click="setFilter('backup_requested')">
        已申请备份 <b class="c-purple">{{ summary.backup_requested || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'backup_exempted' }" @click="setFilter('backup_exempted')">
        无需备份 <b class="c-purple">{{ summary.backup_exempted || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'qax' }" @click="setFilter('qax')">
        已装椒图 <b class="c-purple">{{ summary.qax_installed || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'no_qax' }" @click="setFilter('no_qax')">
        未装椒图 <b class="c-orange">{{ summary.qax_missing || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'alerts' }" @click="setFilter('alerts')">
        有告警 <b class="c-red">{{ summary.with_alerts || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'no_alerts' }" @click="setFilter('no_alerts')">
        无告警 <b>{{ (summary.total || 0) - (summary.with_alerts || 0) }}</b>
      </div>
    </div>

    <div class="vm-layout">
      <!-- 虚拟机分组树（文件夹） -->
      <div class="folder-panel">
        <div class="folder-panel-title">
          <el-icon><FolderOpened /></el-icon>
          <span>虚拟机分组</span>
        </div>
        <el-input
          v-model="folderSearch"
          placeholder="搜索分组..."
          clearable
          size="small"
          style="margin-bottom: 8px"
          @input="filterFolderTree"
          @clear="filterFolderTree"
        />
        <el-tree
          ref="folderTreeRef"
          :data="folderTree"
          :props="{ children: 'children', label: 'label' }"
          node-key="id"
          default-expand-all
          highlight-current
          :expand-on-click-node="false"
          :filter-node-method="filterFolderNode"
          @node-click="handleFolderClick"
        >
          <template #default="{ data }">
            <span class="folder-node">
              <el-icon v-if="data.id === 'root'"><FolderOpened /></el-icon>
              <el-icon v-else><Folder /></el-icon>
              <span class="folder-label" :title="data.id">{{ data.label }}</span>
              <span class="folder-count">{{ data.count || 0 }}</span>
            </span>
          </template>
        </el-tree>
      </div>

      <!-- 虚拟机列表 -->
      <div class="table-card">
        <div class="filter-bar">
          <el-input v-model="search" placeholder="搜索虚拟机名称、IP、操作系统、文件夹..." clearable style="width: 280px"
            @keyup.enter="doSearch" @clear="doSearch">
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
          <el-button type="primary" @click="doSearch">查询</el-button>
          <el-button size="small" :icon="Setting" @click="openColumnDialog">字段筛选</el-button>
          <el-tag v-if="selectedFolder" closable type="primary" effect="plain" @close="clearFolderFilter">
            分组：{{ selectedFolder }}
          </el-tag>
          <span class="total-info">共 {{ total }} 台</span>
        </div>

        <div class="toolbar" v-if="canEdit || canDelete">
          <span class="selected-info">已选 <b>{{ selectedVMNames.length }}</b> 台</span>
          <el-button v-if="canEdit" size="small" :icon="RefreshLeft" :disabled="selectedVMNames.length === 0" @click="handleRevokeSelected">撤销认领</el-button>
          <el-button v-if="canEdit" size="small" type="danger" plain :icon="Warning" :disabled="selectedVMNames.length === 0" @click="handleCancelSelected">申请注销</el-button>
          <el-button v-if="canEdit" size="small" :icon="RefreshLeft" :disabled="selectedVMNames.length === 0" @click="handleUncancelSelected">撤销注销</el-button>
          <el-button v-if="canAssign" size="small" type="primary" :icon="UserFilled" :disabled="selectedVMNames.length === 0" @click="openAssignDialog">指派</el-button>
          <el-button v-if="canEdit" size="small" type="success" plain :icon="FolderOpened" :disabled="requestableSelectedCount === 0" @click="handleBackupRequest">申请备份</el-button>
          <el-button v-if="canEdit" size="small" :icon="RefreshLeft" :disabled="requestedSelectedCount === 0" @click="handleBackupRequestRevoke">撤销申请备份</el-button>
          <el-button v-if="canEdit" size="small" type="info" plain :icon="CircleCheck" :disabled="noNeedEligibleSelectedCount === 0" @click="handleMarkNoNeed">无需备份</el-button>
          <el-button v-if="canEdit" size="small" :icon="RefreshLeft" :disabled="pendingExemptionSelectedCount === 0" @click="handleCancelNoNeed">撤销无需备份</el-button>
          <el-button v-if="canDelete" size="small" type="danger" :icon="Delete" :disabled="deletableSelectedCount === 0" @click="handleDeleteSelected">删除已删除VM</el-button>
        </div>

        <el-table
          ref="vmTableRef"
          :data="items"
          stripe
          v-loading="loading"
          style="width: 100%"
          row-key="vm_id"
          @selection-change="onSelectionChange"
        >
          <template #empty><el-empty description="暂无符合条件的虚拟机" :image-size="60" /></template>
          <el-table-column type="selection" width="38" fixed="left" />
          <el-table-column label="虚拟机名称" min-width="170" show-overflow-tooltip>
            <template #default="{ row }">
              <div>
                <el-link type="primary" :underline="false" @click="goDetail(row.vm_name)">{{ row.vm_name }}</el-link>
                <el-tag v-if="row.source_status === 'deleted_in_vcenter'" type="danger" size="small" effect="dark" class="inline-tag">已删除</el-tag>
              </div>
              <div class="sub-text" v-if="row.vm_folder" style="margin-left:0">{{ row.vm_folder }}</div>
            </template>
          </el-table-column>
          <el-table-column v-if="isColVisible('manage_status')" label="管理状态" width="120">
            <template #default="{ row }">
              <div class="status-tags">
                <el-tag :type="claimStatusTag(row.claim_status)" size="small" effect="plain">{{ claimStatusLabel(row.claim_status) }}</el-tag>
                <el-tag v-if="row.backup_requested" type="warning" size="small" effect="dark">已申请备份</el-tag>
              </div>
            </template>
          </el-table-column>
          <el-table-column v-if="isColVisible('system_names')" prop="system_names" label="系统名称" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">{{ row.system_names || '-' }}</template>
          </el-table-column>
          <el-table-column v-if="isColVisible('roles')" prop="roles" label="角色" width="82" show-overflow-tooltip>
            <template #default="{ row }">{{ row.roles || '-' }}</template>
          </el-table-column>
          <el-table-column v-if="isColVisible('ip_address')" prop="ip_address" label="IP 地址" width="140" show-overflow-tooltip />
          <el-table-column v-if="isColVisible('mac_address')" prop="mac_address" label="MAC 地址" width="145" show-overflow-tooltip />
          <el-table-column v-if="isColVisible('power_state')" label="电源" width="66">
            <template #default="{ row }">
              <el-tag :type="row.power_state === 'poweredOn' ? 'success' : 'info'" size="small">
                {{ row.power_state === 'poweredOn' ? '开机' : '关机' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column v-if="isColVisible('os_name')" prop="os_name" label="操作系统" min-width="140" show-overflow-tooltip />
          <el-table-column v-if="isColVisible('cpu_mem')" label="CPU/内存" width="95">
            <template #default="{ row }">{{ row.cpu_count || '-' }}C / {{ row.memory_gb ? row.memory_gb + 'G' : '-' }}</template>
          </el-table-column>
          <el-table-column v-if="isColVisible('vm_folder')" prop="vm_folder" label="文件夹" min-width="160" show-overflow-tooltip />
          <el-table-column v-if="isColVisible('department_name')" prop="department_name" label="所属部门" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">{{ row.department_name || '-' }}</template>
          </el-table-column>
          <el-table-column v-if="isColVisible('provisioned_gb')" label="置备空间" width="92">
            <template #default="{ row }">{{ row.provisioned_gb != null ? row.provisioned_gb + 'G' : '-' }}</template>
          </el-table-column>
          <el-table-column v-if="isColVisible('used_gb')" label="已用空间" width="92">
            <template #default="{ row }">{{ row.used_gb != null ? row.used_gb + 'G' : '-' }}</template>
          </el-table-column>
          <el-table-column v-if="isColVisible('backup')" label="备份状态" width="175">
            <template #default="{ row }">
              <template v-if="row.backup_exemption_status === 'processed'">
                <el-tag type="info" size="small" effect="dark">无需备份</el-tag>
                <div class="sub-text" style="margin-left:0">备份管理员已撤销备份</div>
              </template>
              <template v-else>
                <template v-if="row.backup.has_backup">
                  <el-tag :type="row.backup.stale ? 'warning' : 'success'" size="small">{{ row.backup.stale ? '备份过期' : '已备份' }}</el-tag>
                  <span v-if="row.backup.last_backup_time" class="sub-text">{{ formatDate(row.backup.last_backup_time) }}</span>
                </template>
                <template v-else>
                  <el-tag type="danger" size="small">未备份</el-tag>
                </template>
                <div v-if="row.backup_exemption_status === 'pending'" class="sub-text" style="margin-left:0;color:#b45309">已标记无需备份，待处理</div>
                <div v-if="row.backup_requested" class="sub-text" style="margin-left:0">已申请备份</div>
              </template>
            </template>
          </el-table-column>
          <el-table-column v-if="isColVisible('qax')" label="椒图状态" width="140">
            <template #default="{ row }">
              <template v-if="row.qax.installed && row.qax.server">
                <el-tag :type="onlineType(row.qax.server)" size="small">{{ onlineLabel(row.qax.server) }}</el-tag>
                <div class="sub-text" style="margin-left:0">{{ row.qax.server.machine_name }}</div>
              </template>
              <el-tag v-else type="info" size="small">未安装</el-tag>
            </template>
          </el-table-column>
          <el-table-column v-if="isColVisible('alerts')" label="告警数" width="120">
            <template #default="{ row }">
              <template v-if="row.alerts.total > 0">
                <el-link type="danger" :underline="false" @click="goDetail(row.vm_name)">{{ row.alerts.total }} 条</el-link>
                <div class="sub-text" style="margin-left:0">未处置 {{ row.alerts.unhandled }} / 高危 {{ row.alerts.high }}</div>
              </template>
              <span v-else class="sub-text">0</span>
            </template>
          </el-table-column>
          <el-table-column v-if="isColVisible('remark')" prop="remark" label="备注" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">{{ row.remark || '-' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="76" fixed="right" align="center">
            <template #default="{ row }">
              <el-tooltip content="虚拟机详情" placement="top">
                <el-button link type="primary" :icon="View" size="small" @click="goDetail(row.vm_name)" />
              </el-tooltip>
            </template>
          </el-table-column>
        </el-table>
        <div class="pagination-wrap" v-if="total > 0">
          <el-pagination v-model:current-page="page" v-model:page-size="size" :total="total"
            :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
            @size-change="doSearch" @current-change="fetchList" />
        </div>
      </div>
    </div>

    <!-- 字段筛选对话框 -->
    <el-dialog v-model="columnDialogVisible" title="我的虚拟机字段筛选" width="640px">
      <div class="col-dialog-tip">勾选需要显示的字段，保存后仅对当前登录用户生效，下次进入自动按此配置显示。</div>
      <div class="col-dialog-actions">
        <el-button link type="primary" size="small" @click="selectAllColumns">全选</el-button>
        <el-button link type="primary" size="small" @click="resetColumns">恢复默认</el-button>
      </div>
      <el-checkbox-group v-model="columnTemp" class="col-checkbox-grid">
        <el-checkbox v-for="c in VM_COLUMN_DEFS" :key="c.key" :label="c.key">{{ c.label }}</el-checkbox>
      </el-checkbox-group>
      <template #footer>
        <el-button @click="columnDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="columnSaving" @click="saveColumns">保存配置</el-button>
      </template>
    </el-dialog>

    <!-- 指派对话框 -->
    <el-dialog v-model="assignVisible" title="指派虚拟机" width="620px" @closed="onAssignClosed">
      <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px"
        title="选择目标部门或人员后确认指派；至少选择部门或人员其中一项。" />
      <div class="assign-row">
        <el-tree-select
          v-model="assignDeptId"
          :data="deptTreeAll"
          :props="{ label: 'dwmc', value: 'id', children: 'children' }"
          placeholder="选择目标部门"
          clearable
          filterable
          check-strictly
          style="flex: 1"
          @change="onAssignDeptChange"
        />
        <el-select
          v-model="assignUserId"
          placeholder="搜索人员姓名"
          clearable
          filterable
          remote
          :remote-method="searchUsers"
          :loading="userSearching"
          style="width: 220px"
          @change="onAssignUserChange"
        >
          <el-option v-for="u in userOptions" :key="u.id" :label="`${u.name || u.username} - ${u.gh || ''} (${u.department_name || ''})`" :value="u.id" />
        </el-select>
      </div>
      <el-table :data="selectedVMs" stripe size="small" max-height="300" style="margin-top: 12px">
        <el-table-column prop="vm_name" label="虚拟机" min-width="180" show-overflow-tooltip />
        <el-table-column prop="ip_address" label="IP" width="140" show-overflow-tooltip />
        <el-table-column prop="vm_folder" label="文件夹" min-width="170" show-overflow-tooltip />
      </el-table>
      <div class="assign-hint">已选 {{ selectedVMs.length }} 台</div>
      <template #footer>
        <el-button @click="assignVisible = false">取消</el-button>
        <el-button type="primary" :loading="assignSubmitting" :disabled="selectedVMs.length === 0 || (!assignDeptId && !assignUserId)" @click="handleAssignSubmit">确认指派</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch, nextTick } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  ArrowLeft, View, Search, RefreshLeft, Delete, UserFilled, FolderOpened, Folder, Warning, Setting, CircleCheck,
} from '@element-plus/icons-vue'
import { useAuthStore } from '@/store/auth'
import { getMyVMs } from '@/api/task-overview'
import { assignAssets } from '@/api/assets'
import { getDepartmentTree } from '@/api/departments'
import { getUsers } from '@/api/users'
import { getPreference, savePreference } from '@/api/preferences'
import api from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(20)
const search = ref('')
const filter = ref('')
const summary = ref({})

// 字段筛选（按当前登录用户保存）
const VM_COL_PREF_KEY = 'my_vm_visible_columns'
const VM_COLUMN_DEFS = [
  { key: 'manage_status', label: '管理状态' },
  { key: 'system_names', label: '系统名称' },
  { key: 'roles', label: '角色' },
  { key: 'ip_address', label: 'IP 地址' },
  { key: 'mac_address', label: 'MAC 地址' },
  { key: 'power_state', label: '电源' },
  { key: 'os_name', label: '操作系统' },
  { key: 'cpu_mem', label: 'CPU/内存' },
  { key: 'vm_folder', label: '文件夹' },
  { key: 'department_name', label: '所属部门' },
  { key: 'provisioned_gb', label: '置备空间' },
  { key: 'used_gb', label: '已用空间' },
  { key: 'backup', label: '备份状态' },
  { key: 'qax', label: '椒图状态' },
  { key: 'alerts', label: '告警数' },
  { key: 'remark', label: '备注' },
]
const VM_DEFAULT_COLUMNS = [
  'manage_status', 'system_names', 'roles', 'ip_address', 'power_state',
  'os_name', 'cpu_mem', 'backup', 'qax', 'alerts',
]
const vmVisibleColumns = ref([...VM_DEFAULT_COLUMNS])
const columnDialogVisible = ref(false)
const columnTemp = ref([])
const columnSaving = ref(false)

function isColVisible(key) {
  return vmVisibleColumns.value.includes(key)
}
function openColumnDialog() {
  columnTemp.value = [...vmVisibleColumns.value]
  columnDialogVisible.value = true
}
function selectAllColumns() {
  columnTemp.value = VM_COLUMN_DEFS.map(c => c.key)
}
function resetColumns() {
  columnTemp.value = [...VM_DEFAULT_COLUMNS]
}
async function loadColumns() {
  try {
    const res = await getPreference(VM_COL_PREF_KEY)
    const saved = res.value
    if (Array.isArray(saved)) {
      const valid = VM_COLUMN_DEFS.map(c => c.key).filter(k => saved.includes(k))
      if (valid.length) vmVisibleColumns.value = valid
    }
  } catch { /* 使用默认列 */ }
}
async function saveColumns() {
  const chosen = VM_COLUMN_DEFS.map(c => c.key).filter(k => columnTemp.value.includes(k))
  if (!chosen.length) {
    ElMessage.warning('请至少选择一个显示字段')
    return
  }
  columnSaving.value = true
  try {
    await savePreference(VM_COL_PREF_KEY, chosen)
    vmVisibleColumns.value = chosen
    columnDialogVisible.value = false
    ElMessage.success('字段显示配置已保存')
  } catch (e) {
    showErr(e, '保存配置失败')
  } finally {
    columnSaving.value = false
  }
}

// 虚拟机分组树
const folderTree = ref([])
const folderTreeRef = ref(null)
const folderSearch = ref('')
const selectedFolder = ref('')

// 选择与操作
const vmTableRef = ref(null)
const selectedVMs = ref([])
const selectedVMNames = computed(() => selectedVMs.value.map(v => v.vm_name))
const canEdit = computed(() => authStore.can('my_vms', 'edit') || authStore.can('assets', 'edit'))
const canDelete = computed(() => authStore.can('my_vms', 'delete') || authStore.can('assets', 'delete'))
const canAssign = computed(() => canEdit.value && (authStore.isAdmin || authStore.isDeptAdmin || authStore.can('accounts', 'view')))
const deletableSelectedCount = computed(() => selectedVMs.value.filter(v => v.source_status === 'deleted_in_vcenter').length)
const requestableSelectedCount = computed(() => selectedVMs.value.filter(v => !v.backup_requested).length)
const requestedSelectedCount = computed(() => selectedVMs.value.filter(v => v.backup_requested).length)
const noNeedEligibleSelectedCount = computed(() => selectedVMs.value.filter(v => v.backup?.has_backup && !v.backup_exempted).length)
const pendingExemptionSelectedCount = computed(() => selectedVMs.value.filter(v => v.backup_exemption_status === 'pending').length)

const assignVisible = ref(false)
const assignSubmitting = ref(false)
const assignDeptId = ref(null)
const assignUserId = ref(null)
const deptTreeAll = ref([])
const userOptions = ref([])
const userSearching = ref(false)

function formatDate(val) {
  if (!val) return ''
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
function onlineLabel(srv) {
  if (srv.online_status === 1 && srv.run_status === 1) return '在线'
  if (srv.online_status === 1) return 'Agent停'
  return '离线'
}
function onlineType(srv) {
  if (srv.online_status === 1 && srv.run_status === 1) return 'success'
  if (srv.online_status === 1) return 'warning'
  return 'danger'
}
function claimStatusLabel(s) {
  if (!s || s === 'unlinked') return '未分组'
  if (s === 'auto') return '自动'
  if (s === 'manual') return '手动'
  return s
}
function claimStatusTag(s) {
  if (s === '申请注销' || s === '注销') return 'danger'
  if (s === 'auto') return 'success'
  if (s === 'manual') return ''
  return 'info'
}
function errText(e, fallback) {
  const detail = e?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}
function showErr(e, fallback) {
  const status = e?.response?.status
  if (status && status >= 500) return
  ElMessage.error(errText(e, fallback))
}

function setFilter(f) {
  filter.value = f
  page.value = 1
  fetchList()
}
function doSearch() {
  page.value = 1
  fetchList()
}

function sortFolderTree(nodes) {
  nodes.sort((a, b) => a.label.localeCompare(b.label, 'zh'))
  nodes.forEach(n => { if (n.children?.length) sortFolderTree(n.children) })
}
function buildFolderTree(folders, totalCount) {
  const root = { id: 'root', label: '全部虚拟机', count: totalCount || 0, children: [] }
  const map = { root }
  const sorted = [...(folders || [])]
    .filter(f => f && f.path)
    .sort((a, b) => {
      const la = a.path.split('/').filter(Boolean).length
      const lb = b.path.split('/').filter(Boolean).length
      if (la !== lb) return la - lb
      return String(a.path).localeCompare(String(b.path), 'zh')
    })
  for (const f of sorted) {
    const path = String(f.path).trim()
    if (!path) continue
    const parts = path.split('/').filter(Boolean)
    const parentPath = parts.slice(0, -1).join('/')
    const parent = parentPath ? (map[parentPath] || root) : root
    let node = map[path]
    if (!node) {
      node = { id: path, label: parts[parts.length - 1] || path, count: f.count || 0, children: [] }
      map[path] = node
      parent.children.push(node)
    } else {
      node.count = f.count || 0
    }
  }
  sortFolderTree(root.children)
  return [root]
}
function filterFolderNode(value, data) {
  if (!value) return true
  return String(data.label || '').toLowerCase().includes(String(value).toLowerCase())
}
function filterFolderTree() {
  folderTreeRef.value?.filter(folderSearch.value)
}
function handleFolderClick(data) {
  selectedFolder.value = data.id === 'root' ? '' : data.id
  page.value = 1
  clearSelection()
  fetchList()
  nextTick(() => folderTreeRef.value?.setCurrentKey(data.id))
}
function clearFolderFilter() {
  selectedFolder.value = ''
  page.value = 1
  clearSelection()
  fetchList()
  nextTick(() => folderTreeRef.value?.setCurrentKey('root'))
}

function onSelectionChange(rows) {
  selectedVMs.value = rows
}
function clearSelection() {
  vmTableRef.value?.clearSelection()
  selectedVMs.value = []
}
async function afterAction() {
  await fetchList()
  clearSelection()
}

async function fetchList() {
  loading.value = true
  // 列表刷新/筛选/翻页后清除旧选择，避免对不可见的旧行执行操作
  vmTableRef.value?.clearSelection()
  selectedVMs.value = []
  try {
    const res = await getMyVMs({
      page: page.value, size: size.value, search: search.value, filter: filter.value,
      vm_folder: selectedFolder.value || '',
    })
    items.value = res.items || []
    total.value = res.total || 0
    summary.value = res.summary || {}
    folderTree.value = buildFolderTree(res.folders || [], res.summary?.total || 0)
    nextTick(() => {
      folderTreeRef.value?.setCurrentKey(selectedFolder.value || 'root')
      folderTreeRef.value?.filter(folderSearch.value)
    })
  } catch (e) {
    showErr(e, '加载我的虚拟机失败')
  } finally {
    loading.value = false
  }
}

function ensureSelected() {
  if (!selectedVMs.value.length) {
    ElMessage.warning('请先选择虚拟机')
    return false
  }
  return true
}

async function handleRevokeSelected() {
  if (!ensureSelected()) return
  try {
    await ElMessageBox.confirm(
      `确定撤销选中 ${selectedVMs.value.length} 台虚拟机的认领？撤销后将清空虚拟机负责人并恢复为未认领状态。`,
      '撤销认领确认',
      { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' },
    )
  } catch { return }
  try {
    const vmIds = selectedVMs.value.map(v => v.vm_id)
    const res = await api.post('/assets/revoke', { vm_ids: vmIds })
    ElMessage.success(res.data?.message || '已撤销认领')
    await afterAction()
  } catch (e) { showErr(e, '撤销认领失败') }
}

async function handleCancelSelected() {
  if (!ensureSelected()) return
  try {
    await ElMessageBox.confirm(`确定对选中的 ${selectedVMs.value.length} 台虚拟机申请注销吗？`, '申请注销确认', {
      type: 'warning', confirmButtonText: '确定申请', cancelButtonText: '取消',
    })
  } catch { return }
  try {
    const ids = selectedVMs.value.map(v => v.vm_id)
    const res = await api.post('/assets/batch-cancel', { ids, type: 'vm' })
    ElMessage.success(res.data?.message || '已申请注销')
    await afterAction()
  } catch (e) { showErr(e, '申请注销失败') }
}

async function handleUncancelSelected() {
  if (!ensureSelected()) return
  try {
    const ids = selectedVMs.value.map(v => v.vm_id)
    const res = await api.post('/assets/batch-uncancel', { ids, type: 'vm' })
    ElMessage.success(res.data?.message || '已撤销注销')
    await afterAction()
  } catch (e) { showErr(e, '撤销注销失败') }
}

async function handleBackupRequest() {
  const targets = selectedVMs.value.filter(v => !v.backup_requested)
  if (!targets.length) {
    ElMessage.warning('所选虚拟机均已申请备份')
    return
  }
  const names = targets.slice(0, 6).map(v => v.vm_name).join('、')
  const more = targets.length > 6 ? ` 等 ${targets.length} 台` : ''
  try {
    await ElMessageBox.confirm(
      `确定为「${names}」${more}申请备份吗？`,
      '申请备份确认',
      { type: 'warning', confirmButtonText: '确定申请', cancelButtonText: '取消' },
    )
  } catch { return }
  try {
    const res = await api.post('/assets/backup-request', { vm_ids: targets.map(v => v.vm_id) })
    ElMessage.success(res.data?.message || '已申请备份')
    await afterAction()
  } catch (e) { showErr(e, '申请备份失败') }
}

async function handleBackupRequestRevoke() {
  const targets = selectedVMs.value.filter(v => v.backup_requested)
  if (!targets.length) {
    ElMessage.warning('所选虚拟机未申请备份')
    return
  }
  const names = targets.slice(0, 6).map(v => v.vm_name).join('、')
  const more = targets.length > 6 ? ` 等 ${targets.length} 台` : ''
  try {
    await ElMessageBox.confirm(`确定撤销「${names}」${more}的备份申请吗？`, '撤销申请备份确认', {
      type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消',
    })
  } catch { return }
  try {
    const res = await api.post('/assets/backup-request/revoke', { vm_ids: targets.map(v => v.vm_id) })
    ElMessage.success(res.data?.message || '已撤销申请备份')
    await afterAction()
  } catch (e) { showErr(e, '撤销申请备份失败') }
}

async function handleMarkNoNeed() {
  const targets = selectedVMs.value.filter(v => v.backup?.has_backup && !v.backup_exempted)
  if (!targets.length) {
    ElMessage.warning('请选择已经备份且尚未标记无需备份的虚拟机')
    return
  }
  const names = targets.slice(0, 6).map(v => v.vm_name).join('、')
  const more = targets.length > 6 ? ` 等 ${targets.length} 台` : ''
  try {
    await ElMessageBox.confirm(
      `确定将「${names}」${more}标记为无需备份吗？标记后备份管理员将在「备份运维」中看到并及时处理、撤销备份。`,
      '无需备份确认',
      { type: 'warning', confirmButtonText: '确定标记', cancelButtonText: '取消' },
    )
  } catch { return }
  try {
    const res = await api.post('/assets/backup-exemption', { vm_ids: targets.map(v => v.vm_id) })
    ElMessage.success(res.data?.message || '已标记无需备份')
    await afterAction()
  } catch (e) { showErr(e, '标记无需备份失败') }
}

async function handleCancelNoNeed() {
  const targets = selectedVMs.value.filter(v => v.backup_exemption_status === 'pending')
  if (!targets.length) {
    ElMessage.warning('所选虚拟机没有待处理的无需备份标记')
    return
  }
  const names = targets.slice(0, 6).map(v => v.vm_name).join('、')
  const more = targets.length > 6 ? ` 等 ${targets.length} 台` : ''
  try {
    await ElMessageBox.confirm(`确定撤销「${names}」${more}的无需备份标记吗？`, '撤销无需备份确认', {
      type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消',
    })
  } catch { return }
  try {
    const res = await api.post('/assets/backup-exemption/revoke', { vm_ids: targets.map(v => v.vm_id) })
    ElMessage.success(res.data?.message || '已撤销无需备份标记')
    await afterAction()
  } catch (e) { showErr(e, '撤销无需备份失败') }
}

async function handleDeleteSelected() {
  const ids = selectedVMs.value.filter(v => v.source_status === 'deleted_in_vcenter').map(v => v.vm_id)
  if (!ids.length) {
    ElMessage.warning('请选择已从 vCenter 删除的虚拟机')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确定永久删除选中的 ${ids.length} 台“已删除”虚拟机记录吗？其部门、管理员等管理信息也将一并删除，且无法恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '确定删除', cancelButtonText: '取消' },
    )
  } catch { return }
  try {
    const res = await api.post('/assets/batch-delete', { ids })
    ElMessage.success(res.data?.message || '删除成功')
    await afterAction()
  } catch (e) { showErr(e, '删除失败') }
}

function openAssignDialog() {
  if (!ensureSelected()) return
  assignDeptId.value = null
  assignUserId.value = null
  userOptions.value = []
  assignVisible.value = true
  getDepartmentTree(true).then(t => { deptTreeAll.value = t }).catch(() => { deptTreeAll.value = [] })
}
function onAssignClosed() {
  assignDeptId.value = null
  assignUserId.value = null
  userOptions.value = []
}
async function searchUsers(query) {
  if (!query || query.length < 1) {
    if (assignDeptId.value) {
      userSearching.value = true
      try {
        const res = await getUsers({ department_id: assignDeptId.value, size: 50 })
        userOptions.value = res.items || []
      } catch { userOptions.value = [] } finally { userSearching.value = false }
    } else {
      userOptions.value = []
    }
    return
  }
  userSearching.value = true
  try {
    const params = { search: query, size: 20 }
    if (assignDeptId.value) params.department_id = assignDeptId.value
    const res = await getUsers(params)
    userOptions.value = res.items || []
  } catch { userOptions.value = [] } finally { userSearching.value = false }
}
function onAssignDeptChange(deptId) {
  if (deptId) {
    userOptions.value = []
    assignUserId.value = null
    searchUsers('')
  }
}
function onAssignUserChange(userId) {
  if (userId) {
    const u = userOptions.value.find(x => x.id === userId)
    if (u && u.department_id && !assignDeptId.value) assignDeptId.value = u.department_id
  }
}
async function handleAssignSubmit() {
  if (!selectedVMs.value.length) return
  assignSubmitting.value = true
  try {
    const res = await assignAssets({
      vm_ids: selectedVMs.value.map(v => v.vm_id),
      department_id: assignDeptId.value || null,
      user_id: assignUserId.value || null,
    })
    ElMessage.success(res.message || '指派成功')
    assignVisible.value = false
    await afterAction()
  } catch (e) {
    showErr(e, '指派失败')
  } finally {
    assignSubmitting.value = false
  }
}

function goDetail(name) {
  router.push({ path: '/task-overview/vm', query: { name } })
}

watch(() => route.query.filter, (v) => {
  if (v !== undefined && v !== filter.value) {
    filter.value = v || ''
    page.value = 1
    fetchList()
  }
})

onMounted(() => {
  if (route.query.filter) filter.value = route.query.filter
  loadColumns()
  fetchList()
})
</script>

<style scoped>
.vm-list-page { width: 100%; max-width: none; box-sizing: border-box; }
.page-header { margin-bottom: 12px; }
.header-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.header-left h2 { margin: 0; font-size: 20px; font-weight: 600; }
.sub-tip { font-size: 12px; color: #909399; margin-left: 6px; }
.summary-row { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
.summary-chip { padding: 8px 14px; border-radius: 8px; background: var(--color-bg-card); border: 1px solid var(--color-border); font-size: 13px; cursor: pointer; transition: all .2s; }
.summary-chip:hover { border-color: var(--color-primary); }
.summary-chip.active { border-color: var(--color-primary); box-shadow: 0 0 0 2px rgba(64,158,255,.15); }
.summary-chip b { margin-left: 6px; font-size: 15px; }
.c-green { color: #10b981; }
.c-orange { color: #f59e0b; }
.c-purple { color: #8b5cf6; }
.c-red { color: #ef4444; }

.vm-layout { display: flex; gap: 12px; align-items: flex-start; width: 100%; }
.folder-panel {
  width: 248px; flex: 0 0 248px; border: 1px solid var(--color-border); border-radius: 10px;
  padding: 10px; background: var(--color-bg-card); overflow: auto; max-height: calc(100vh - 280px);
}
.folder-panel-title { display: flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; margin-bottom: 8px; color: var(--color-text); }
.folder-panel :deep(.el-tree-node__content) { height: 28px; }
.folder-node { display: flex; align-items: center; gap: 4px; flex: 1; min-width: 0; font-size: 12px; }
.folder-label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.folder-count { font-size: 11px; color: #909399; background: #f4f4f5; border-radius: 8px; padding: 0 5px; line-height: 16px; }

.table-card { flex: 1 1 auto; width: 100%; min-width: 0; background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 14px; overflow: hidden; box-sizing: border-box; }
.table-card :deep(.el-table) { width: 100% !important; }
.filter-bar { display: flex; gap: 10px; align-items: center; margin-bottom: 10px; flex-wrap: wrap; }
.total-info { font-size: 12px; color: #909399; }
.toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 8px 10px; margin-bottom: 10px; border: 1px dashed var(--color-border); border-radius: 8px; background: #fafbfc; }
.toolbar .el-button { margin-left: 0; }
.selected-info { font-size: 12px; color: #606266; margin-right: 4px; white-space: nowrap; }
.sub-text { font-size: 11px; color: #909399; margin-left: 6px; }
.inline-tag { margin-left: 6px; }
.status-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }
.assign-row { display: flex; gap: 10px; flex-wrap: wrap; }
.assign-hint { margin-top: 8px; font-size: 12px; color: #909399; }
.col-dialog-tip { font-size: 12px; color: #909399; margin-bottom: 8px; line-height: 1.5; }
.col-dialog-actions { margin-bottom: 10px; }
.col-checkbox-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 12px; }
.col-checkbox-grid :deep(.el-checkbox) { margin-right: 0; }

@media (max-width: 1200px) {
  .folder-panel { width: 220px; flex-basis: 220px; }
}
@media (max-width: 960px) {
  .vm-layout { flex-direction: column; }
  .folder-panel { width: 100%; flex-basis: auto; max-height: 220px; }
  .table-card { width: 100%; padding: 10px; }
  .filter-bar :deep(.el-input) { width: 100% !important; }
  .assign-row :deep(.el-select), .assign-row :deep(.el-tree-select) { width: 100% !important; }
  .col-checkbox-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .col-checkbox-grid { grid-template-columns: 1fr; }
}
</style>
