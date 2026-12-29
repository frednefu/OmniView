<template>
  <div class="settings-page">
    <div class="page-header">
      <h2>系统配置</h2>
    </div>

    <el-card v-loading="loading" shadow="never" class="config-card">
      <template #header>
        <div class="card-header">
          <span>待办任务 · 快捷办理链接</span>
          <span class="tip">配置后将在「待办任务」页面的快捷办理区域生效，点击后在新窗口打开</span>
        </div>
      </template>
      <el-form :model="form" label-width="140px" style="max-width: 860px">
        <el-form-item label="申请虚拟机链接">
          <el-input v-model="form.apply_vm_url" placeholder="https://my.nefu.edu.cn/..." clearable />
          <div class="field-tip">办事大厅「申请虚拟机」流程地址</div>
        </el-form-item>
        <el-form-item label="申请域名链接">
          <el-input v-model="form.apply_domain_url" placeholder="https://my.nefu.edu.cn/..." clearable />
          <div class="field-tip">办事大厅「申请域名」流程地址</div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" :disabled="!canEditSettings" @click="handleSave">保存配置</el-button>
          <el-button @click="fetchConfig">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card v-loading="smsLoading" shadow="never" class="config-card sms-card">
      <template #header>
        <div class="card-header">
          <div class="sms-card-title">
            <span>告警短信通知（阿里云短信）</span>
            <el-tag v-if="smsMeta.decrypt_error" type="danger" size="small">凭据解密失败</el-tag>
            <el-tag v-else-if="smsMeta.configured" type="success" size="small">凭据配置完整</el-tag>
            <el-tag v-else type="info" size="small">尚未配置完整</el-tag>
          </div>
          <span class="tip">用于「系统运维 → 告警短信」向服务器管理员/负责人发送安全告警汇总短信；AccessKey Secret 加密保存且不回传明文</span>
        </div>
      </template>

      <el-alert
        v-if="smsMeta.decrypt_error"
        :title="smsMeta.decrypt_error"
        type="warning"
        :closable="false"
        show-icon
        style="margin-bottom: 14px"
      />

      <el-form :model="smsForm" label-width="150px" style="max-width: 900px">
        <el-form-item label="AccessKey ID">
          <el-input
            v-model="smsForm.access_key_id"
            autocomplete="off"
            :placeholder="smsMeta.has_access_key_id ? `已保存 ${smsMeta.masked_access_key_id}，留空不修改` : '阿里云短信 AccessKey ID'"
            clearable
          />
        </el-form-item>
        <el-form-item label="AccessKey Secret">
          <el-input
            v-model="smsForm.access_key_secret"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="smsMeta.has_access_key_secret ? '已保存，留空不修改' : '阿里云短信 AccessKey Secret'"
          />
          <div class="field-tip">需要具备阿里云短信 SendSms 权限；AccessKey 使用服务器本地密钥文件加密存储</div>
        </el-form-item>
        <el-form-item label="短信签名 SignName">
          <el-input v-model="smsForm.sign_name" maxlength="100" placeholder="例如：东北林业大学" />
          <div class="field-tip">必须与短信模板关联且在阿里云短信控制台审核通过</div>
        </el-form-item>
        <el-form-item label="模板 Code">
          <el-input v-model="smsForm.template_code" maxlength="80" placeholder="SMS_512842566" />
          <div class="field-tip">默认模板 Code：SMS_512842566</div>
        </el-form-item>
        <el-row :gutter="16">
          <el-col :xs="24" :sm="12">
            <el-form-item label="API Endpoint">
              <el-input v-model="smsForm.endpoint" placeholder="dysmsapi.aliyuncs.com" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="RegionId">
              <el-input v-model="smsForm.region_id" placeholder="cn-hangzhou" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="短信模板内容">
          <el-input
            v-model="smsForm.template_content"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="请输入短信模板内容"
            :disabled="!canEditSettings"
          />
          <div class="field-tip">
            模板变量：${user}=接收人姓名，${vm}=服务器名称，${text}=告警摘要（不包含具体告警详情）；兼容旧变量 ${name}；模板内容需与阿里云短信控制台审核通过的模板保持一致。
          </div>
          <el-button link type="primary" size="small" :disabled="!canEditSettings" @click="smsForm.template_content = defaultSmsTemplate">恢复默认模板内容</el-button>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="smsSaving" :disabled="!canEditSettings" @click="handleSaveSms">保存短信配置</el-button>
          <el-button @click="fetchSmsConfig">重置</el-button>
          <el-button
            v-if="smsMeta.has_access_key_id || smsMeta.has_access_key_secret"
            type="danger"
            plain
            :disabled="!canEditSettings"
            @click="handleClearSmsCredentials"
          >清除短信凭据</el-button>
          <el-button
            v-if="authStore.can('alert_sms', 'view')"
            type="primary"
            link
            @click="$router.push('/sys/ops/alert-sms')"
          >前往告警短信查看发送规则 →</el-button>
        </el-form-item>
      </el-form>

      <el-divider content-position="left">发送测试短信</el-divider>
      <el-form label-width="150px" style="max-width: 900px">
        <el-form-item label="测试手机号">
          <div class="test-row">
            <el-input v-model="smsTest.phone" placeholder="输入接收测试短信的手机号" maxlength="30" style="width: 260px" clearable />
            <el-input v-model="smsTest.name" placeholder="称呼（默认：测试用户）" maxlength="20" style="width: 220px" clearable />
            <el-button :loading="smsTesting" :disabled="!canEditSettings" @click="handleTestSms">发送测试短信</el-button>
          </div>
          <div class="field-tip">测试使用已保存的配置和模板 SMS_512842566，会产生短信费用；自动发送总开关与发送范围请在「系统运维 → 告警短信」中设置。</div>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '@/api'
import { useAuthStore } from '@/store/auth'
import { getTaskLinks, saveTaskLinks } from '@/api/task-overview'

const authStore = useAuthStore()
const canEditSettings = computed(() => authStore.can('system_settings', 'edit'))

const loading = ref(false)
const saving = ref(false)
const form = ref({ apply_vm_url: '', apply_domain_url: '' })

async function fetchConfig() {
  loading.value = true
  try {
    const res = await getTaskLinks()
    form.value = {
      apply_vm_url: res.apply_vm_url || '',
      apply_domain_url: res.apply_domain_url || '',
    }
  } finally {
    loading.value = false
  }
}

async function handleSave() {
  const urls = [form.value.apply_vm_url, form.value.apply_domain_url]
  for (const u of urls) {
    if (u && !/^https?:\/\//i.test(u.trim())) {
      ElMessage.warning('链接需以 http:// 或 https:// 开头')
      return
    }
  }
  saving.value = true
  try {
    const res = await saveTaskLinks({
      apply_vm_url: (form.value.apply_vm_url || '').trim(),
      apply_domain_url: (form.value.apply_domain_url || '').trim(),
    })
    form.value = {
      apply_vm_url: res.apply_vm_url || '',
      apply_domain_url: res.apply_domain_url || '',
    }
    ElMessage.success('配置已保存')
  } finally {
    saving.value = false
  }
}

// ── 告警短信配置 ──
const smsLoading = ref(false)
const smsSaving = ref(false)
const smsTesting = ref(false)
const smsMeta = reactive({
  configured: false,
  has_access_key_id: false,
  has_access_key_secret: false,
  masked_access_key_id: '',
  decrypt_error: '',
  template_content: '',
})
const defaultSmsTemplate = '管理员${user}您好，您管理的${vm}服务器，收到告警信息：${text}。请尽快处理，详细信息请登录信息资产管理系统查看。'
const smsForm = reactive({
  access_key_id: '',
  access_key_secret: '',
  sign_name: '',
  template_code: 'SMS_512842566',
  template_content: defaultSmsTemplate,
  endpoint: 'dysmsapi.aliyuncs.com',
  region_id: 'cn-hangzhou',
})
const smsTest = reactive({ phone: '', name: '测试用户' })

function applySmsConfig(cfg) {
  Object.assign(smsMeta, {
    configured: !!cfg?.configured,
    has_access_key_id: !!cfg?.has_access_key_id,
    has_access_key_secret: !!cfg?.has_access_key_secret,
    masked_access_key_id: cfg?.masked_access_key_id || '',
    decrypt_error: cfg?.decrypt_error || '',
    template_content: cfg?.template_content || '',
  })
  smsForm.access_key_id = ''
  smsForm.access_key_secret = ''
  smsForm.sign_name = cfg?.sign_name || ''
  smsForm.template_code = cfg?.template_code || 'SMS_512842566'
  smsForm.template_content = cfg?.template_content || defaultSmsTemplate
  smsForm.endpoint = cfg?.endpoint || 'dysmsapi.aliyuncs.com'
  smsForm.region_id = cfg?.region_id || 'cn-hangzhou'
}

async function fetchSmsConfig() {
  smsLoading.value = true
  try {
    const { data } = await api.get('/system/alert-sms/config')
    applySmsConfig(data.config || {})
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '获取短信配置失败')
  } finally {
    smsLoading.value = false
  }
}

function errorText(e, fallback) {
  const detail = e?.response?.data?.detail
  if (typeof detail === 'string') return detail
  return fallback
}

async function handleSaveSms() {
  const templateContent = (smsForm.template_content || '').trim()
  if (!templateContent) {
    ElMessage.warning('请输入短信模板内容')
    return
  }
  const payload = {
    sign_name: (smsForm.sign_name || '').trim(),
    template_code: (smsForm.template_code || '').trim() || 'SMS_512842566',
    template_content: templateContent,
    endpoint: (smsForm.endpoint || '').trim() || 'dysmsapi.aliyuncs.com',
    region_id: (smsForm.region_id || '').trim() || 'cn-hangzhou',
  }
  if (smsForm.access_key_id.trim()) payload.access_key_id = smsForm.access_key_id.trim()
  if (smsForm.access_key_secret) payload.access_key_secret = smsForm.access_key_secret
  if (!!payload.access_key_id !== !!payload.access_key_secret && !smsMeta.has_access_key_id && !smsMeta.has_access_key_secret) {
    ElMessage.warning('AccessKey ID 和 Secret 需要同时填写')
    return
  }
  smsSaving.value = true
  try {
    const { data } = await api.put('/system/alert-sms/config', payload)
    applySmsConfig(data.config || {})
    ElMessage.success('告警短信配置已保存')
  } catch (e) {
    ElMessage.error(errorText(e, '保存短信配置失败'))
  } finally {
    smsSaving.value = false
  }
}

async function handleClearSmsCredentials() {
  try {
    await ElMessageBox.confirm('清除后无法发送告警短信，签名和模板配置会保留。确定继续吗？', '清除短信凭据', {
      type: 'warning', confirmButtonText: '确定清除', cancelButtonText: '取消',
    })
  } catch { return }
  try {
    const { data } = await api.put('/system/alert-sms/config', { clear_credentials: true })
    applySmsConfig(data.config || {})
    ElMessage.success('短信凭据已清除')
  } catch (e) {
    ElMessage.error(errorText(e, '清除短信凭据失败'))
  }
}

async function handleTestSms() {
  const phone = (smsTest.phone || '').trim()
  if (!phone) {
    ElMessage.warning('请输入接收测试短信的手机号')
    return
  }
  try {
    await ElMessageBox.confirm(
      `将使用已保存的短信配置向 ${phone} 发送一条测试短信，会产生短信费用。确定继续吗？`,
      '发送测试短信',
      { type: 'warning', confirmButtonText: '发送', cancelButtonText: '取消' },
    )
  } catch { return }
  smsTesting.value = true
  try {
    const { data } = await api.post('/system/alert-sms/test', { phone, name: (smsTest.name || '').trim() || '测试用户' })
    ElMessage.success(`测试短信已提交${data.request_id ? '（RequestId: ' + data.request_id + '）' : ''}`)
  } catch (e) {
    ElMessage.error(errorText(e, '测试短信发送失败'))
  } finally {
    smsTesting.value = false
  }
}

onMounted(() => {
  fetchConfig()
  fetchSmsConfig()
})
</script>

<style scoped>
.settings-page { max-width: 1100px; }
.page-header h2 { margin: 0 0 16px; font-size: 20px; font-weight: 600; }
.config-card { border-radius: 10px; }
.sms-card { margin-top: 16px; }
.card-header { display: flex; flex-direction: column; gap: 4px; font-weight: 600; }
.card-header .tip { font-size: 12px; font-weight: 400; color: #909399; line-height: 1.5; }
.sms-card-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.field-tip { font-size: 12px; color: #909399; margin-top: 4px; line-height: 1.5; }
.template-preview { width: 100%; background: #f5f7fa; border: 1px solid #e4e7ed; border-radius: 6px; padding: 8px 10px; color: #303133; line-height: 1.6; font-size: 13px; }
.test-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
@media (max-width: 700px) {
  .test-row :deep(.el-input) { width: 100% !important; }
}
</style>
