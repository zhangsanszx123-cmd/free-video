/** API client for AI viral copy creation (/api/create/*). */
import { getAuthSessionVersion, handleAuthRequired } from '../account.js'
import { streamLearnSSE } from '../learning/learnApi.js'

async function getJson(path, signal) {
  const sessionVersion = getAuthSessionVersion()
  const res = await fetch(path, { signal, cache: 'no-store' })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? '请求参数有误' : data.detail
    const err = new Error(detail || `请求失败（${res.status}）`)
    err.code = data.code
    err.status = res.status
    if (data.code === 'AUTH_REQUIRED') handleAuthRequired(sessionVersion)
    throw err
  }
  return data
}

export const creationApi = {
  config: (signal) => getJson('/api/create/models', signal),
  quota: (signal) => getJson('/api/create/quota', signal),
  generate: (body, onEvent, signal) => streamLearnSSE('/api/create/generate', body, onEvent, signal),
}
