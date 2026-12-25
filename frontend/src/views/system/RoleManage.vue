<template>
  <div class="role-page">
    <div class="page-header">
      <h2>角色管理</h2>
      <el-button type="primary" @click="openCreate"><el-icon><Plus /></el-icon>新增角色</el-button>
    </div>
    <el-alert type="info" :closable="false" show-icon style="margin-bottom:14px"
      title="默认内置 10 个角色（普通用户、系统管理员、单位管理员、部门管理员、网络管理员、虚拟机系统管理员、负载均衡管理员、域名系统管理员、安全管理员、备份管理员），可在「授权管理」中为各角色配置菜单与数据范围权限。" />
    <el-card shadow="never">
      <el-table :data="roles" v-loading="loading" stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="角色名称" min-width="160" />
        <el-table-column prop="code" label="角色编码" min-width="150" />
        <el-table-column prop="description" label="说明" min-width="240" show-overflow-tooltip />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag :type="row.is_builtin ? 'info' : 'success'" size="small">{{ row.is_builtin ? '内置' : '自定义' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="user_count" label="用户数" width="80" align="center" />
        <el-table-column label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :icon="Edit" size="small" @click="openEdit(row)" />
            <el-tooltip content="调配角色权限" placement="top">
              <el-button link type="success" :icon="Lock" size="small" @click="router.push('/sys/permissions')" />
            </el-tooltip>
            <el-tooltip :content="row.is_builtin ? '内置角色不可删除' : '删除'" placement="top">
              <el-button link type="danger" :icon="Delete" size="small" :disabled="row.is_builtin" @click="handleDelete(row)" />
            </el-tooltip>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dlg" :title="isEdit ? '编辑角色' : '新增角色'" width="480px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="角色名称" required>
          <el-input v-model="form.name" placeholder="如：审计管理员" />
        </el-form-item>
        <el-form-item label="角色编码" required>
          <el-input v-model="form.code" :disabled="isEdit" placeholder="字母/数字/下划线，如 audit_admin" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="form.description" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Edit, Delete, Lock } from '@element-plus/icons-vue'
import { getRoles, createRole, updateRole, deleteRole } from '@/api/rbac'

const router = useRouter()
const roles = ref([])
const loading = ref(false)
const dlg = ref(false)
const isEdit = ref(false)
const editId = ref(null)
const saving = ref(false)
const form = reactive({ name: '', code: '', description: '' })

async function load() {
  loading.value = true
  try { roles.value = await getRoles() } finally { loading.value = false }
}
function openCreate() {
  isEdit.value = false; editId.value = null
  Object.assign(form, { name: '', code: '', description: '' })
  dlg.value = true
}
function openEdit(row) {
  isEdit.value = true; editId.value = row.id
  Object.assign(form, { name: row.name, code: row.code, description: row.description || '' })
  dlg.value = true
}
async function save() {
  if (!form.name.trim() || !form.code.trim()) return ElMessage.warning('请填写角色名称和编码')
  saving.value = true
  try {
    if (isEdit.value) await updateRole(editId.value, { ...form })
    else await createRole({ ...form })
    ElMessage.success('保存成功')
    dlg.value = false
    await load()
  } catch (e) { ElMessage.error(e.response?.data?.detail || '保存失败') }
  finally { saving.value = false }
}
async function handleDelete(row) {
  try { await ElMessageBox.confirm(`确定删除角色「${row.name}」？`, '确认', { type: 'warning' }) } catch { return }
  try {
    await deleteRole(row.id)
    ElMessage.success('已删除')
    await load()
  } catch (e) { ElMessage.error(e.response?.data?.detail || '删除失败') }
}
onMounted(load)
</script>

<style scoped>
.role-page { max-width: 1200px; }
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.page-header h2 { margin: 0; font-size: 20px; }
</style>
