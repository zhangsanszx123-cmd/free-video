import { computed, onScopeDispose, ref, watch } from 'vue'
import { api, fileUrl, pollJob } from '../api.js'

// Platform media URLs can be bound to the server's IP. Prepare a same-origin
// temporary file using the existing bounded download queue instead.
export function useDouyinPreview(getInfo) {
  const isDouyin = computed(() => getInfo()?.platform?.toLowerCase() === 'douyin')
  const url = ref('')
  const busy = ref(false)
  const error = ref('')
  let version = 0
  let stopped = false
  let stopPoll = null

  async function prepare() {
    if (!isDouyin.value || busy.value || stopped) return
    const current = ++version
    stopPoll?.()
    url.value = ''
    busy.value = true
    error.value = ''
    try {
      const job = await api.download({ url: getInfo().url, kind: 'video' })
      if (stopped || current !== version) return
      stopPoll = pollJob(job.id, (state) => {
        if (stopped || current !== version) return
        if (state.status === 'done' && state.ready) {
          url.value = fileUrl(job.id)
          busy.value = false
        } else if (state.status === 'error' || state.status === 'done') {
          error.value = state.error || '视频准备失败，请重试'
          busy.value = false
        }
      })
    } catch (e) {
      if (stopped || current !== version) return
      busy.value = false
      error.value = e.message || '视频准备失败，请重试'
    }
  }

  function failed() {
    if (isDouyin.value) error.value = '临时播放文件已失效或加载失败，请重新准备视频'
  }

  watch(() => [getInfo()?.url, isDouyin.value], () => {
    version++
    stopPoll?.()
    url.value = ''
    busy.value = false
    error.value = ''
    if (isDouyin.value) prepare()
  }, { immediate: true, flush: 'sync' })
  onScopeDispose(() => { stopped = true; version++; stopPoll?.() })
  return { isDouyin, url, busy, error, prepare, failed }
}
