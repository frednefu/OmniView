<template>
  <div class="list-page">
    <div class="page-header">
      <div class="header-left">
        <el-button text @click="router.push('/task-overview')"><el-icon><ArrowLeft /></el-icon></el-button>
        <h2>我的域名</h2>
        <span class="sub-tip">我认领域名与虚拟机（含 F5 链路）关联情况</span>
      </div>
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
        <el-input v-model="search" placeholder="搜索域名、解析 IP、F5 链路..." clearable style="width:300px" />
        <span class="total-info">共 {{ filteredItems.length }} 个</span>
      </div>
      <el-table :data="filteredItems" stripe v-loading="loading" style="width:100%">
        <template #empty><el-empty description="暂无认领的域名" :image-size="60" /></template>
        <el-table-column prop="domain_name" label="域名" min-width="210" show-overflow-tooltip />
        <el-table-column label="解析 IP" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">{{ row.resolved_ips?.length ? row.resolved_ips.join(', ') : (row.ip_address || '-') }}</template>
        </el-table-column>
        <el-table-column label="F5 链路" min-width="220" show-overflow-tooltip>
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
        <el-table-column label="关联虚拟机" width="110" align="center">
          <template #default="{ row }">
            <el-link v-if="row.vm_count > 0" type="primary" :underline="false" @click="openDetail(row)">{{ row.vm_count }} 台</el-link>
            <span v-else class="sub-text">0 台</span>
          </template>
        </el-table-column>
        <el-table-column label="关联状态" width="95">
          <template #default="{ row }">
            <el-tag :type="row.linked ? 'success' : 'warning'" size="small">{{ row.linked ? '已关联' : '未关联' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="84" fixed="right">
          <template #default="{ row }">
            <el-tooltip content="查看关联" placement="top">
              <el-button link type="primary" :icon="View" size="small" @click="openDetail(row)" />
            </el-tooltip>
            <el-tooltip v-if="authStore.can('my_domains','edit') || authStore.can('assets','edit')" content="撤销认领" placement="top">
              <el-button link type="warning" :icon="RefreshLeft" size="small" @click="handleRevoke(row)" />
            </el-tooltip>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="detail.visible" :title="detail.title" width="680px" destroy-on-close>
      <template v-if="detail.chain.length">
        <div class="dialog-sub-title">F5 链路</div>
        <el-table :data="detail.chain" size="small" border style="margin-bottom:14px">
          <el-table-column prop="vs_name" label="VS 名称" min-width="140" show-overflow-tooltip />
          <el-table-column label="VS 地址" width="160">
            <template #default="{ row }">{{ row.vs_ip }}{{ row.vs_port ? ':' + row.vs_port : '' }}</template>
          </el-table-column>
          <el-table-column prop="pool_name" label="Pool" min-width="140" show-overflow-tooltip />
          <el-table-column prop="rule_name" label="Rule" min-width="120" show-overflow-tooltip />
        </el-table>
      </template>
      <div class="dialog-sub-title">关联虚拟机（{{ detail.vms.length }} 台）</div>
      <el-table :data="detail.vms" size="small" stripe max-height="360">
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
            <el-tag size="small" :type="viaType(row.via)">{{ viaLabel(row.via) }}</el-tag>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, View, RefreshLeft } from '@element-plus/icons-vue'
import { getMyAssetsDomains, revokeMyDomain } from '@/api/task-overview'
import { useAuthStore } from '@/store/auth'

const router = useRouter()
const authStore = useAuthStore()
const loading = ref(false)
const items = ref([])
const summary = ref({})
const search = ref('')
const filter = ref('')
const detail = reactive({ visible: false, title: '', vms: [], chain: [] })

const filteredItems = computed(() => {
  let list = items.value
  if (filter.value === 'linked') list = list.filter(d => d.linked)
  else if (filter.value === 'unlinked') list = list.filter(d => !d.linked)
  const kw = search.value.trim().toLowerCase()
  if (kw) {
    list = list.filter(d =>
      (d.domain_name || '').toLowerCase().includes(kw) ||
      (d.resolved_ips || []).some(ip => ip.toLowerCase().includes(kw)) ||
      (d.f5_chain || []).some(c => `${c.vs_name} ${c.pool_name} ${c.vs_ip}`.toLowerCase().includes(kw))
    )
  }
  return list
})

function viaLabel(via) {
  if (via === 'f5') return 'F5 链路'
  if (via === 'direct') return 'IP 直连'
  return '域名关联'
}
function viaType(via) {
  return via === 'f5' ? 'warning' : ''
}

function openDetail(row) {
  detail.title = `${row.domain_name} - 关联虚拟机`
  detail.vms = row.vms || []
  detail.chain = row.f5_chain || []
  detail.visible = true
}

async function fetchList() {
  loading.value = true
  try {
    const res = await getMyAssetsDomains()
    items.value = res.my_domains?.items || []
    summary.value = res.my_domains?.summary || {}
  } finally {
    loading.value = false
  }
}

async function handleRevoke(row) {
  try {
    await ElMessageBox.confirm(`确定撤销认领域名「${row.domain_name}」？撤销后将清空该域名的认领信息并恢复为未认领状态。`, '撤销认领确认', { type: 'warning', confirmButtonText: '确定撤销', cancelButtonText: '取消' })
  } catch { return }
  try {
    const res = await revokeMyDomain(row.domain_name)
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
.page-header { margin-bottom: 12px; }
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
.dialog-sub-title { font-size: 13px; font-weight: 600; margin: 0 0 8px; color: var(--color-text); }
</style>
