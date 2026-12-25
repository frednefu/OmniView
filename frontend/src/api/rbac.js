import api from './index'

export function getRoles() {
  return api.get('/rbac/roles').then(r => r.data.items || [])
}
export function createRole(data) {
  return api.post('/rbac/roles', data).then(r => r.data)
}
export function updateRole(id, data) {
  return api.put(`/rbac/roles/${id}`, data).then(r => r.data)
}
export function deleteRole(id) {
  return api.delete(`/rbac/roles/${id}`).then(r => r.data)
}
export function getPermissionCatalog() {
  return api.get('/rbac/catalog').then(r => r.data)
}
export function getRolePermissions(roleId) {
  return api.get(`/rbac/roles/${roleId}/permissions`).then(r => r.data)
}
export function saveRolePermissions(roleId, permissions) {
  return api.put(`/rbac/roles/${roleId}/permissions`, { permissions }).then(r => r.data)
}
