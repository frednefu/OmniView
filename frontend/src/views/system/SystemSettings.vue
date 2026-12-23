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
          <el-button type="primary" :loading="saving" @click="handleSave">保存配置</el-button>
          <el-button @click="fetchConfig">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getTaskLinks, saveTaskLinks } from '@/api/task-overview'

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

onMounted(fetchConfig)
</script>

<style scoped>
.settings-page { max-width: 1100px; }
.page-header h2 { margin: 0 0 16px; font-size: 20px; font-weight: 600; }
.config-card { border-radius: 10px; }
.card-header { display: flex; flex-direction: column; gap: 4px; font-weight: 600; }
.card-header .tip { font-size: 12px; font-weight: 400; color: #909399; }
.field-tip { font-size: 12px; color: #909399; margin-top: 4px; line-height: 1.4; }
</style>
