import api from './index'

export function getPreference(key) {
  return api.get(`/preferences/${key}`).then(r => r.data)
}

export function savePreference(key, value) {
  return api.put(`/preferences/${key}`, { value }).then(r => r.data)
}
