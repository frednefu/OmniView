import api from './index'

export function getTaskOverview() {
  return api.get('/task-overview').then(r => r.data)
}

export function getPersonalOverview() {
  return api.get('/task-overview/personal').then(r => r.data)
}

export function getMyVMs(params) {
  return api.get('/task-overview/my-vms', { params }).then(r => r.data)
}

export function getMyVMDetail(params) {
  return api.get('/task-overview/vm-detail', { params }).then(r => r.data)
}

export function getTaskLinks() {
  return api.get('/task-overview/links').then(r => r.data)
}

export function saveTaskLinks(data) {
  return api.put('/task-overview/links', data).then(r => r.data)
}
