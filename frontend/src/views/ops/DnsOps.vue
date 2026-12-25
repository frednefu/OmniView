<template>
  <div class="dns-ops-page">
    <div class="page-header">
      <div>
        <h2>DNS 系统运维</h2>
        <p class="page-desc">域名清单 · 所属单位 · 管理员 · 填报状态（默认优先展示申请注销等待处理数据）</p>
      </div>
      <div class="header-actions">
        <el-button :icon="Refresh" :loading="loading" @click="fetchList">刷新</el-button>
      </div>
    </div>

    <!-- 填报状态汇总（点击可快速筛选） -->
    <div class="summary-row">
      <div class="summary-card" :class="{ active: statusFilter === '' }" @click="setStatus('')">
        <div class="summary-icon all"><el-icon :size="20"><Link /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.total || 0 }}</div>
          <div class="summary-label">全部域名</div>
        </div>
      </div>
      <div class="summary-card pending" :class="{ active: statusFilter === '申请注销' }" @click="setStatus('申请注销')">
        <div class="summary-icon danger"><el-icon :size="20"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.pending || 0 }}</div>
          <div class="summary-label">待处理 · 申请注销</div>
        </div>
      </div>
      <div class="summary-card" :class="{ active: statusFilter === 'unfinished' }" @click="setStatus('unfinished')">
        <div class="summary-icon warning"><el-icon :size="20"><QuestionFilled /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.unfinished || 0 }}</div>
          <div class="summary-label">未分组 / 未填报</div>
        </div>
      </div>
      <div class="summary-card" :class="{ active: statusFilter === 'manual' }" @click="setStatus('manual')">
        <div class="summary-icon primary"><el-icon :size="20"><User /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.manual || 0 }}</div>
          <div class="summary-label">手动填报</div>
        </div>
      </div>
      <div class="summary-card" :class="{ active: statusFilter === 'auto' }" @click="setStatus('auto')">
        <div class="summary-icon success"><el-icon :size="20"><CircleCheck /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.auto || 0 }}</div>
          <div class="summary-label">自动填报</div>
        </div>
      </div>
    </div>

    <div class="table-card">
      <div class="filter-bar">
        <el-input
          v-model="search"
          placeholder="搜索域名 / IP / 管理员 / 所属单位 / 关联系统..."
          clearable
          style="width:320px"
          @keyup.enter="doSearch"
          @clear="doSearch"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="statusFilter" placeholder="填报状态" clearable style="width:170px" @change="doSearch">
          <el-option label="待处理 · 申请注销" value="申请注销" />
          <el-option label="未分组 / 未填报" value="unfinished" />
          <el-option label="手动填报" value="manual" />
          <el-option label="自动填报" value="auto" />
          <el-option label="已注销" value="注销" />
          <el-option label="未分组" value="unlinked" />
          <el-option label="未填报" value="empty" />
        </el-select>
        <el-select v-model="deptFilter" placeholder="所属单位" clearable filterable style="width:260px" @change="doSearch">
          <el-option v-for="d in departmentOptions" :key="d.id" :label="d.name" :value="d.id" />
        </el-select>
        <el-select v-model="recordTypeFilter" placeholder="记录类型" clearable style="width:120px" @change="doSearch">
          <el-option v-for="t in recordTypes" :key="t" :label="t" :value="t" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="doSearch">查询</el-button>
        <el-button @click="resetFilters">重置</el-button>
        <span class="total-hint">共 {{ total }} 条</span>
      </div>

      <el-table :data="items" stripe v-loading="loading" style="width:100%" row-key="id">
        <template #empty><el-empty description="暂无符合条件的域名数据" :image-size="80" /></template>
        <el-table-column label="域名" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="domain-name" :class="{ pending: row.claim_status === '申请注销' }">{{ row.domain_name }}</span>
            <el-tag v-if="row.claim_status === '申请注销'" type="danger" size="small" effect="dark" class="pending-tag">待处理</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="记录类型" width="95" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.record_type" size="small" :type="recordTypeTag(row.record_type)">{{ row.record_type }}</el-tag>
            <span v-else class="text-muted">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="ip_address" label="IP 地址" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">{{ row.ip_address || '-' }}</template>
        </el-table-column>
        <el-table-column label="所属单位" min-width="210" show-overflow-tooltip>
          <template #default="{ row }">{{ row.department_name || '-' }}</template>
        </el-table-column>
        <el-table-column label="管理员" width="155" show-overflow-tooltip>
          <template #default="{ row }">
            <template v-if="row.owner_name || row.owner_gh">
              <span class="owner-name">{{ row.owner_name || row.owner_gh }}</span>
              <span v-if="row.owner_gh && row.owner_name && !row.owner_name.includes(row.owner_gh)" class="sub-text">({{ row.owner_gh }})</span>
            </template>
            <span v-else class="text-muted">未分配</span>
          </template>
        </el-table-column>
        <el-table-column label="关联对象" min-width="190" show-overflow-tooltip>
          <template #default="{ row }">
            <template v-if="row.vm_name">
              <div class="related-name">{{ row.vm_name }}</div>
              <div class="sub-text">{{ row.source_type_label }}</div>
            </template>
            <span v-else class="text-muted">{{ row.source_type_label || '未关联' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="填报状态" width="105" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.claim_status)" size="small">{{ row.claim_status_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="更新时间" width="165">
          <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrap" v-if="total > 0">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @size-change="onPageSizeChange"
          @current-change="fetchList"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Link, Warning, QuestionFilled, User, CircleCheck } from '@element-plus/icons-vue'
import api from '@/api'

const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(20)
const search = ref('')
const statusFilter = ref('')
const deptFilter = ref(null)
const recordTypeFilter = ref('')
const departmentOptions = ref([])
const recordTypes = ref([])
const summary = reactive({ total: 0, pending: 0, unfinished: 0, manual: 0, auto: 0 })

function statusTag(status) {
  const map = { '申请注销': 'danger', '注销': 'danger', manual: 'primary', auto: 'success', unlinked: 'warning', '': 'info' }
  return map[status] ?? 'info'
}
function recordTypeTag(type) {
  const map = { A: '', AAAA: 'success', CNAME: 'warning', MX: 'danger', TXT: 'info', NS: 'primary', PTR: 'info' }
  return map[type] ?? 'info'
}
function formatTime(val) {
  if (!val) return '-'
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return '-'
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

async function fetchList() {
  loading.value = true
  try {
    const params = {
      page: page.value,
      size: size.value,
      search: search.value,
      claim_status: statusFilter.value || '',
      record_type: recordTypeFilter.value || '',
    }
    if (deptFilter.value) params.department_id = deptFilter.value
    const { data } = await api.get('/ops/dns/domains', { params })
    items.value = data.items || []
    total.value = data.total || 0
    const s = data.summary || {}
    summary.total = s.total || 0
    summary.pending = s.pending || 0
    summary.unfinished = s.unfinished ?? ((s.unlinked || 0) + (s.empty || 0))
    summary.manual = s.manual || 0
    summary.auto = s.auto || 0
    if (data.department_options) departmentOptions.value = data.department_options
    if (data.record_types) recordTypes.value = data.record_types
  } catch { /* 错误由拦截器提示 */ }
  finally { loading.value = false }
}

function doSearch() {
  page.value = 1
  fetchList()
}
function setStatus(val) {
  statusFilter.value = statusFilter.value === val && val !== '' ? '' : val
  doSearch()
}
function resetFilters() {
  search.value = ''
  statusFilter.value = ''
  deptFilter.value = null
  recordTypeFilter.value = ''
  page.value = 1
  fetchList()
}
function onPageSizeChange() {
  page.value = 1
  fetchList()
}

onMounted(fetchList)
</script>

<style scoped>
.dns-ops-page { max-width: 1500px; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px; gap: 12px; }
.page-header h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.header-actions { display: flex; gap: 10px; align-items: center; }

.summary-row { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
.summary-card {
  display: flex; align-items: center; gap: 12px; padding: 14px 16px; cursor: pointer;
  background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px;
  transition: all .2s;
}
.summary-card:hover { transform: translateY(-1px); box-shadow: 0 6px 18px rgba(15, 23, 42, .06); }
.summary-card.active { border-color: var(--color-primary); box-shadow: 0 0 0 3px rgba(15, 118, 110, .12); }
.summary-card.pending { border-color: rgba(239, 68, 68, .28); }
.summary-card.pending.active { border-color: #ef4444; box-shadow: 0 0 0 3px rgba(239, 68, 68, .12); }
.summary-icon { width: 40px; height: 40px; border-radius: 10px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.summary-icon.all { background: rgba(99, 102, 241, .12); color: #6366f1; }
.summary-icon.danger { background: rgba(239, 68, 68, .12); color: #ef4444; }
.summary-icon.warning { background: rgba(245, 158, 11, .14); color: #f59e0b; }
.summary-icon.primary { background: rgba(15, 118, 110, .12); color: #0f766e; }
.summary-icon.success { background: rgba(16, 185, 129, .12); color: #10b981; }
.summary-info { min-width: 0; }
.summary-value { font-size: 22px; font-weight: 700; line-height: 1.15; color: var(--color-text); }
.summary-label { font-size: 12px; color: var(--color-text-secondary); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px; padding: 14px; }
.filter-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.total-hint { font-size: 13px; color: var(--color-text-muted); white-space: nowrap; margin-left: auto; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 16px; }

.domain-name { font-weight: 600; color: var(--color-text); word-break: break-all; }
.domain-name.pending { color: #dc2626; }
.pending-tag { margin-left: 6px; vertical-align: middle; }
.owner-name { color: var(--color-text); }
.related-name { color: var(--color-text); }
.sub-text { font-size: 11px; color: #909399; margin-left: 4px; }
.text-muted { color: var(--color-text-muted); font-size: 13px; }

@media (max-width: 1100px) {
  .summary-row { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 700px) {
  .page-header { flex-direction: column; }
  .summary-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .filter-bar :deep(.el-input), .filter-bar :deep(.el-select) { width: 100% !important; }
  .total-hint { margin-left: 0; width: 100%; }
}
</style>
