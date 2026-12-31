<template>
  <div class="vm-config-page">
    <div class="page-header">
      <div>
        <h2>虚拟机申请参数配置</h2>
        <p class="page-desc">配置虚拟机申请流程中可选择的 CPU、内存、存储容量与操作系统选项，保存后立即在申请页面生效</p>
      </div>
      <div class="header-actions">
        <el-button :icon="Refresh" @click="fetchConfig">刷新</el-button>
      </div>
    </div>

    <el-card shadow="never" class="config-card" v-loading="loading">
      <el-alert type="info" :closable="false" show-icon style="margin-bottom: 16px"
        title="以下选项以标签形式维护：输入新选项后按回车添加，点击标签上的 × 删除。数值选项需为正整数。" />
      <el-form label-position="top" class="config-form">
        <el-form-item label="CPU 核数选项">
          <el-select
            v-model="form.cpu_options"
            multiple
            filterable
            allow-create
            default-first-option
            placeholder="输入 CPU 核数后回车，例如 32"
            style="width: 100%"
            :disabled="!canEdit"
          >
            <el-option v-for="n in form.cpu_options" :key="n" :label="`${n} 核`" :value="n" />
          </el-select>
          <div class="field-tip">默认：1、2、4、8、16 核</div>
        </el-form-item>

        <el-form-item label="内存大小选项（GB）">
          <el-select
            v-model="form.memory_options"
            multiple
            filterable
            allow-create
            default-first-option
            placeholder="输入内存大小（GB）后回车，例如 32"
            style="width: 100%"
            :disabled="!canEdit"
          >
            <el-option v-for="n in form.memory_options" :key="n" :label="`${n} GB`" :value="n" />
          </el-select>
          <div class="field-tip">默认：1、2、4、8、16 GB</div>
        </el-form-item>

        <el-form-item label="存储容量选项（GB）">
          <el-select
            v-model="form.storage_options"
            multiple
            filterable
            allow-create
            default-first-option
            placeholder="输入存储容量（GB）后回车，例如 1000"
            style="width: 100%"
            :disabled="!canEdit"
          >
            <el-option v-for="n in form.storage_options" :key="n" :label="`${n} GB`" :value="n" />
          </el-select>
          <div class="field-tip">默认：10、20、50、100、500 GB；申请时支持添加多个“挂载点 + 容量”</div>
        </el-form-item>

        <el-form-item label="操作系统选项">
          <el-select
            v-model="form.os_options"
            multiple
            filterable
            allow-create
            default-first-option
            placeholder="输入操作系统名称后回车"
            style="width: 100%"
            :disabled="!canEdit"
          >
            <el-option v-for="o in form.os_options" :key="o" :label="o" :value="o" />
          </el-select>
          <div class="field-tip">默认：openEuler（欧拉）、Anolis（龙蜥）、Windows Server 2016</div>
        </el-form-item>

        <el-form-item label="虚拟机在业务系统中的角色">
          <div class="role-tags">
            <el-tag v-for="r in roleOptions" :key="r" size="small" effect="plain">{{ r }}</el-tag>
          </div>
          <div class="field-tip">角色选项为固定流程选项：前端、中间件、数据库、负载均衡、存储、安全、备份、监控、其他</div>
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="saving" :disabled="!canEdit" @click="saveConfig">保存配置</el-button>
          <el-button @click="resetDefault">恢复默认配置</el-button>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import api from '@/api'
import { useAuthStore } from '@/store/auth'

const authStore = useAuthStore()
const canEdit = computed(() => authStore.can('vm_apply_config', 'edit'))
const loading = ref(false)
const saving = ref(false)
const roleOptions = ref(['前端', '中间件', '数据库', '负载均衡', '存储', '安全', '备份', '监控', '其他'])
const defaults = {
  cpu_options: [1, 2, 4, 8, 16],
  memory_options: [1, 2, 4, 8, 16],
  storage_options: [10, 20, 50, 100, 500],
  os_options: ['openEuler（欧拉）', 'Anolis（龙蜥）', 'Windows Server 2016'],
}
const form = reactive({
  cpu_options: [...defaults.cpu_options],
  memory_options: [...defaults.memory_options],
  storage_options: [...defaults.storage_options],
  os_options: [...defaults.os_options],
})

function applyConfig(cfg) {
  form.cpu_options = [...(cfg?.cpu_options || defaults.cpu_options)]
  form.memory_options = [...(cfg?.memory_options || defaults.memory_options)]
  form.storage_options = [...(cfg?.storage_options || defaults.storage_options)]
  form.os_options = [...(cfg?.os_options || defaults.os_options)]
  if (Array.isArray(cfg?.role_options) && cfg.role_options.length) roleOptions.value = cfg.role_options
}

async function fetchConfig() {
  loading.value = true
  try {
    const { data } = await api.get('/ops/vm-apply-config')
    applyConfig(data.config || {})
    roleOptions.value = data.config?.role_options || roleOptions.value
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载配置失败')
  } finally {
    loading.value = false
  }
}

function normalizeNumberList(list, label) {
  const out = []
  for (const raw of list || []) {
    const n = Number(raw)
    if (!Number.isInteger(n) || n <= 0) {
      ElMessage.warning(`${label}选项必须为正整数：${raw}`)
      return null
    }
    if (!out.includes(n)) out.push(n)
  }
  if (!out.length) {
    ElMessage.warning(`${label}至少保留一个选项`)
    return null
  }
  return out.sort((a, b) => a - b)
}

async function saveConfig() {
  const cpu = normalizeNumberList(form.cpu_options, 'CPU 核数')
  if (!cpu) return
  const mem = normalizeNumberList(form.memory_options, '内存大小')
  if (!mem) return
  const storage = normalizeNumberList(form.storage_options, '存储容量')
  if (!storage) return
  const osList = (form.os_options || []).map(x => String(x).trim()).filter(Boolean)
  if (!osList.length) {
    ElMessage.warning('操作系统至少保留一个选项')
    return
  }
  saving.value = true
  try {
    const { data } = await api.put('/ops/vm-apply-config', {
      cpu_options: cpu,
      memory_options: mem,
      storage_options: storage,
      os_options: [...new Set(osList)],
    })
    applyConfig(data.config || {})
    ElMessage.success(data.message || '配置已保存')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

function resetDefault() {
  form.cpu_options = [...defaults.cpu_options]
  form.memory_options = [...defaults.memory_options]
  form.storage_options = [...defaults.storage_options]
  form.os_options = [...defaults.os_options]
  ElMessage.info('已恢复默认配置，点击“保存配置”后生效')
}

onMounted(fetchConfig)
</script>

<style scoped>
.vm-config-page { max-width: 960px; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
.page-header h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.config-card { border-radius: 10px; }
.config-form :deep(.el-form-item__label) { font-weight: 600; }
.field-tip { font-size: 12px; color: #909399; margin-top: 4px; line-height: 1.5; }
.role-tags { display: flex; flex-wrap: wrap; gap: 6px; }
@media (max-width: 700px) {
  .page-header { flex-direction: column; }
}
</style>
