<template>
  <div class="vm-detail-page">
    <div class="page-header">
      <div class="header-left">
        <el-button text @click="router.push('/task-overview/vms')"><el-icon><ArrowLeft /></el-icon></el-button>
        <h2>{{ vmName || '虚拟机详情' }}</h2>
        <el-tag v-if="vm" :type="vm.power_state === 'poweredOn' ? 'success' : 'info'" size="small">
          {{ vm.power_state === 'poweredOn' ? '开机' : '关机' }}
        </el-tag>
        <el-tag v-if="vm" type="info" size="small">{{ vm.department_name || '未归属单位' }}</el-tag>
      </div>
      <el-button v-if="qaxServers.length && qaxServers[0].device_id" text type="primary"
        @click="router.push(`/qax/${qaxServers[0].device_id}`)">
        查看椒图设备 <el-icon><Right /></el-icon>
      </el-button>
    </div>

    <div v-loading="loading">
      <template v-if="vm">
        <!-- 概览卡片 -->
        <el-row :gutter="14" class="overview-row">
          <el-col :xs="24" :md="10">
            <div class="info-card">
              <div class="card-title"><el-icon><Monitor /></el-icon> 虚拟机信息</div>
              <el-descriptions :column="2" size="small" border>
                <el-descriptions-item label="名称" :span="2">{{ vm.vm_name }}</el-descriptions-item>
                <el-descriptions-item label="IP" :span="2">{{ vm.ip_address || '-' }}</el-descriptions-item>
                <el-descriptions-item label="MAC" :span="2">{{ vm.mac_address || '-' }}</el-descriptions-item>
                <el-descriptions-item label="操作系统" :span="2">{{ vm.os_name || '-' }}</el-descriptions-item>
                <el-descriptions-item label="CPU">{{ vm.cpu_count ?? '-' }} 核</el-descriptions-item>
                <el-descriptions-item label="内存">{{ vm.memory_gb ?? '-' }} GB</el-descriptions-item>
                <el-descriptions-item label="置备空间">{{ vm.provisioned_gb ?? '-' }} GB</el-descriptions-item>
                <el-descriptions-item label="已用空间">{{ vm.used_gb ?? '-' }} GB</el-descriptions-item>
                <el-descriptions-item label="资源池" :span="2">{{ vm.resource_pool || '-' }}</el-descriptions-item>
                <el-descriptions-item label="文件夹" :span="2">{{ vm.vm_folder || '-' }}</el-descriptions-item>
                <el-descriptions-item label="当前管理员" :span="2">{{ adminText }}</el-descriptions-item>
                <el-descriptions-item label="负责人" :span="2">{{ ownerText }}</el-descriptions-item>
                <el-descriptions-item label="备注" :span="2">{{ (vm.remark || '').trim() || '-' }}</el-descriptions-item>
                <el-descriptions-item label="本地备注" :span="2">
                  <div class="local-remark-row">
                    <span class="local-remark-text">{{ vm.local_remark || '-' }}</span>
                    <el-tag v-if="vm.local_remark" size="small" type="info" effect="plain">已加密存储</el-tag>
                    <el-button v-if="vm.can_edit_local_remark" link type="primary" size="small" @click="openLocalRemarkEdit">编辑</el-button>
                  </div>
                </el-descriptions-item>
              </el-descriptions>
            </div>
          </el-col>
          <el-col :xs="24" :md="6">
            <div class="info-card">
              <div class="card-title"><el-icon><FolderOpened /></el-icon> 备份情况</div>
              <template v-if="vm.backup.has_backup">
                <div class="status-line">
                  <el-tag :type="vm.backup.stale ? 'warning' : 'success'" size="small">
                    {{ vm.backup.stale ? '备份过期（超过15天）' : '备份正常' }}
                  </el-tag>
                </div>
                <div class="kv"><span>最近备份</span><b>{{ formatTime(vm.backup.last_backup_time) }}</b></div>
                <div class="kv"><span>备份状态</span><b>{{ vm.backup.state || '-' }}</b></div>
                <div class="kv"><span>最近结果</span><b>{{ vm.backup.last_run_result || '-' }}</b></div>
                <div class="kv"><span>备份版本数</span><b>{{ vm.backup.versions ?? 0 }}</b></div>
              </template>
              <template v-else>
                <el-empty description="暂无备份记录" :image-size="60" />
              </template>
            </div>
          </el-col>
          <el-col :xs="24" :md="8">
            <div class="info-card">
              <div class="card-title"><el-icon><CircleCheck /></el-icon> 椒图服务器信息</div>
              <template v-if="qaxServers.length">
                <div v-for="srv in qaxServers" :key="srv.server_id" class="qax-srv">
                  <div class="status-line">
                    <el-tag :type="onlineType(srv)" size="small">{{ onlineLabel(srv) }}</el-tag>
                    <span class="srv-name">{{ srv.machine_name }}</span>
                  </div>
                  <div class="kv"><span>操作系统</span><b>{{ srv.operation_system || '-' }}</b></div>
                  <div class="kv"><span>内核版本</span><b>{{ srv.kernel_version || '-' }}</b></div>
                  <div class="kv"><span>CPU / 内存</span><b>{{ srv.cpu || '-' }} / {{ srv.memory || '-' }}</b></div>
                  <div class="kv"><span>磁盘</span><b>{{ srv.disk_size_str || '-' }}</b></div>
                  <div class="kv"><span>服务器 IP</span><b>{{ srv.ipv4 || '-' }}</b></div>
                  <div class="kv"><span>所属分组</span><b>{{ srv.machine_group || '-' }}</b></div>
                  <div class="kv">
                    <span>资产统计</span>
                    <b class="asset-links">
                      <el-link type="primary" :underline="false" @click="openAssetDialog('ports')">端口 {{ srv.port_count }}</el-link>
                      <span class="sep">/</span>
                      <el-link type="primary" :underline="false" @click="openAssetDialog('processes')">进程 {{ srv.process_count }}</el-link>
                      <span class="sep">/</span>
                      <el-link type="primary" :underline="false" @click="openAssetDialog('software')">软件 {{ srv.software_count }}</el-link>
                    </b>
                  </div>
                  <div class="kv"><span>椒图设备</span><b>{{ srv.device_name }}</b></div>
                </div>
              </template>
              <template v-else>
                <el-empty description="该虚拟机未匹配到椒图服务器" :image-size="60" />
              </template>
            </div>
          </el-col>
        </el-row>

        <!-- 告警统计 -->
        <div class="section-title">椒图告警信息 <span class="section-sub">数据来自最近一次椒图同步（首次回溯2天，之后增量同步）</span></div>
        <el-row :gutter="12" class="stat-grid">
          <el-col :xs="12" :sm="6">
            <div class="stat-tile">
              <div class="stat-value">{{ alertStats.total || 0 }}</div>
              <div class="stat-label">告警总数</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="6">
            <div class="stat-tile orange">
              <div class="stat-value">{{ alertStats.unhandled || 0 }}</div>
              <div class="stat-label">未处置</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="6">
            <div class="stat-tile red">
              <div class="stat-value">{{ alertStats.high || 0 }}</div>
              <div class="stat-label">高危 / 严重</div>
            </div>
          </el-col>
          <el-col :xs="12" :sm="6">
            <div class="stat-tile">
              <div class="stat-value small">{{ alertStats.last_time ? formatTime(alertStats.last_time) : '-' }}</div>
              <div class="stat-label">最近告警时间</div>
            </div>
          </el-col>
        </el-row>

        <!-- 告警列表 -->
        <div class="table-card">
          <div class="filter-bar">
            <el-input v-model="alertSearch" placeholder="搜索告警类型、描述、来源、事件编号..." clearable style="width:300px"
              @keyup.enter="searchAlerts" @clear="searchAlerts" />
            <el-select v-model="alertLevel" placeholder="风险等级" clearable style="width:140px" @change="searchAlerts">
              <el-option v-for="lv in levelOptions" :key="lv" :label="levelLabel(lv)" :value="lv" />
            </el-select>
            <el-select v-model="alertDealStatus" placeholder="处置状态" clearable style="width:130px" @change="searchAlerts">
              <el-option label="未处置" :value="0" />
              <el-option label="已处置" :value="1" />
            </el-select>
            <el-button type="primary" @click="searchAlerts">查询</el-button>
          </div>
          <el-table :data="alerts" stripe v-loading="alertLoading" style="width:100%">
            <template #empty><el-empty description="暂无告警数据" :image-size="60" /></template>
            <el-table-column label="时间" width="165">
              <template #default="{ row }">{{ formatTime(row.standard_timestamp) }}</template>
            </el-table-column>
            <el-table-column label="风险等级" width="90">
              <template #default="{ row }">
                <el-tag v-if="row.level_desc" :type="levelTagType(row.level_desc)" size="small">{{ levelLabel(row.level_desc) }}</el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column prop="type_name" label="告警类型" min-width="130" show-overflow-tooltip />
            <el-table-column prop="text" label="告警描述" min-width="280" show-overflow-tooltip />
            <el-table-column prop="threat_source" label="威胁来源" min-width="150" show-overflow-tooltip />
            <el-table-column label="处置状态" width="90">
              <template #default="{ row }">
                <el-tag v-if="row.deal_status === 1" type="success" size="small">已处置</el-tag>
                <el-tag v-else-if="row.deal_status === 0" type="warning" size="small">未处置</el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="80" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openAlertDetail(row)">详情</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="alertTotal > 0">
            <el-pagination v-model:current-page="alertPage" :page-size="alertSize" :total="alertTotal"
              layout="total, prev, pager, next" @current-change="fetchAlerts" />
          </div>
        </div>
      </template>
      <el-empty v-else-if="!loading" description="未找到该虚拟机或无权查看" />
    </div>

    <el-dialog v-model="assetDialog.visible" :title="assetDialog.title" width="860px" destroy-on-close @closed="onAssetDialogClosed">
      <div class="filter-bar">
        <el-input v-model="assetDialog.search" :placeholder="assetSearchPlaceholder" clearable style="width:280px"
          @keyup.enter="searchAssets" @clear="searchAssets" />
        <el-button type="primary" @click="searchAssets">查询</el-button>
        <span class="asset-total">共 {{ assetDialog.total }} 条</span>
      </div>
      <el-table :data="assetDialog.items" v-loading="assetDialog.loading" stripe size="small" max-height="420">
        <template #empty><el-empty description="暂无数据" :image-size="50" /></template>
        <template v-if="assetDialog.kind === 'ports'">
          <el-table-column prop="port" label="端口" width="100" sortable />
          <el-table-column prop="protocol" label="协议" width="90" />
          <el-table-column prop="process_name" label="进程名" min-width="160" show-overflow-tooltip />
          <el-table-column prop="start_user" label="启动用户" width="120" show-overflow-tooltip />
          <el-table-column prop="process_version" label="进程版本" width="130" show-overflow-tooltip />
        </template>
        <template v-else-if="assetDialog.kind === 'processes'">
          <el-table-column prop="process_name" label="进程名" min-width="180" show-overflow-tooltip />
          <el-table-column prop="pid" label="PID" width="90" />
          <el-table-column prop="start_user" label="启动用户" width="120" show-overflow-tooltip />
          <el-table-column prop="cpu_percent" label="CPU%" width="80" />
          <el-table-column prop="mem_percent" label="内存%" width="80" />
        </template>
        <template v-else>
          <el-table-column prop="software_name" label="软件名" min-width="180" show-overflow-tooltip />
          <el-table-column prop="version" label="版本" width="140" show-overflow-tooltip />
          <el-table-column prop="install_path" label="安装路径" min-width="260" show-overflow-tooltip />
        </template>
      </el-table>
      <div class="pagination-wrap" v-if="assetDialog.total > 0">
        <el-pagination v-model:current-page="assetDialog.page" :page-size="assetDialog.size" :total="assetDialog.total"
          layout="total, prev, pager, next" @current-change="fetchAssetList" />
      </div>
    </el-dialog>

    <el-dialog v-model="localRemarkVisible" title="编辑本地备注" width="520px">
      <el-alert type="info" :closable="false" show-icon style="margin-bottom:12px"
        title="本地备注可由虚拟机管理员（认领人）和系统管理员维护；保存时自动清理多余空格/空行并剔除与「备注」字段重复的内容，加密后存入数据库。" />
      <el-input v-model="localRemarkText" type="textarea" :rows="6" maxlength="2000" show-word-limit
        placeholder="请输入本地备注内容..." />
      <template #footer>
        <el-button @click="localRemarkVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingLocalRemark" @click="saveLocalRemark">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="detailVisible" title="告警详情" width="760px" destroy-on-close>
      <template v-if="detailRow">
        <el-descriptions :column="2" border size="small" style="margin-bottom:12px">
          <el-descriptions-item label="时间">{{ formatTime(detailRow.standard_timestamp) }}</el-descriptions-item>
          <el-descriptions-item label="风险等级">{{ levelLabel(detailRow.level_desc) || '-' }}</el-descriptions-item>
          <el-descriptions-item label="服务器">{{ detailRow.machine_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="内网 IP">{{ detailRow.inner_ip || '-' }}</el-descriptions-item>
          <el-descriptions-item label="攻击 IP">{{ detailRow.attack_ip || '-' }}</el-descriptions-item>
          <el-descriptions-item label="告警类型">{{ detailRow.type_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="威胁类型">{{ detailRow.threat_type || '-' }}</el-descriptions-item>
          <el-descriptions-item label="威胁来源">{{ detailRow.threat_source || '-' }}</el-descriptions-item>
          <el-descriptions-item label="处置状态">{{ detailRow.deal_status === 1 ? '已处置' : detailRow.deal_status === 0 ? '未处置' : '-' }}</el-descriptions-item>
          <el-descriptions-item label="事件编号">{{ detailRow.event_uuid || '-' }}</el-descriptions-item>
          <el-descriptions-item label="告警描述" :span="2">{{ detailRow.text || '-' }}</el-descriptions-item>
          <el-descriptions-item label="告警说明" :span="2">{{ detailRow.description || '-' }}</el-descriptions-item>
        </el-descriptions>
        <pre class="raw-json">{{ prettyRaw(detailRow.raw_json) }}</pre>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ArrowLeft, Right, Monitor, FolderOpened, CircleCheck } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/store/auth'
import { getMyVMDetail, getMyVMAssets, updateVMLocalRemark } from '@/api/task-overview'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

// 本地备注（管理员编辑，加密存储）
const localRemarkVisible = ref(false)
const localRemarkText = ref('')
const savingLocalRemark = ref(false)

function openLocalRemarkEdit() {
  localRemarkText.value = vm.value?.local_remark || ''
  localRemarkVisible.value = true
}

async function saveLocalRemark() {
  if (!vmName.value) return
  savingLocalRemark.value = true
  try {
    const res = await updateVMLocalRemark({
      vm_name: vmName.value,
      local_remark: localRemarkText.value || '',
    })
    if (vm.value) vm.value.local_remark = res.local_remark || ''
    ElMessage.success(res.message || '本地备注已保存')
    localRemarkVisible.value = false
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    savingLocalRemark.value = false
  }
}
const vmName = computed(() => route.query.name || '')

const loading = ref(false)
const vm = ref(null)
const qaxServers = ref([])
const alertStats = ref({})

// 当前管理员（虚拟机认领人）与负责人（优先关联信息系统的负责人）信息
const vmOwnerDisplay = computed(() => {
  const v = vm.value
  if (!v) return ''
  const name = (v.owner_name || '').trim()
  const gh = (v.owner_gh || '').trim()
  if (!name && !gh) return ''
  let text = name || gh
  if (name && gh && !name.includes(gh)) text += `(${gh})`
  if (v.owner_phone) text += ` ${v.owner_phone}`
  return text
})
const adminText = computed(() => {
  const v = vm.value
  if (!v) return '-'
  const own = vmOwnerDisplay.value
  const mgrs = (v.system_managers || '').trim()
  if (own && mgrs) {
    const mgrNames = mgrs.split('、').map(s => s.split('(')[0].trim())
    if (mgrNames.length === 1 && mgrNames[0] === (v.owner_name || '').trim()) return own
    return `虚拟机管理员：${own}；关联系统管理员：${mgrs}`
  }
  if (own) return own
  if (mgrs) return `关联系统管理员：${mgrs}`
  return '未认领'
})
const ownerText = computed(() => {
  const v = vm.value
  if (!v) return '-'
  if (v.system_owners) return v.system_owners
  return vmOwnerDisplay.value || '-'
})

const alerts = ref([])
const alertLoading = ref(false)
const alertPage = ref(1)
const alertSize = ref(20)
const alertTotal = ref(0)
const alertSearch = ref('')
const alertLevel = ref('')
const alertDealStatus = ref(null)

const detailVisible = ref(false)
const detailRow = ref(null)

const ASSET_TITLES = { ports: '开放端口', processes: '运行进程', software: '已安装软件' }
const assetDialog = reactive({
  visible: false, kind: 'ports', title: '', items: [], total: 0,
  page: 1, size: 20, search: '', loading: false,
})
const assetSearchPlaceholder = computed(() => {
  if (assetDialog.kind === 'ports') return '搜索端口、进程名、启动用户...'
  if (assetDialog.kind === 'processes') return '搜索进程名、PID、启动用户...'
  return '搜索软件名、版本、安装路径...'
})

function openAssetDialog(kind) {
  assetDialog.kind = kind
  assetDialog.title = `${vmName.value} - ${ASSET_TITLES[kind]}`
  assetDialog.items = []
  assetDialog.total = 0
  assetDialog.page = 1
  assetDialog.search = ''
  assetDialog.visible = true
  fetchAssetList()
}

async function fetchAssetList() {
  assetDialog.loading = true
  try {
    const res = await getMyVMAssets({
      vm_name: vmName.value, kind: assetDialog.kind,
      page: assetDialog.page, size: assetDialog.size, search: assetDialog.search,
    })
    assetDialog.items = res.items || []
    assetDialog.total = res.total || 0
  } catch {
    assetDialog.items = []
    assetDialog.total = 0
  } finally {
    assetDialog.loading = false
  }
}

function searchAssets() {
  assetDialog.page = 1
  fetchAssetList()
}

function onAssetDialogClosed() {
  assetDialog.items = []
  assetDialog.total = 0
}

const LEVEL_LABELS = {
  CRITICAL_RISK: '严重',
  HIGH_RISK: '高危',
  MIDDLE_RISK: '中危',
  LOW_RISK: '低危',
  INFO: '提示',
}
function levelLabel(level) { return LEVEL_LABELS[level] || level || '' }
function levelTagType(level) {
  if (['CRITICAL_RISK', 'HIGH_RISK', '严重', '高危'].includes(level)) return 'danger'
  if (['MIDDLE_RISK', '中危'].includes(level)) return 'warning'
  return 'info'
}
const levelOptions = computed(() => (alertStats.value.levels || []).map(x => x.level).filter(Boolean))

function formatTime(val) {
  if (!val) return '-'
  const d = new Date(Number(val) || val)
  if (Number.isNaN(d.getTime())) return '-'
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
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

async function fetchDetail() {
  if (!vmName.value) return
  loading.value = true
  try {
    const res = await getMyVMDetail({ vm_name: vmName.value, page: alertPage.value, size: alertSize.value,
      search: alertSearch.value, level: alertLevel.value, deal_status: alertDealStatus.value ?? undefined })
    vm.value = res.vm
    qaxServers.value = res.qax_servers || []
    alertStats.value = res.alert_stats || {}
    alerts.value = res.alerts?.items || []
    alertTotal.value = res.alerts?.total || 0
  } catch {
    vm.value = null
  } finally {
    loading.value = false
  }
}

async function fetchAlerts() {
  if (!vmName.value || !vm.value) return
  alertLoading.value = true
  try {
    const res = await getMyVMDetail({ vm_name: vmName.value, page: alertPage.value, size: alertSize.value,
      search: alertSearch.value, level: alertLevel.value, deal_status: alertDealStatus.value ?? undefined })
    alerts.value = res.alerts?.items || []
    alertTotal.value = res.alerts?.total || 0
  } finally {
    alertLoading.value = false
  }
}

function searchAlerts() {
  alertPage.value = 1
  fetchAlerts()
}
function openAlertDetail(row) {
  detailRow.value = row
  detailVisible.value = true
}
function prettyRaw(raw) {
  if (!raw) return '（无原始数据）'
  try { return JSON.stringify(JSON.parse(raw), null, 2) } catch { return raw }
}

function onQueryChange() {
  if (!vmName.value) return
  alertPage.value = 1
  alertSearch.value = ''
  alertLevel.value = ''
  alertDealStatus.value = null
  fetchDetail()
}

onMounted(() => {
  fetchDetail()
})

// 支持同一页面切换到其他虚拟机
watch(() => route.query.name, (n, o) => { if (n !== o) onQueryChange() })
</script>

<style scoped>
.vm-detail-page { max-width: 1400px; }
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.header-left { display: flex; align-items: center; gap: 8px; }
.header-left h2 { margin: 0; font-size: 20px; font-weight: 600; }
.overview-row { margin-bottom: 6px; }
.info-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 14px; margin-bottom: 12px; height: calc(100% - 12px); }
.card-title { display: flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 600; margin-bottom: 10px; color: var(--color-text); }
.status-line { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.srv-name { font-size: 13px; font-weight: 600; }
.kv { display: flex; justify-content: space-between; gap: 10px; font-size: 12px; padding: 4px 0; border-bottom: 1px dashed var(--color-border); }
.kv span { color: var(--color-text-secondary); white-space: nowrap; }
.kv b { font-weight: 500; text-align: right; word-break: break-all; }
.asset-links { display: inline-flex; align-items: center; gap: 4px; flex-wrap: wrap; justify-content: flex-end; }
.local-remark-row { display: flex; align-items: flex-start; gap: 8px; flex-wrap: wrap; }
.local-remark-text { white-space: pre-wrap; word-break: break-all; flex: 1; min-width: 120px; }
.asset-links .sep { color: #c0c4cc; }
.asset-total { font-size: 12px; color: #909399; align-self: center; }
.qax-srv + .qax-srv { margin-top: 12px; padding-top: 10px; border-top: 1px dashed var(--color-border); }
.section-title { font-size: 15px; font-weight: 600; margin: 16px 0 12px; padding-left: 10px; border-left: 3px solid var(--color-primary); }
.section-sub { font-size: 12px; font-weight: 400; color: var(--color-text-secondary); margin-left: 8px; }
.stat-grid { margin-bottom: 12px; }
.stat-tile { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 14px; text-align: center; margin-bottom: 8px; }
.stat-value { font-size: 26px; font-weight: 700; color: var(--color-text); }
.stat-value.small { font-size: 15px; line-height: 31px; }
.stat-label { font-size: 12px; color: var(--color-text-secondary); margin-top: 4px; }
.stat-tile.orange .stat-value { color: #f59e0b; }
.stat-tile.red .stat-value { color: #ef4444; }
.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px; padding: 14px; }
.filter-bar { display: flex; gap: 10px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }
.raw-json { max-height: 400px; overflow: auto; background: #f5f7fa; border-radius: 4px; padding: 12px; font-size: 12px; line-height: 1.5; white-space: pre-wrap; word-break: break-all; }
</style>
