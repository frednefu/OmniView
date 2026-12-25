<template>
  <div class="perm-page">
    <div class="page-header">
      <h2>授权管理</h2>
      <div class="header-tip">查看/编辑/删除控制菜单操作（编辑含认领、撤销、注销等所有写操作，无编辑权限只能查询）；每个页面的数据统计与列表均按数据范围过滤：本人 &lt; 本部门(3级及以下部门子树) &lt; 本单位(2级单位及下级) &lt; 全校</div>
    </div>
    <div class="perm-layout">
      <el-card shadow="never" class="role-panel">
        <template #header><strong>角色列表</strong></template>
        <div v-loading="rolesLoading">
          <div v-for="r in roles" :key="r.id" class="role-item" :class="{ active: activeRole?.id === r.id }" @click="selectRole(r)">
            <div class="role-item-name">{{ r.name }}</div>
            <div class="role-item-code">{{ r.code }} · {{ r.user_count || 0 }} 人</div>
          </div>
        </div>
      </el-card>

      <el-card shadow="never" class="perm-panel" v-loading="permLoading">
        <template #header>
          <div class="panel-header">
            <div>
              <strong>{{ activeRole?.name || '请选择角色' }}</strong>
              <span v-if="activeRole" class="role-desc">{{ activeRole.description }}</span>
            </div>
            <el-button type="primary" :disabled="!activeRole || activeRole.code === 'admin' || !dirty" :loading="saving" @click="save">保存授权</el-button>
          </div>
        </template>
        <el-alert v-if="activeRole?.code === 'admin'" type="info" :closable="false" show-icon style="margin-bottom:12px"
          title="系统管理员角色固定拥有全部菜单权限与全校数据范围，无需配置。" />
        <div class="perm-toolbar" v-if="activeRole && activeRole.code !== 'admin'">
          <el-button size="small" @click="setAll(true)">全选查看</el-button>
          <el-button size="small" @click="setAll(false)">全部清空</el-button>
          <span class="scope-tip">提示：数据范围对拥有该菜单权限的角色生效，仪表盘与待办任务按范围统计，范围越小可见数据越少。</span>
        </div>
        <el-table :data="catalog" stripe size="small" max-height="calc(100vh - 270px)">
          <el-table-column prop="group" label="权限分组" width="120" />
          <el-table-column prop="name" label="授权统一名称" min-width="150" />
          <el-table-column prop="key" label="权限标识" min-width="150" />
          <el-table-column label="查看" width="64" align="center">
            <template #default="{ row }">
              <el-checkbox :model-value="!!editing[row.key]?.view" :disabled="readonly" @change="v => toggle(row.key, 'view', v)" />
            </template>
          </el-table-column>
          <el-table-column label="编辑" width="64" align="center">
            <template #default="{ row }">
              <el-checkbox :model-value="!!editing[row.key]?.edit" :disabled="readonly" @change="v => toggle(row.key, 'edit', v)" />
            </template>
          </el-table-column>
          <el-table-column label="删除" width="64" align="center">
            <template #default="{ row }">
              <el-checkbox :model-value="!!editing[row.key]?.delete" :disabled="readonly" @change="v => toggle(row.key, 'delete', v)" />
            </template>
          </el-table-column>
          <el-table-column label="数据范围" width="150">
            <template #default="{ row }">
              <el-select :model-value="editing[row.key]?.scope || 'self'" size="small" :disabled="readonly || !(editing[row.key]?.view || editing[row.key]?.edit || editing[row.key]?.delete)" @change="v => setScope(row.key, v)">
                <el-option label="本人" value="self" />
                <el-option label="本部门" value="dept" />
                <el-option label="本单位" value="unit" />
                <el-option label="全校" value="all" />
              </el-select>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getRoles, getPermissionCatalog, getRolePermissions, saveRolePermissions } from '@/api/rbac'

const roles = ref([])
const rolesLoading = ref(false)
const activeRole = ref(null)
const catalog = ref([])
const permLoading = ref(false)
const saving = ref(false)
const editing = reactive({})
const dirty = ref(false)

const readonly = computed(() => activeRole.value?.code === 'admin')

async function loadRoles() {
  rolesLoading.value = true
  try { roles.value = await getRoles() } finally { rolesLoading.value = false }
}

function resetEditing() {
  Object.keys(editing).forEach(k => delete editing[k])
  for (const p of catalog.value) {
    editing[p.key] = { view: false, edit: false, delete: false, scope: 'self' }
  }
  dirty.value = false
}

async function selectRole(role) {
  activeRole.value = role
  resetEditing()
  permLoading.value = true
  try {
    const res = await getRolePermissions(role.id)
    const data = res.permissions || {}
    for (const p of catalog.value) {
      const d = data[p.key]
      if (d) editing[p.key] = { view: !!d.view, edit: !!d.edit, delete: !!d.delete, scope: d.data_scope || 'self' }
      else if (role.code === 'admin') editing[p.key] = { view: true, edit: true, delete: true, scope: 'all' }
    }
    dirty.value = false
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载授权信息失败')
  } finally { permLoading.value = false }
}

function toggle(key, field, val) {
  if (!editing[key]) editing[key] = { view: false, edit: false, delete: false, scope: 'self' }
  const cur = editing[key]
  cur[field] = !!val
  if (field === 'view' && !val) {
    // 取消查看时，清空编辑/删除，保证只能查询或完全无权限
    cur.edit = false
    cur.delete = false
  }
  if (field === 'edit' && val) cur.view = true
  if (field === 'edit' && !val) cur.delete = false
  if (field === 'delete' && val) {
    // 删除属于编辑操作的一部分，必须同时具备编辑和查看权限
    cur.edit = true
    cur.view = true
  }
  dirty.value = true
}
function setScope(key, val) {
  if (!editing[key]) return
  editing[key].scope = val
  dirty.value = true
}
function setAll(val) {
  for (const p of catalog.value) {
    editing[p.key].view = val
    if (!val) { editing[p.key].edit = false; editing[p.key].delete = false }
  }
  dirty.value = true
}

async function save() {
  if (!activeRole.value) return
  const payload = catalog.value
    .map(p => ({
      permission_key: p.key,
      can_view: !!editing[p.key]?.view,
      can_edit: !!editing[p.key]?.edit,
      can_delete: !!editing[p.key]?.delete,
      data_scope: editing[p.key]?.scope || 'self',
    }))
    .filter(p => p.can_view || p.can_edit || p.can_delete)
  saving.value = true
  try {
    await saveRolePermissions(activeRole.value.id, payload)
    ElMessage.success('授权已保存')
    dirty.value = false
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally { saving.value = false }
}

onMounted(async () => {
  loadingInit()
})
async function loadingInit() {
  permLoading.value = true
  try {
    await loadRoles()
    const cat = await getPermissionCatalog()
    catalog.value = cat.items || []
    resetEditing()
    if (roles.value.length) await selectRole(roles.value[0])
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载权限目录失败')
  } finally { permLoading.value = false }
}
</script>

<style scoped>
.perm-page { max-width: 1400px; }
.page-header { display: flex; align-items: baseline; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
.page-header h2 { margin: 0; font-size: 20px; }
.header-tip { font-size: 12px; color: #909399; }
.perm-layout { display: flex; gap: 14px; align-items: flex-start; }
.role-panel { width: 250px; flex-shrink: 0; }
.role-item { padding: 10px 12px; border-radius: 8px; cursor: pointer; margin-bottom: 4px; border: 1px solid transparent; }
.role-item:hover { background: #f5f7fa; }
.role-item.active { background: #e6f5f4; border-color: var(--color-primary); }
.role-item-name { font-weight: 600; font-size: 13px; }
.role-item-code { font-size: 11px; color: #909399; margin-top: 2px; }
.perm-panel { flex: 1; min-width: 0; }
.panel-header { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.role-desc { font-size: 12px; color: #909399; margin-left: 10px; }
.perm-toolbar { display: flex; gap: 8px; align-items: center; margin-bottom: 10px; flex-wrap: wrap; }
.scope-tip { font-size: 12px; color: #909399; }
@media (max-width: 900px) {
  .perm-layout { flex-direction: column; }
  .role-panel { width: 100%; }
}
</style>
