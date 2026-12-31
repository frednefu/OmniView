<template>
  <div class="list-page">
    <div class="page-header">
      <div class="header-left">
        <el-button text @click="router.push('/task-overview')"><el-icon><ArrowLeft /></el-icon></el-button>
        <h2>我的信息系统</h2>
        <span class="sub-tip">我管理的信息系统与虚拟机关联情况</span>
      </div>
      <el-button type="primary" size="small" @click="router.push('/sys/info-systems')">信息系统维护</el-button>
    </div>

    <div class="summary-row">
      <div class="summary-chip" :class="{ active: filter === '' }" @click="filter = ''">
        全部 <b>{{ summary.total || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'linked' }" @click="filter = 'linked'">
        已关联虚拟机 <b class="c-green">{{ summary.linked || 0 }}</b>
      </div>
      <div class="summary-chip" :class="{ active: filter === 'unlinked' }" @click="filter = 'unlinked'">
        未关联虚拟机 <b class="c-orange">{{ summary.unlinked || 0 }}</b>
      </div>
    </div>

    <div class="table-card">
      <div class="filter-bar">
        <el-input v-model="search" placeholder="搜索系统名称、域名、IP、建设单位..." clearable style="width:300px" />
        <span class="total-info">共 {{ filteredItems.length }} 个</span>
      </div>
      <el-table :data="filteredItems" stripe v-loading="loading" style="width:100%">
        <template #empty><el-empty description="暂无认领的信息系统" :image-size="60" /></template>
        <el-table-column prop="system_name" label="信息系统名称" min-width="190" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="sys-name-cell">
              <span class="sys-name-text">{{ row.system_name }}</span>
              <el-tooltip v-if="authStore.can('info_systems','edit')" content="编辑信息系统" placement="top">
                <el-button class="sys-edit-btn" link type="primary" :icon="Edit" size="small" @click.stop="goEditSystem(row)" />
              </el-tooltip>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="域名" min-width="200" show-overflow-tooltip>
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
        <el-table-column prop="vendor_name" label="建设单位" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">{{ row.vendor_name || '-' }}</template>
        </el-table-column>
        <el-table-column label="关联虚拟机" width="110" align="center">
          <template #default="{ row }">
            <el-link v-if="row.vm_count > 0 && authStore.can('monitor_link','view')" type="primary" :underline="false" @click="goSystemLink(row)">{{ row.vm_count }} 台</el-link>
            <span v-else-if="row.vm_count > 0">{{ row.vm_count }} 台</span>
            <span v-else class="sub-text">0 台</span>
          </template>
        </el-table-column>
        <el-table-column label="关联状态" width="95">
          <template #default="{ row }">
            <el-tag :type="row.linked ? 'success' : 'warning'" size="small">{{ row.linked ? '已关联' : '未关联' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="108" fixed="right">
          <template #default="{ row }">
            <el-tooltip v-if="authStore.can('monitor_link','edit')" content="资产关联" placement="top">
              <el-button link type="success" :icon="Link" size="small" @click="goSystemLink(row)" />
            </el-tooltip>
            <el-tooltip v-if="authStore.can('monitor_link','view')" content="查看" placement="top">
              <el-button link type="primary" :icon="View" size="small" @click="goSystemLink(row)" />
            </el-tooltip>
            <el-tooltip v-if="authStore.can('my_info_systems','edit') || authStore.can('info_systems','edit')" content="撤销认领" placement="top">
              <el-button link type="warning" :icon="RefreshLeft" size="small" @click="handleRevoke(row)" />
            </el-tooltip>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, Edit, Link, View, RefreshLeft } from '@element-plus/icons-vue'
import { getMyAssetsSystems, revokeMySystem } from '@/api/task-overview'
import { useAuthStore } from '@/store/auth'

const router = useRouter()
const authStore = useAuthStore()
const loading = ref(false)
const items = ref([])
const summary = ref({})
const search = ref('')
const filter = ref('')

const filteredItems = computed(() => {
  let list = items.value
  if (filter.value === 'linked') list = list.filter(s => s.linked)
  else if (filter.value === 'unlinked') list = list.filter(s => !s.linked)
  const kw = search.value.trim().toLowerCase()
  if (kw) {
    list = list.filter(s =>
      (s.system_name || '').toLowerCase().includes(kw) ||
      (s.domains || []).some(d => d.toLowerCase().includes(kw)) ||
      (s.ip_address || '').toLowerCase().includes(kw) ||
      (s.vendor_name || '').toLowerCase().includes(kw)
    )
  }
  return list
})

function goEditSystem(row) {
  router.push({ path: '/sys/info-systems', query: { edit: row.id } })
}
function goSystemLink(row) {
  router.push({ path: '/monitor/link', query: { system_id: row.id } })
}

async function fetchList() {
  loading.value = true
  try {
    const res = await getMyAssetsSystems()
    items.value = res.my_systems?.items || []
    summary.value = res.my_systems?.summary || {}
  } finally {
    loading.value = false
  }
}

async function handleRevoke(row) {
  try {
    await ElMessageBox.confirm(`确定撤销认领信息系统「${row.system_name}」？撤销后将清空该系统的管理员（认领）信息。`, '撤销认领确认', { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' })
  } catch { return }
  try {
    const res = await revokeMySystem(row.id)
    ElMessage.success(res.message || '已撤销认领')
    await fetchList()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '撤销失败')
  }
}

onMounted(fetchList)
</script>

<style scoped>
.list-page { max-width: 1400px; }
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; flex-wrap: wrap; gap: 8px; }
.header-left { display: flex; align-items: center; gap: 8px; }
.header-left h2 { margin: 0; font-size: 20px; font-weight: 600; }
.sub-tip { font-size: 12px; color: #909399; margin-left: 6px; }
.summary-row { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
.summary-chip { padding: 8px 14px; border-radius: 8px; background: var(--color-bg-card); border: 1px solid var(--color-border); font-size: 13px; cursor: pointer; transition: all .2s; }
.summary-chip:hover { border-color: var(--color-primary); }
.summary-chip.active { border-color: var(--color-primary); box-shadow: 0 0 0 2px rgba(15,118,110,.15); }
.summary-chip b { margin-left: 6px; font-size: 15px; }
.c-green { color: #059669; }
.c-orange { color: #b45309; }
.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 14px; overflow-x: auto; }
.filter-bar { display: flex; gap: 10px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.total-info { font-size: 12px; color: #909399; }
.sub-text { font-size: 11px; color: #909399; }
.sys-name-cell { display: inline-flex; align-items: center; gap: 4px; max-width: 100%; }
.sys-name-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sys-edit-btn { opacity: 0; transition: opacity .15s ease; }
.sys-name-cell:hover .sys-edit-btn, .sys-edit-btn:focus { opacity: 1; }
@media (hover: none) { .sys-edit-btn { opacity: 1; } }
</style>
