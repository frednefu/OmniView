import api from './index'

export function getTaskOverview() {
  return api.get('/task-overview').then(r => r.data)
}

export function getPersonalOverview() {
  return api.get('/task-overview/personal').then(r => r.data)
}

export function getMyVMs(params) {
  return api.get('/my-assets/vms', { params }).then(r => r.data)
}

export function getMyVMDetail(params) {
  return api.get('/my-assets/vm-detail', { params }).then(r => r.data)
}

export function updateVMLocalRemark(data) {
  return api.put('/my-assets/vm-local-remark', data).then(r => r.data)
}

export function getMyVMAssets(params) {
  return api.get('/my-assets/vm-assets', { params }).then(r => r.data)
}

export function getMyAssetsSystems(params) {
  return api.get('/my-assets/systems', { params }).then(r => r.data)
}

export function getMyAssetsDomains(params) {
  return api.get('/my-assets/domains', { params }).then(r => r.data)
}

// 资产关联（复用 /monitor/link 关联数据）
export function getSystemAssets(systemId) {
  return api.get(`/monitor/systems/${systemId}/assets`).then(r => r.data)
}

export function searchLinkAssets(params) {
  return api.get('/monitor/search-assets', { params }).then(r => r.data)
}

export function addSystemAssets(systemId, assets) {
  return api.post(`/monitor/systems/${systemId}/assets`, { assets }).then(r => r.data)
}

export function updateSystemAsset(linkId, data) {
  return api.put(`/monitor/assets/${linkId}`, data).then(r => r.data)
}

export function deleteSystemAsset(linkId) {
  return api.delete(`/monitor/assets/${linkId}`).then(r => r.data)
}

export function getTaskLinks() {
  return api.get('/task-overview/links').then(r => r.data)
}

export function saveTaskLinks(data) {
  return api.put('/task-overview/links', data).then(r => r.data)
}

// 撤销认领（复用信息资产管理 / 信息系统维护接口）
export function revokeMyVM(vmId) {
  return api.post('/assets/revoke', { vm_ids: [vmId] }).then(r => r.data)
}

export function revokeMyDomain(domainName) {
  return api.post('/assets/domain-revoke', { domain_names: [domainName] }).then(r => r.data)
}

export function revokeMySystem(systemId) {
  return api.post('/info-systems/batch-revoke', { model: 'info_system', ids: [systemId] }).then(r => r.data)
}
