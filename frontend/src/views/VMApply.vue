<template>
  <div class="vm-apply-page">
    <div class="page-header">
      <div class="header-left">
        <el-button text @click="router.push('/my-applications')"><el-icon><ArrowLeft /></el-icon></el-button>
        <div>
          <h2>{{ isEdit ? '修改并重新提交虚拟机申请' : '发起虚拟机申请' }}</h2>
          <p class="page-desc">{{ isEdit ? '修改被驳回的申请信息后重新提交，提交后将重新进入待发送办事大厅状态' : '按步骤填写虚拟机用途、业务系统与供应链信息、虚拟机配置，提交后进入我的申请并推送办事大厅' }}</p>
        </div>
      </div>
    </div>

    <div class="apply-card" v-loading="loadingOptions">
      <el-alert v-if="isEdit && editOriginal" type="error" :closable="false" show-icon class="guide-alert"
        :title="`该申请已被驳回：${editOriginal.status_note || '请修改申请信息后重新提交'}。您可修改下方全部申请信息后重新提交。`" />
      <el-alert v-else type="info" :closable="false" show-icon class="guide-alert"
        title="申请须知：请先明确虚拟机运行的业务系统及供应链联系人信息；业务系统仅可选择本部门系统，如不在列表中可现场添加新系统及供应链信息。虚拟机参数可选项由系统运维统一配置。" />

      <el-steps :active="step" finish-status="success" align-center class="apply-steps">
        <el-step title="虚拟机用途与业务系统" description="用途、业务系统、供应链、角色" />
        <el-step title="虚拟机配置" description="CPU、内存、存储、操作系统" />
        <el-step title="确认提交" description="核对信息并提交申请" />
      </el-steps>

      <!-- ═══════════ 第一步 ═══════════ -->
      <div v-if="step === 0" class="step-panel">
        <el-form :model="form" label-width="160px" class="apply-form">
          <el-form-item label="虚拟机用途描述" required>
            <el-input
              v-model="form.purpose"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
              placeholder="请说明虚拟机承载的业务、服务对象、使用场景、预计访问量或重要性等，作为审批和运维依据"
            />
            <div class="field-tip">用途描述将随申请流程一并提交，请尽量写明业务背景及必要性。</div>
          </el-form-item>

          <el-form-item label="虚拟机运行的业务系统" required>
            <div class="inline-control">
              <el-select
                v-model="form.system_id"
                filterable
                clearable
                placeholder="输入系统名称搜索，选择本部门的信息系统"
                style="flex: 1"
                @change="onSystemChange"
              >
                <el-option
                  v-for="s in options.systems"
                  :key="s.id"
                  :label="`${s.system_name}${s.dept_name ? '（' + s.dept_name + '）' : ''}`"
                  :value="s.id"
                >
                  <div class="option-main">{{ s.system_name }}</div>
                  <div class="option-sub">{{ s.dept_name || '-' }}<span v-if="s.vendor_name"> · 开发商：{{ s.vendor_name }}</span></div>
                </el-option>
              </el-select>
              <el-button type="primary" plain :icon="Plus" @click="goAddSystem">添加新的信息系统</el-button>
            </div>
            <div class="field-tip">
              列表展示本部门（含下级部门）的全部信息系统。若拟运行的业务系统尚未登记，请点击“添加新的信息系统”：将打开系统原有「信息系统维护」完整表单，保存后自动返回申请页面并选中新系统（本页填写内容会自动保留）。
            </div>
            <div v-if="selectedSystem" class="selected-box">
              <div><span class="box-label">所属部门：</span>{{ selectedSystem.dept_name || '-' }}</div>
              <div><span class="box-label">系统管理员：</span>{{ selectedSystem.manager_name || '-' }}<span v-if="selectedSystem.manager_gh">({{ selectedSystem.manager_gh }})</span></div>
              <div><span class="box-label">开发厂商：</span>{{ selectedSystem.vendor_name || '未维护' }}<span v-if="selectedSystem.vendor_contact"> · 联系人：{{ selectedSystem.vendor_contact }} {{ selectedSystem.vendor_phone }}</span></div>
              <div v-if="selectedSystem.domain || selectedSystem.ip_address"><span class="box-label">域名 / IP：</span>{{ selectedSystem.domain || '-' }} / {{ selectedSystem.ip_address || '-' }}</div>
            </div>
          </el-form-item>

          <el-form-item label="业务系统供应链信息" required>
            <div class="inline-control">
              <el-select
                v-model="supplyComboKey"
                filterable
                clearable
                placeholder="选择供应链单位 + 联系人组合（全校范围）"
                style="flex: 1"
                @change="onSupplyComboChange"
              >
                <el-option
                  v-for="c in options.supply_chains"
                  :key="comboKey(c)"
                  :label="c.display"
                  :value="comboKey(c)"
                >
                  <div class="option-main">{{ c.company_name }} - {{ c.contact_name || '暂无联系人' }}<span v-if="c.contact_phone">（{{ c.contact_phone }}）</span></div>
                  <div class="option-sub">填报人：{{ c.filer_name || '-' }}<span v-if="c.contact_dept"> · 联系人部门：{{ c.contact_dept }}</span></div>
                </el-option>
              </el-select>
              <el-button type="primary" plain :icon="Plus" @click="goAddSupply">添加供应链信息</el-button>
            </div>
            <div class="field-tip">
              这里列出全校的供应链信息，包括“供应链单位名称 + 联系人”的组合数据。同一家公司可以对应多个联系人，也可以由多个填报人分别维护不同联系人；点击“添加供应链信息”将打开系统原有「供应链信息维护」完整表单（支持一公司多联系人、多填报人），保存后自动返回并选中对应联系人。
            </div>
            <el-alert v-if="selectedSystem && selectedSystem.vendor_name && !supplyComboKey" type="warning" :closable="false" show-icon
              title="所选业务系统尚未匹配到供应链联系人，请从列表选择或点击“添加供应链信息”。" style="margin-top: 6px" />
          </el-form-item>

          <el-form-item label="虚拟机在业务系统中的角色" required>
            <el-select
              v-model="form.vm_role"
              multiple
              collapse-tags
              collapse-tags-tooltip
              placeholder="请选择角色（可多选）"
              style="width: 100%"
            >
              <el-option v-for="r in options.role_options" :key="r" :label="r" :value="r" />
            </el-select>
            <div class="field-tip">常见角色：前端、中间件、数据库、负载均衡、存储、安全、备份、监控等，可按虚拟机实际承担职责选择。</div>
          </el-form-item>
        </el-form>
      </div>

      <!-- ═══════════ 第二步 ═══════════ -->
      <div v-else-if="step === 1" class="step-panel">
        <el-alert type="info" :closable="false" show-icon class="inner-alert"
          title="以下配置参数选项可在「系统运维 → 虚拟机申请参数配置」中统一维护，请根据业务需要选择。" />
        <el-form :model="form" label-width="160px" class="apply-form">
          <el-row :gutter="20">
            <el-col :xs="24" :sm="12">
              <el-form-item label="CPU 核数" required>
                <el-select v-model="form.cpu_cores" placeholder="请选择 CPU 核数" style="width: 100%">
                  <el-option v-for="n in config.cpu_options" :key="n" :label="`${n} 核`" :value="n" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="12">
              <el-form-item label="内存大小" required>
                <el-select v-model="form.memory_gb" placeholder="请选择内存大小" style="width: 100%">
                  <el-option v-for="n in config.memory_options" :key="n" :label="`${n} GB`" :value="n" />
                </el-select>
              </el-form-item>
            </el-col>
          </el-row>

          <el-form-item label="存储空间" required>
            <div class="storage-list">
              <div v-for="(disk, idx) in form.storage" :key="idx" class="storage-row">
                <el-input v-model="disk.mount_point" placeholder="挂载点，例如 / 或 /data" maxlength="64" style="width: 220px" />
                <el-select v-model="disk.capacity_gb" placeholder="容量" style="width: 150px">
                  <el-option v-for="n in config.storage_options" :key="n" :label="`${n} GB`" :value="n" />
                </el-select>
                <el-button v-if="form.storage.length > 1" link type="danger" :icon="Delete" @click="form.storage.splice(idx, 1)">删除</el-button>
              </div>
              <el-button link type="primary" :icon="Plus" @click="addStorageRow">添加存储挂载点</el-button>
            </div>
            <div class="field-tip">存储空间可填写多条数据，每条包括“挂载点 + 容量（GB）”，例如 / 100GB、/data 500GB。默认容量选项：{{ config.storage_options?.join('、') }} GB。</div>
          </el-form-item>

          <el-form-item label="操作系统" required>
            <el-radio-group v-model="form.os_name">
              <el-radio v-for="o in config.os_options" :key="o" :label="o" border class="os-radio">{{ o }}</el-radio>
            </el-radio-group>
            <div class="field-tip">操作系统选项由系统运维统一配置，默认包含欧拉、龙蜥、Windows Server 2016。</div>
          </el-form-item>
        </el-form>
      </div>

      <!-- ═══════════ 第三步 ═══════════ -->
      <div v-else class="step-panel">
        <el-alert type="warning" :closable="false" show-icon class="inner-alert"
          title="请核对以下申请信息。提交后申请进入「我的申请」，您需要继续将申请数据发送到办事大厅；当前阶段通过待办任务原虚拟机申请入口地址对接，未来升级 API 后自动推送填报数据。" />
        <el-descriptions :column="2" border size="small" class="confirm-desc">
          <el-descriptions-item label="申请人">{{ options.user?.name || '-' }}（{{ options.user?.gh || '-' }}）</el-descriptions-item>
          <el-descriptions-item label="所属部门">{{ options.user?.department_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="虚拟机用途" :span="2">{{ form.purpose || '-' }}</el-descriptions-item>
          <el-descriptions-item label="运行的业务系统">{{ selectedSystem?.system_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="系统所属部门">{{ selectedSystem?.dept_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="供应链单位 / 联系人" :span="2">
            {{ selectedCombo ? `${selectedCombo.company_name} - ${selectedCombo.contact_name}${selectedCombo.contact_phone ? '（' + selectedCombo.contact_phone + '）' : ''}` : '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="供应链填报人">{{ selectedCombo?.filer_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="虚拟机角色">{{ (form.vm_role || []).join('、') || '-' }}</el-descriptions-item>
          <el-descriptions-item label="CPU / 内存">{{ form.cpu_cores }} 核 / {{ form.memory_gb }} GB</el-descriptions-item>
          <el-descriptions-item label="操作系统">{{ form.os_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="存储配置" :span="2">
            <div v-for="(d, i) in form.storage" :key="i">{{ d.mount_point }}：{{ d.capacity_gb }} GB</div>
          </el-descriptions-item>
        </el-descriptions>
        <div class="hall-note">
          <el-icon><InfoFilled /></el-icon>
          <span>提交后：① 在我的申请中查看发起申请、办事大厅创建流程、审批过程、办结等流程状态；② 虚拟机由虚拟机管理员人工创建后在「虚拟机运维」中分配给您并自动完成认领；③ 办结后可在我的虚拟机中查看新虚拟机。</span>
        </div>
      </div>

      <div class="step-actions">
        <el-button v-if="step > 0" @click="step--">上一步</el-button>
        <el-button v-if="step < 2" type="primary" @click="nextStep">下一步</el-button>
        <el-button v-else type="primary" :loading="submitting" @click="submitApplication">{{ isEdit ? '重新提交申请' : '提交申请' }}</el-button>
        <el-button @click="router.push('/my-applications')">返回我的申请</el-button>
      </div>
    </div>

    <!-- 提交结果 -->
    <el-dialog v-model="result.visible" :title="isEdit ? '虚拟机申请已重新提交' : '虚拟机申请已提交'" width="600px" :close-on-click-modal="false" destroy-on-close>
      <div v-if="result.app" class="result-box">
        <el-result icon="success" :title="isEdit ? '申请重新提交成功' : '申请提交成功'" :sub-title="`申请编号：${result.app.application_no}`" />
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="业务系统">{{ result.app.system_name }}</el-descriptions-item>
          <el-descriptions-item label="流程状态">
            <el-tag :type="statusTag(result.app.status)" size="small">{{ result.app.status_label || result.app.status }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="虚拟机配置">{{ result.app.cpu_cores }}核 / {{ result.app.memory_gb }}GB / {{ result.app.os_name }}</el-descriptions-item>
          <el-descriptions-item label="供应链">{{ result.app.vendor_name }} - {{ result.app.vendor_contact }}</el-descriptions-item>
        </el-descriptions>
        <el-alert v-if="result.app.status === 'submitted'" type="warning" :closable="false" show-icon style="margin-top: 12px"
          title="下一步：将申请数据发送到办事大厅。当前阶段通过与待办任务虚拟机申请入口地址对接实现，后续升级为 API 后将自动推送填报数据。" />
        <el-alert v-else type="success" :closable="false" show-icon style="margin-top: 12px"
          title="申请数据已发送至办事大厅入口，请在办事大厅继续完成流程；虚拟机管理员会在虚拟机运维中跟进。" />
        <div v-if="result.hallUrl" class="hall-link">
          <span>办事大厅入口：</span>
          <el-link type="primary" :href="result.hallUrl" target="_blank" rel="noopener">{{ result.hallUrl }}</el-link>
        </div>
      </div>
      <template #footer>
        <el-button @click="goMyApplications">稍后处理，查看我的申请</el-button>
        <el-button v-if="result.app?.status === 'submitted'" type="primary" :loading="result.sending" @click="sendToHall">发送到办事大厅</el-button>
        <el-button v-else type="primary" @click="goMyApplications">查看我的申请</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, Plus, Delete, InfoFilled } from '@element-plus/icons-vue'
import api from '@/api'

const router = useRouter()
const route = useRoute()
const DRAFT_KEY = 'vm_apply_draft'
const editId = ref(null)
const editOriginal = ref(null)
const isEdit = computed(() => !!editId.value)
const loadingOptions = ref(false)
const step = ref(0)
const submitting = ref(false)
const options = reactive({
  systems: [],
  supply_chains: [],
  supply_companies: [],
  config: { cpu_options: [], memory_options: [], storage_options: [], os_options: [] },
  role_options: [],
  hall_url: '',
  user: {},
})
const config = computed(() => options.config || {})
const form = reactive({
  purpose: '',
  system_id: null,
  vm_role: [],
  cpu_cores: null,
  memory_gb: null,
  storage: [{ mount_point: '/', capacity_gb: null }],
  os_name: '',
})
const supplyComboKey = ref('')

const comboKey = (c) => `${c.company_id}:${c.contact_id || 0}:${c.contact_name || ''}:${c.contact_phone || ''}`

const selectedSystem = computed(() => options.systems.find(s => Number(s.id) === Number(form.system_id)) || null)
const selectedCombo = computed(() => options.supply_chains.find(c => comboKey(c) === supplyComboKey.value) || null)

function applyOptions(data) {
  options.systems = data.systems || []
  options.supply_chains = data.supply_chains || []
  options.supply_companies = data.supply_companies || []
  options.config = data.config || options.config
  options.role_options = data.role_options || []
  options.hall_url = data.hall_url || ''
  options.user = data.user || {}
}

async function fetchOptions() {
  loadingOptions.value = true
  try {
    const { data } = await api.get('/my-applications/options')
    applyOptions(data)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载申请选项失败')
  } finally {
    loadingOptions.value = false
  }
}

function onSystemChange() {
  const sys = selectedSystem.value
  if (!sys) {
    supplyComboKey.value = ''
    return
  }
  if (sys.vendor_name) {
    let match = options.supply_chains.find(c =>
      c.company_name === sys.vendor_name &&
      ((sys.vendor_contact && c.contact_name === sys.vendor_contact) ||
       (!sys.vendor_contact && !c.contact_name))
    )
    if (!match) {
      match = options.supply_chains.find(c => c.company_name === sys.vendor_name)
    }
    supplyComboKey.value = match ? comboKey(match) : ''
  } else {
    supplyComboKey.value = ''
  }
}
function onSupplyComboChange() {}

function addStorageRow() {
  form.storage.push({ mount_point: '', capacity_gb: null })
}

// ── 复用系统原有维护功能：添加信息系统 / 供应链信息前保存草稿并跳转，保存后自动返回 ──
function saveDraft() {
  try {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({
      purpose: form.purpose,
      system_id: form.system_id,
      vm_role: form.vm_role,
      cpu_cores: form.cpu_cores,
      memory_gb: form.memory_gb,
      storage: form.storage,
      os_name: form.os_name,
      edit_id: editId.value,
    }))
  } catch { /* ignore */ }
}
function goAddSystem() {
  saveDraft()
  router.push({ path: '/sys/info-systems', query: { add: '1', from: 'vm-apply' } })
}
function goAddSupply() {
  saveDraft()
  const query = { add: '1', from: 'vm-apply' }
  if (selectedSystem.value?.vendor_name) query.company = selectedSystem.value.vendor_name
  router.push({ path: '/sys/supply-chain', query })
}
function restoreDraft(resumeQuery) {
  let draft = null
  try {
    const raw = sessionStorage.getItem(DRAFT_KEY)
    if (raw) draft = JSON.parse(raw)
  } catch { draft = null }
  if (draft) {
    if (draft.edit_id) editId.value = Number(draft.edit_id)
    if (draft.purpose) form.purpose = draft.purpose
    if (draft.system_id) form.system_id = Number(draft.system_id)
    if (Array.isArray(draft.vm_role)) form.vm_role = [...draft.vm_role]
    if (draft.cpu_cores) form.cpu_cores = Number(draft.cpu_cores)
    if (draft.memory_gb) form.memory_gb = Number(draft.memory_gb)
    if (Array.isArray(draft.storage) && draft.storage.length) {
      form.storage = draft.storage.map(d => ({ mount_point: d.mount_point || '', capacity_gb: d.capacity_gb || null }))
    }
    if (draft.os_name) form.os_name = draft.os_name
  }
  if (resumeQuery) {
    if (resumeQuery.system_id) {
      form.system_id = Number(resumeQuery.system_id)
      onSystemChange()
    } else if (form.system_id) {
      onSystemChange()
    }
    if (resumeQuery.supply_company_id) {
      let combo = options.supply_chains.find(c =>
        String(c.company_id) === String(resumeQuery.supply_company_id) &&
        (resumeQuery.supply_contact_id ? String(c.contact_id) === String(resumeQuery.supply_contact_id) : true)
      )
      if (!combo) {
        combo = options.supply_chains.find(c => String(c.company_id) === String(resumeQuery.supply_company_id))
      }
      if (combo) supplyComboKey.value = comboKey(combo)
    } else if (!supplyComboKey.value && form.system_id) {
      onSystemChange()
    }
    try { sessionStorage.removeItem(DRAFT_KEY) } catch { /* ignore */ }
  }
}

function validateStep1() {
  if (!(form.purpose || '').trim()) {
    ElMessage.warning('请填写虚拟机用途描述')
    return false
  }
  if (!form.system_id) {
    ElMessage.warning('请选择虚拟机运行的业务系统')
    return false
  }
  if (!selectedCombo.value) {
    ElMessage.warning('请选择业务系统的供应链单位及联系人')
    return false
  }
  if (!form.vm_role || form.vm_role.length === 0) {
    ElMessage.warning('请选择虚拟机在业务系统中的角色')
    return false
  }
  return true
}
function validateStep2() {
  if (!form.cpu_cores) {
    ElMessage.warning('请选择 CPU 核数')
    return false
  }
  if (!form.memory_gb) {
    ElMessage.warning('请选择内存大小')
    return false
  }
  if (!form.storage.length) {
    ElMessage.warning('请至少填写一条存储配置')
    return false
  }
  for (const d of form.storage) {
    if (!(d.mount_point || '').trim()) {
      ElMessage.warning('请填写存储挂载点')
      return false
    }
    if (!d.capacity_gb) {
      ElMessage.warning('请选择存储容量')
      return false
    }
  }
  if (!form.os_name) {
    ElMessage.warning('请选择操作系统')
    return false
  }
  return true
}
function nextStep() {
  if (step.value === 0 && !validateStep1()) return
  if (step.value === 1 && !validateStep2()) return
  step.value++
}

const result = reactive({ visible: false, app: null, hallUrl: '', sending: false })
function statusTag(status) {
  if (status === 'completed') return 'success'
  if (status === 'rejected') return 'danger'
  if (status === 'approved') return 'success'
  if (status === 'submitted') return 'warning'
  return ''
}
async function submitApplication() {
  if (!validateStep1() || !validateStep2()) return
  submitting.value = true
  try {
    const combo = selectedCombo.value
    const payload = {
      purpose: form.purpose.trim(),
      system_id: form.system_id,
      supply_chain_id: combo.company_id,
      supply_chain_contact_id: combo.contact_id,
      vendor_name: combo.company_name,
      vendor_contact: combo.contact_name,
      vendor_phone: combo.contact_phone,
      vm_role: form.vm_role,
      cpu_cores: form.cpu_cores,
      memory_gb: form.memory_gb,
      storage: form.storage.map(d => ({ mount_point: d.mount_point.trim(), capacity_gb: d.capacity_gb })),
      os_name: form.os_name,
    }
    const { data } = isEdit.value
      ? await api.put(`/my-applications/vm/${editId.value}`, payload)
      : await api.post('/my-applications/vm', payload)
    result.app = data.application
    result.hallUrl = result.app.hall_url || ''
    result.visible = true
    try { sessionStorage.removeItem(DRAFT_KEY) } catch { /* ignore */ }
    ElMessage.success(isEdit.value ? '虚拟机申请已修改并重新提交' : '虚拟机申请已提交')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || (isEdit.value ? '重新提交申请失败' : '提交申请失败'))
  } finally {
    submitting.value = false
  }
}
async function sendToHall() {
  if (!result.app) return
  result.sending = true
  try {
    const { data } = await api.post(`/my-applications/vm/${result.app.id}/send-hall`)
    result.app = data.application || result.app
    result.hallUrl = data.hall_url || result.app.hall_url || ''
    ElMessage.success(data.message || '已发送至办事大厅')
    if (result.hallUrl) window.open(result.hallUrl, '_blank', 'noopener')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '发送办事大厅失败')
  } finally {
    result.sending = false
  }
}
function goMyApplications() {
  result.visible = false
  router.push('/my-applications')
}

async function loadRejectedApplication(id) {
  try {
    const { data: app } = await api.get(`/my-applications/vm/${id}`)
    if (!app || app.status !== 'rejected') {
      ElMessage.warning('只有已驳回的申请可以修改后重新提交')
      router.replace('/my-applications')
      return
    }
    editId.value = app.id
    editOriginal.value = app
    // 若原业务系统不在当前可选列表中（如部门调整），补充为可选项
    if (app.system_id && !options.systems.some(s => Number(s.id) === Number(app.system_id))) {
      const snap = app.system_snapshot || {}
      options.systems.push({
        id: app.system_id,
        system_name: app.system_name || snap.system_name || '',
        dept_id: snap.dept_id,
        dept_name: snap.dept_name || '',
        vendor_name: snap.vendor_name || app.vendor_name || '',
        vendor_contact: snap.vendor_contact || app.vendor_contact || '',
        vendor_phone: snap.vendor_phone || app.vendor_phone || '',
        manager_name: snap.manager_name || '',
        manager_gh: snap.manager_gh || '',
      })
    }
    // 若原供应链联系人组合不在当前列表中，补充为可选项
    let combo = null
    if (app.supply_chain_contact_id) {
      combo = options.supply_chains.find(c => c.contact_id && Number(c.contact_id) === Number(app.supply_chain_contact_id))
    }
    if (!combo && app.vendor_name) {
      combo = options.supply_chains.find(c => c.company_name === app.vendor_name && c.contact_name === app.vendor_contact)
        || options.supply_chains.find(c => c.company_name === app.vendor_name && c.contact_phone === app.vendor_phone)
        || null
    }
    if (!combo && (app.vendor_name || app.vendor_contact)) {
      combo = {
        company_id: app.supply_chain_id,
        company_name: app.vendor_name || '',
        contact_id: null,
        contact_name: app.vendor_contact || '',
        contact_phone: app.vendor_phone || '',
        contact_dept: '',
        filer_user_id: null,
        filer_name: app.supply_chain_snapshot?.filer_name || '',
        source: 'snapshot',
        display: `${app.vendor_name || ''} - ${app.vendor_contact || '暂无联系人'}${app.vendor_phone ? '（' + app.vendor_phone + '）' : ''}`,
      }
      options.supply_chains.push(combo)
    }
    form.purpose = app.purpose || ''
    form.system_id = app.system_id || null
    form.vm_role = (app.vm_role || '').split(/[、,，]/).map(x => x.trim()).filter(Boolean)
    form.cpu_cores = app.cpu_cores || null
    form.memory_gb = app.memory_gb || null
    form.storage = Array.isArray(app.storage) && app.storage.length
      ? app.storage.map(d => ({ mount_point: d.mount_point || '', capacity_gb: d.capacity_gb || null }))
      : [{ mount_point: '/', capacity_gb: null }]
    form.os_name = app.os_name || ''
    supplyComboKey.value = combo ? comboKey(combo) : ''
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载申请信息失败')
    router.replace('/my-applications')
  }
}

onMounted(async () => {
  await fetchOptions()
  if (route.query.edit_id) {
    await loadRejectedApplication(route.query.edit_id)
    return
  }
  const resumeQuery = route.query.resume === '1' ? route.query : null
  restoreDraft(resumeQuery)
})
</script>

<style scoped>
.vm-apply-page { width: 100%; max-width: none; box-sizing: border-box; }
.page-header { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 14px; }
.header-left { display: flex; align-items: flex-start; gap: 8px; }
.header-left h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.apply-card { width: 100%; box-sizing: border-box; background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px; padding: 18px 22px; }
.guide-alert { margin-bottom: 16px; }
.apply-steps { margin: 8px auto 24px; max-width: 1100px; }
.step-panel { min-height: 420px; }
.inner-alert { margin-bottom: 16px; }
.apply-form { max-width: none; width: 100%; }
.inline-control { display: flex; gap: 10px; align-items: center; width: 100%; flex-wrap: wrap; }
.inline-control > :deep(.el-select), .inline-control > :deep(.el-input) { flex: 1; min-width: 200px; }
.field-tip { width: 100%; font-size: 12px; color: #909399; margin-top: 5px; line-height: 1.6; }
.selected-box { width: 100%; margin-top: 8px; background: #f5f7fa; border: 1px solid #e4e7ed; border-radius: 8px; padding: 8px 12px; font-size: 12px; color: #606266; line-height: 1.9; }
.box-label { color: #909399; }
.storage-list { width: 100%; display: flex; flex-direction: column; gap: 8px; }
.storage-row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.os-radio { margin-bottom: 6px; margin-right: 8px; }
.confirm-desc { margin-bottom: 14px; }
.hall-note { display: flex; gap: 8px; align-items: flex-start; background: rgba(15, 118, 110, .06); border: 1px solid rgba(15, 118, 110, .16); color: #0f766e; border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.7; }
.step-actions { display: flex; justify-content: center; gap: 12px; margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--color-border); }
.option-main { font-size: 13px; color: #303133; line-height: 1.4; }
.option-sub { font-size: 11px; color: #909399; line-height: 1.4; margin-top: 2px; }
.result-box :deep(.el-result) { padding: 8px 0 12px; }
.hall-link { margin-top: 10px; font-size: 12px; color: #606266; word-break: break-all; }
@media (max-width: 700px) {
  .apply-card { padding: 12px; }
  .apply-form :deep(.el-form-item__label) { width: auto !important; }
  .inline-control > :deep(.el-select), .inline-control > :deep(.el-input) { min-width: 100%; }
}
</style>
