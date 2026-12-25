<template>
  <div class="qax-detail">
    <div class="page-header">
      <div class="header-left">
        <el-button text @click="$router.back()">
          <el-icon><ArrowLeft /></el-icon>
        </el-button>
        <h2>{{ device?.name || '椒图详情' }}</h2>
      </div>
      <el-button v-if="authStore.can('qax','edit')" type="primary" @click="handleScan" :loading="scanning">
        <el-icon><Refresh /></el-icon>立即扫描
      </el-button>
    </div>

    <el-descriptions v-if="device" :column="3" border size="small" class="info-card">
      <el-descriptions-item label="API 地址">{{ device.host }}</el-descriptions-item>
      <el-descriptions-item label="账号 UUID">{{ device.uuid }}</el-descriptions-item>
      <el-descriptions-item label="扫描间隔">{{ device.scan_interval > 0 ? device.scan_interval + 's' : '手动' }}</el-descriptions-item>
      <el-descriptions-item label="状态">
        <el-tag :type="device.enabled ? 'success' : 'info'" size="small">
          {{ device.enabled ? '启用' : '禁用' }}
        </el-tag>
      </el-descriptions-item>
      <el-descriptions-item label="扫描状态">
        <div style="display:flex;align-items:center;gap:6px;">
          <el-tag v-if="device.last_scan_status === 'success'" type="success" size="small">成功</el-tag>
          <el-tag v-else-if="device.last_scan_status === 'failed'" type="danger" size="small">失败</el-tag>
          <el-tag v-else-if="device.last_scan_status === 'running'" type="warning" size="small">扫描中</el-tag>
          <span v-else style="color:#c0c4cc;">未扫描</span>
          <span v-if="device.last_scan_duration" style="color:#909399;font-size:12px;">耗时 {{ device.last_scan_duration }}s</span>
        </div>
      </el-descriptions-item>
      <el-descriptions-item label="服务器数">{{ device.last_server_count || 0 }}</el-descriptions-item>
      <el-descriptions-item label="告警数">{{ device.last_alert_count || 0 }}</el-descriptions-item>
    </el-descriptions>

    <div v-if="device?.last_scan_error" style="margin-top:12px;">
      <el-alert :title="'扫描错误: ' + device.last_scan_error" type="error" show-icon :closable="false" />
    </div>

    <el-card style="margin-top:20px;">
      <el-tabs v-model="activeTab" @tab-change="onMainTabChange">
        <el-tab-pane label="服务器清单" name="servers">
          <div class="filter-bar">
            <el-input v-model="search" placeholder="搜索名称、IP、操作系统、分组..." clearable style="width:380px"
              @keyup.enter="fetchServers" @clear="fetchServers" />
            <el-button type="primary" @click="fetchServers">查询</el-button>
          </div>
          <el-table ref="serversTable" :data="servers" stripe v-loading="loading" style="width:100%;"
            :row-key="(r) => r.id" @expand-change="onExpandChange">
            <template #empty>
              <el-empty description="暂无服务器数据，请先触发扫描" :image-size="60" />
            </template>
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="sub-data" @click.stop @mousedown.stop>
                  <el-tabs v-model="row._subTab" @tab-click="(t) => loadSubData(row, t.paneName)">
                    <el-tab-pane label="端口" name="ports">
                      <el-table :data="row._ports" stripe size="small" max-height="300" v-loading="row._loadingPorts">
                        <template #empty><el-empty description="暂无端口数据" :image-size="40" /></template>
                        <el-table-column prop="port" label="端口" width="80" />
                        <el-table-column prop="protocol" label="协议" width="60" />
                        <el-table-column prop="process_name" label="进程名" min-width="160" show-overflow-tooltip />
                        <el-table-column prop="start_user" label="启动用户" width="120" show-overflow-tooltip />
                        <el-table-column prop="process_version" label="进程版本" width="120" show-overflow-tooltip />
                      </el-table>
                      <div class="sub-pagination" v-if="row._portTotal > 50">
                        <el-pagination small background layout="total, prev, pager, next"
                          v-model:current-page="row._portPage" :total="row._portTotal" :page-size="50"
                          @current-change="(p) => loadSubData(row, 'ports', p)" />
                      </div>
                    </el-tab-pane>
                    <el-tab-pane label="进程" name="processes">
                      <el-table :data="row._processes" stripe size="small" max-height="300" v-loading="row._loadingProcs">
                        <template #empty><el-empty description="暂无进程数据" :image-size="40" /></template>
                        <el-table-column prop="process_name" label="进程名" min-width="180" show-overflow-tooltip />
                        <el-table-column prop="pid" label="PID" width="70" />
                        <el-table-column prop="start_user" label="启动用户" width="120" show-overflow-tooltip />
                        <el-table-column prop="cpu_percent" label="CPU%" width="70" />
                        <el-table-column prop="mem_percent" label="内存%" width="70" />
                      </el-table>
                      <div class="sub-pagination" v-if="row._procTotal > 50">
                        <el-pagination small background layout="total, prev, pager, next"
                          v-model:current-page="row._procPage" :total="row._procTotal" :page-size="50"
                          @current-change="(p) => loadSubData(row, 'processes', p)" />
                      </div>
                    </el-tab-pane>
                    <el-tab-pane label="软件" name="software">
                      <el-table :data="row._software" stripe size="small" max-height="300" v-loading="row._loadingSw">
                        <template #empty><el-empty description="暂无软件数据" :image-size="40" /></template>
                        <el-table-column prop="software_name" label="软件名" min-width="160" show-overflow-tooltip />
                        <el-table-column prop="version" label="版本" width="120" show-overflow-tooltip />
                        <el-table-column prop="install_path" label="安装路径" min-width="240" show-overflow-tooltip />
                      </el-table>
                      <div class="sub-pagination" v-if="row._swTotal > 50">
                        <el-pagination small background layout="total, prev, pager, next"
                          v-model:current-page="row._swPage" :total="row._swTotal" :page-size="50"
                          @current-change="(p) => loadSubData(row, 'software', p)" />
                      </div>
                    </el-tab-pane>
                  </el-tabs>
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="machine_name" label="名称" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="server-name-link" @click="toggleExpand(row)">{{ row.machine_name }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="ipv4" label="IPv4" width="130" />
            <el-table-column prop="intranet_ip" label="内网 IP" width="130" />
            <el-table-column prop="operation_system" label="操作系统" min-width="160" show-overflow-tooltip />
            <el-table-column prop="cpu" label="CPU" min-width="160" show-overflow-tooltip />
            <el-table-column prop="memory" label="内存" width="70" />
            <el-table-column prop="disk_size_str" label="磁盘" width="80" />
            <el-table-column label="在线" width="70">
              <template #default="{ row }">
                <el-tag :type="row.online_status === 1 && row.run_status === 1 ? 'success' : row.online_status === 1 ? 'warning' : 'danger'" size="small">
                  {{ row.online_status === 1 && row.run_status === 1 ? '在线' : row.online_status === 1 ? 'Agent停' : '离线' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="machine_group" label="分组" width="90" show-overflow-tooltip />
            <el-table-column label="资产" width="160">
              <template #default="{ row }">
                <span style="font-size:12px;color:#606266;">
                  端口:{{ row.port_count }} 进程:{{ row.process_count }} 软件:{{ row.software_count }}
                </span>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="totalServers > 0">
            <el-pagination
              v-model:current-page="page" :page-size="size" :total="totalServers"
              layout="total, prev, pager, next" @current-change="fetchServers" />
          </div>
        </el-tab-pane>

        <el-tab-pane label="告警信息" name="alerts">
          <div class="filter-bar">
            <el-input v-model="alertSearch" placeholder="搜索服务器、IP、告警类型、来源、描述..." clearable style="width:360px"
              @keyup.enter="searchAlerts" @clear="searchAlerts" />
            <el-select v-model="alertLevel" placeholder="风险等级" clearable style="width:140px" @change="searchAlerts">
              <el-option v-for="lv in alertLevels" :key="lv" :label="levelLabel(lv)" :value="lv" />
            </el-select>
            <el-select v-model="alertDealStatus" placeholder="处置状态" clearable style="width:140px" @change="searchAlerts">
              <el-option label="未处置" :value="0" />
              <el-option label="已处置" :value="1" />
            </el-select>
            <el-button type="primary" @click="searchAlerts">查询</el-button>
          </div>
          <el-table :data="alerts" stripe v-loading="alertLoading" style="width:100%">
            <template #empty>
              <el-empty description="暂无告警数据，请先触发扫描" :image-size="60" />
            </template>
            <el-table-column label="时间" width="165">
              <template #default="{ row }">{{ formatTime(row.standard_timestamp) }}</template>
            </el-table-column>
            <el-table-column prop="machine_name" label="服务器" min-width="150" show-overflow-tooltip />
            <el-table-column prop="inner_ip" label="内网 IP" width="130" />
            <el-table-column prop="attack_ip" label="攻击 IP" width="130" show-overflow-tooltip />
            <el-table-column prop="type_name" label="告警类型" min-width="130" show-overflow-tooltip />
            <el-table-column prop="text" label="告警描述" min-width="240" show-overflow-tooltip />
            <el-table-column label="风险等级" width="90">
              <template #default="{ row }">
                <el-tag v-if="row.level_desc" :type="levelTagType(row.level_desc)" size="small">
                  {{ levelLabel(row.level_desc) }}
                </el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column prop="threat_source" label="威胁来源" min-width="150" show-overflow-tooltip />
            <el-table-column label="处置状态" width="90">
              <template #default="{ row }">
                <el-tag v-if="row.deal_status === 1" type="success" size="small">已处置</el-tag>
                <el-tag v-else-if="row.deal_status === 0" type="warning" size="small">未处置</el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column prop="event_uuid" label="事件编号" width="130" show-overflow-tooltip />
            <el-table-column label="操作" width="80" fixed="right">
              <template #default="{ row }">
                <el-button size="small" link type="primary" @click="openAlertDetail(row)">详情</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="alertTotal > 0">
            <el-pagination
              v-model:current-page="alertPage" :page-size="alertSize" :total="alertTotal"
              layout="total, prev, pager, next" @current-change="fetchAlerts" />
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="detailVisible" title="告警详情" width="760px" destroy-on-close>
      <el-descriptions v-if="detailRow" :column="2" border size="small" style="margin-bottom:12px;">
        <el-descriptions-item label="时间">{{ formatTime(detailRow.standard_timestamp) }}</el-descriptions-item>
        <el-descriptions-item label="风险等级">{{ detailRow.level_desc || '-' }}</el-descriptions-item>
        <el-descriptions-item label="服务器">{{ detailRow.machine_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="内网 IP">{{ detailRow.inner_ip || '-' }}</el-descriptions-item>
        <el-descriptions-item label="攻击 IP">{{ detailRow.attack_ip || '-' }}</el-descriptions-item>
        <el-descriptions-item label="告警类型">{{ detailRow.type_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="风险等级">{{ levelLabel(detailRow.level_desc) || '-' }}</el-descriptions-item>
        <el-descriptions-item label="威胁类型">{{ detailRow.threat_type || '-' }}</el-descriptions-item>
        <el-descriptions-item label="威胁来源">{{ detailRow.threat_source || '-' }}</el-descriptions-item>
        <el-descriptions-item label="处置状态">{{ detailRow.deal_status === 1 ? '已处置' : detailRow.deal_status === 0 ? '未处置' : '-' }}</el-descriptions-item>
        <el-descriptions-item label="事件编号">{{ detailRow.event_uuid || '-' }}</el-descriptions-item>
        <el-descriptions-item label="首次 / 最近发生" :span="2">
          {{ formatTime(detailRow.first_happen_time) }} / {{ formatTime(detailRow.last_happen_time) }}
        </el-descriptions-item>
        <el-descriptions-item label="告警描述" :span="2">{{ detailRow.text || '-' }}</el-descriptions-item>
        <el-descriptions-item label="告警说明" :span="2">{{ detailRow.description || '-' }}</el-descriptions-item>
        <el-descriptions-item label="告警 UUID" :span="2">{{ detailRow.alert_uuid || '-' }}</el-descriptions-item>
      </el-descriptions>
      <pre v-if="detailRow" class="raw-json">{{ prettyRaw(detailRow.raw_json) }}</pre>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import { getQAXDevice, triggerQAXScan, getQAXServers, getQAXPorts, getQAXProcesses, getQAXSoftware, getQAXAlerts, getQAXAlertLevels } from '@/api/qax'
import { ElMessage, ElMessageBox } from 'element-plus'

const route = useRoute()
const authStore = useAuthStore()
const deviceId = Number(route.params.id)
const device = ref(null)
const scanning = ref(false)
const activeTab = ref('servers')

const serversTable = ref(null)
const servers = ref([])
const loading = ref(false)
const page = ref(1)
const size = ref(20)
const totalServers = ref(0)
const search = ref('')

// 告警信息
const alerts = ref([])
const alertLoading = ref(false)
const alertPage = ref(1)
const alertSize = ref(20)
const alertTotal = ref(0)
const alertSearch = ref('')
const alertLevel = ref('')
const alertDealStatus = ref(null)
const alertLevels = ref([])
const detailVisible = ref(false)
const detailRow = ref(null)

onMounted(async () => {
  try { device.value = await getQAXDevice(deviceId) } catch { /* 404 */ }
  fetchServers()
  fetchAlertLevels()
})

function onMainTabChange(name) {
  if (name === 'alerts') fetchAlerts()
}

function formatTime(ms) {
  if (!ms) return '-'
  const d = new Date(Number(ms))
  if (Number.isNaN(d.getTime())) return '-'
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

const LEVEL_LABELS = {
  CRITICAL_RISK: '严重',
  HIGH_RISK: '高危',
  MIDDLE_RISK: '中危',
  LOW_RISK: '低危',
  INFO: '提示',
}

function levelLabel(level) {
  return LEVEL_LABELS[level] || level || ''
}

function levelTagType(level) {
  if (['CRITICAL_RISK', 'HIGH_RISK', '严重', '高危'].includes(level)) return 'danger'
  if (['MIDDLE_RISK', '中危'].includes(level)) return 'warning'
  return 'info'
}

function searchAlerts() {
  alertPage.value = 1
  fetchAlerts()
}

async function fetchAlerts() {
  alertLoading.value = true
  try {
    const params = {
      page: alertPage.value,
      size: alertSize.value,
      search: alertSearch.value,
    }
    if (alertLevel.value) params.level = alertLevel.value
    if (alertDealStatus.value !== null && alertDealStatus.value !== '') params.deal_status = alertDealStatus.value
    const res = await getQAXAlerts(deviceId, params)
    alerts.value = res.items
    alertTotal.value = res.total
  } finally {
    alertLoading.value = false
  }
}

async function fetchAlertLevels() {
  try {
    const res = await getQAXAlertLevels(deviceId)
    alertLevels.value = res.levels || []
  } catch { /* 忽略 */ }
}

function openAlertDetail(row) {
  detailRow.value = row
  detailVisible.value = true
}

function prettyRaw(raw) {
  if (!raw) return '（无原始数据）'
  try {
    return JSON.stringify(JSON.parse(raw), null, 2)
  } catch {
    return raw
  }
}

function toggleExpand(row) {
  if (!serversTable.value) return
  serversTable.value.toggleRowExpansion(row)
}

async function fetchServers() {
  loading.value = true
  try {
    const res = await getQAXServers(deviceId, { page: page.value, size: size.value, search: search.value })
    servers.value = res.items.map(s => ({
      ...s,
      _subTab: 'ports',
      _ports: null, _processes: null, _software: null,
      _loadingPorts: false, _loadingProcs: false, _loadingSw: false,
      _portTotal: 0, _procTotal: 0, _swTotal: 0,
      _portPage: 1, _procPage: 1, _swPage: 1,
    }))
    totalServers.value = res.total
  } finally {
    loading.value = false
  }
}

function onExpandChange(row, expandedRows) {
  // 展开行时自动加载当前激活子标签的数据
  if (expandedRows && expandedRows.includes(row)) {
    const tab = row._subTab || 'ports'
    loadSubData(row, tab)
  }
}

async function loadSubData(row, tab, p = 1) {
  const size = 50
  if (tab === 'ports') {
    row._loadingPorts = true
    try {
      const res = await getQAXPorts(deviceId, row.id, { page: p, size })
      row._ports = res.items
      row._portTotal = res.total
    } finally { row._loadingPorts = false }
  } else if (tab === 'processes') {
    row._loadingProcs = true
    try {
      const res = await getQAXProcesses(deviceId, row.id, { page: p, size })
      row._processes = res.items
      row._procTotal = res.total
    } finally { row._loadingProcs = false }
  } else if (tab === 'software') {
    row._loadingSw = true
    try {
      const res = await getQAXSoftware(deviceId, row.id, { page: p, size })
      row._software = res.items
      row._swTotal = res.total
    } finally { row._loadingSw = false }
  }
}

async function handleScan() {
  try {
    await ElMessageBox.confirm(`确认扫描椒图 ${device.value?.name}？`, '确认扫描')
    scanning.value = true
    await triggerQAXScan(deviceId)
    ElMessage.success('扫描已触发')
    setTimeout(() => {
      fetchDevice(); fetchAlertLevels()
      if (activeTab.value === 'alerts') fetchAlerts()
      else fetchServers()
    }, 3000)
  } catch { /* cancelled */ }
  finally { scanning.value = false }
}

async function fetchDevice() {
  try { device.value = await getQAXDevice(deviceId) } catch { /* */ }
}
</script>

<style scoped>
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.header-left h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
}
.info-card {
  margin-bottom: 0;
}
.filter-bar {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}
.sub-data {
  padding: 8px 24px 16px 24px;
  background: #fafafa;
}
.sub-pagination {
  display: flex;
  justify-content: center;
  margin-top: 8px;
}
.server-name-link {
  color: var(--color-primary);
  cursor: pointer;
}
.pagination-wrap {
  display: flex;
  justify-content: center;
  margin-top: 16px;
}
.raw-json {
  max-height: 420px;
  overflow: auto;
  background: #f5f7fa;
  border-radius: 4px;
  padding: 12px;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
