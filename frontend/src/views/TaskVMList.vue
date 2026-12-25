<template>
  <div class="vm-list-page">
    <div class="page-header">
      <div class="header-left">
        <el-button text @click="router.push('/task-overview')"><el-icon><ArrowLeft /></el-icon></el-button>
        <h2>我的虚拟机安全状态</h2>
        <span class="sub-tip">仅展示本人已认领的虚拟机</span>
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
        无告警 <b>{{ summary.total - summary.with_alerts || 0 }}</b>
      </div>
    </div>

    <div class="table-card">
      <div class="filter-bar">
        <el-input v-model="search" placeholder="搜索虚拟机名称、IP、操作系统..." clearable style="width:280px"
          @keyup.enter="doSearch" @clear="doSearch" />
        <el-button type="primary" @click="doSearch">查询</el-button>
        <span class="total-info">共 {{ total }} 台</span>
      </div>
      <el-table :data="items" stripe v-loading="loading" style="width:100%">
        <template #empty><el-empty description="暂无符合条件的虚拟机" :image-size="60" /></template>
        <el-table-column label="虚拟机名称" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <el-link type="primary" :underline="false" @click="goDetail(row.vm_name)">{{ row.vm_name }}</el-link>
          </template>
        </el-table-column>
        <el-table-column prop="system_names" label="系统名称" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.system_names || '-' }}</template>
        </el-table-column>
        <el-table-column prop="roles" label="角色" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ row.roles || '-' }}</template>
        </el-table-column>
        <el-table-column prop="ip_address" label="IP 地址" width="150" show-overflow-tooltip />
        <el-table-column label="电源" width="70">
          <template #default="{ row }">
            <el-tag :type="row.power_state === 'poweredOn' ? 'success' : 'info'" size="small">
              {{ row.power_state === 'poweredOn' ? '开机' : '关机' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="os_name" label="操作系统" min-width="150" show-overflow-tooltip />
        <el-table-column label="CPU/内存" width="100">
          <template #default="{ row }">{{ row.cpu_count || '-' }}C / {{ row.memory_gb ? row.memory_gb + 'G' : '-' }}</template>
        </el-table-column>
        <el-table-column label="备份状态" width="160">
          <template #default="{ row }">
            <template v-if="row.backup.has_backup">
              <el-tag :type="row.backup.stale ? 'warning' : 'success'" size="small">{{ row.backup.stale ? '备份过期' : '已备份' }}</el-tag>
              <span v-if="row.backup.last_backup_time" class="sub-text">{{ formatDate(row.backup.last_backup_time) }}</span>
            </template>
            <el-tag v-else type="danger" size="small">未备份</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="椒图状态" width="150">
          <template #default="{ row }">
            <template v-if="row.qax.installed && row.qax.server">
              <el-tag :type="onlineType(row.qax.server)" size="small">{{ onlineLabel(row.qax.server) }}</el-tag>
              <div class="sub-text" style="margin-left:0">{{ row.qax.server.machine_name }}</div>
            </template>
            <el-tag v-else type="info" size="small">未安装</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="告警数" width="130">
          <template #default="{ row }">
            <template v-if="row.alerts.total > 0">
              <el-link type="danger" :underline="false" @click="goDetail(row.vm_name)">{{ row.alerts.total }} 条</el-link>
              <div class="sub-text" style="margin-left:0">未处置 {{ row.alerts.unhandled }} / 高危 {{ row.alerts.high }}</div>
            </template>
            <span v-else class="sub-text">0</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="84" fixed="right">
          <template #default="{ row }">
            <el-tooltip content="虚拟机详情" placement="top">
              <el-button link type="primary" :icon="View" size="small" @click="goDetail(row.vm_name)"/>
            </el-tooltip>
            <el-tooltip v-if="authStore.can('assets','edit')" content="撤销认领" placement="top">
              <el-button link type="warning" :icon="RefreshLeft" size="small" @click="revokeRow(row)"/>
            </el-tooltip>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-wrap" v-if="total > 0">
        <el-pagination v-model:current-page="page" :page-size="size" :total="total"
          layout="total, prev, pager, next" @current-change="fetchList" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ArrowLeft, View, RefreshLeft } from '@element-plus/icons-vue'
import { useAuthStore } from '@/store/auth'
import { getMyVMs, revokeMyVM } from '@/api/task-overview'
import { ElMessage, ElMessageBox } from 'element-plus'

const router = useRouter()
const authStore = useAuthStore()
const route = useRoute()

const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(20)
const search = ref('')
const filter = ref('')
const summary = ref({})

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

function setFilter(f) {
  filter.value = f
  page.value = 1
  fetchList()
}
function doSearch() {
  page.value = 1
  fetchList()
}
async function revokeRow(row) {
  try {
    await ElMessageBox.confirm(`确定撤销认领虚拟机「${row.vm_name}」？撤销后将清空该虚拟机的负责人，并恢复为未认领状态。`, '撤销认领确认', { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' })
  } catch { return }
  try {
    const res = await revokeMyVM(row.vm_id)
    ElMessage.success(res.message || '已撤销认领')
    await fetchList()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '撤销失败')
  }
}

function goDetail(name) {
  router.push({ path: '/task-overview/vm', query: { name } })
}

async function fetchList() {
  loading.value = true
  try {
    const res = await getMyVMs({
      page: page.value, size: size.value, search: search.value, filter: filter.value,
    })
    items.value = res.items || []
    total.value = res.total || 0
    summary.value = res.summary || {}
  } finally {
    loading.value = false
  }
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
  fetchList()
})
</script>

<style scoped>
.vm-list-page { max-width: 1400px; }
.page-header { margin-bottom: 12px; }
.header-left { display: flex; align-items: center; gap: 8px; }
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
.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 14px; }
.filter-bar { display: flex; gap: 10px; align-items: center; margin-bottom: 12px; }
.total-info { font-size: 12px; color: #909399; }
.sub-text { font-size: 11px; color: #909399; margin-left: 6px; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }
</style>
