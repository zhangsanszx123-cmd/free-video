<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import Icon from '../components/Icon.vue'
import { triggerDownload } from '../api.js'
import { account, openAuth } from '../account.js'
import { creationApi } from '../creation/creationApi.js'
import { parseViralMarkdown, stripMarkdownFormatting } from '../creation/parseViral.js'

const FALLBACK_MODELS = [
  { id: 'deepseek', label: 'DeepSeek', provider: 'DeepSeek', badge: '免费可用', desc: '极速中文改写 · 免费/Pro 通用', pro_only: false, available: true },
  { id: 'gpt-6-sol', label: 'GPT-6 Sol', provider: 'OpenAI', badge: 'PRO', desc: '经典旗舰创作 · 稳定高质', pro_only: true, available: true },
  { id: 'gpt-6.1-sol', label: 'GPT-6.1 Sol', provider: 'OpenAI', badge: 'PRO', desc: '深度逻辑重构 · 观点犀利', pro_only: true, available: true },
  { id: 'gpt-6.2-sol', label: 'GPT-6.2 Sol', provider: 'OpenAI', badge: 'PRO · 旗舰', desc: '最新旗舰推理 · 爆款逻辑极强', pro_only: true, available: true },
  { id: 'gemini-3.8', label: 'Gemini 3.8', provider: 'Google', badge: 'PRO', desc: '脑洞创意发散 · 多角度标题', pro_only: true, available: true },
  { id: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5', provider: 'Anthropic', badge: 'PRO', desc: '细腻去 AI 味 · 种草共鸣首选', pro_only: true, available: true },
]

const PLATFORMS = [
  { id: 'douyin', label: '抖音/快手口播' },
  { id: 'xiaohongshu', label: '小红书种草图文' },
  { id: 'bilibili', label: 'B站视频脚本' },
  { id: 'channels', label: '视频号/朋友圈' },
  { id: 'general', label: '通用爆款改写' },
]

const STYLES = [
  { id: 'rewrite', label: '爆款仿写去重' },
  { id: 'hook', label: '前3秒强钩子重构' },
  { id: 'expand', label: '深度二创扩写' },
  { id: 'condense', label: '干货金句提纯' },
]

const TONES = [
  { id: 'sharp', label: '犀利观点' },
  { id: 'pro', label: '专业干货' },
  { id: 'warm', label: '亲切走心' },
  { id: 'humor', label: '幽默接地气' },
  { id: 'story', label: '悬念故事' },
]

const LENGTHS = ['200', '300', '500', '800', '1000', '1200', '1500', '2000', '2500'].map((w) => ({
  id: w,
  label: `${w} 字以内`,
}))

const SAMPLES = [
  '很多人刚开始拍短视频，第一件事就是买几千块的相机、灯光和无线麦克风，结果吭哧吭哧拍了十条，播放量全卡在两百以内，心态直接崩了就把设备挂二手网站了。其实起号阶段最核心的根本不是画质，而是黄金前3秒能不能一句话戳中痛点把人留住，以及选题是不是目标受众每天真正在头疼的问题。先把手机架起来拍完第1条发出去，比研究半个月参数重要一百倍。',
  '以前我每天熬夜背单词、刷语法题，学了三年还是哑巴英语，看到外国人连一句完整的话都憋不出来。后来我彻底换了一个笨办法：每天只挑一段1分钟的生活口语视频，不看字幕盲听5遍，再逐句跟读模仿语音语调。坚持30天后，不仅听力突然打通了，开口说英语再也不用先在脑子里中译英了！',
]

const route = useRoute()
const resultSectionEl = useTemplateRef('result-section')

const models = ref(FALLBACK_MODELS)
const serviceEnabled = ref(true)
const planLimits = ref({ free: 3, monthly: 50, yearly: 60 })
const quota = ref(null)

const referenceText = ref('')
const selectedModel = ref('deepseek')
const platform = ref('douyin')
const style = ref('rewrite')
const tone = ref('sharp')
const length = ref('500')
const instruction = ref('')
let sampleIdx = 0

const checking = ref(false)
const loading = ref(false)
const statusText = ref('')
const errorText = ref('')
const markdown = ref('')
const meta = ref(null)
const toast = ref({ show: false, text: '', kind: 'ok' })

let disposed = false
let actionVersion = 0
let configCtrl = null
let streamCtrl = null
let toastTimer = null

watch([referenceText, selectedModel, platform, style, tone, length, instruction], () => {
  actionVersion++
  errorText.value = ''
}, { flush: 'sync' })

const currentModelObj = computed(() => models.value.find((m) => m.id === selectedModel.value) || models.value[0])
const isProUser = computed(() => Boolean(quota.value?.is_pro))
const proModelBlocked = computed(() => Boolean(
  account.loggedIn && quota.value && !quota.value.is_pro && currentModelObj.value?.pro_only
))
const trimmedLength = computed(() => referenceText.value.trim().length)
const canSubmit = computed(() => (
  !checking.value && !loading.value && serviceEnabled.value && trimmedLength.value >= 10 && !proModelBlocked.value
))

const parsed = computed(() => parseViralMarkdown(markdown.value))
const renderMd = (md) => DOMPurify.sanitize(marked.parse(String(md || '')))
const fullHtml = computed(() => renderMd(parsed.value.fullText))
const titlesHtml = computed(() => renderMd(parsed.value.titles))
const hookHtml = computed(() => renderMd(parsed.value.hook))
const scriptHtml = computed(() => renderMd(parsed.value.script || (!parsed.value.structured ? parsed.value.fullText : '')))
const endingHtml = computed(() => renderMd(parsed.value.ending))

const activePlatformLabel = computed(() => {
  const key = meta.value?.platform || platform.value
  return PLATFORMS.find((p) => p.id === key)?.label || '爆款创作'
})
const activeModelLabel = computed(() => meta.value?.model_label || currentModelObj.value?.label || 'DeepSeek')

function showToast(text, kind = 'ok') {
  clearTimeout(toastTimer)
  toast.value = { show: true, text, kind }
  toastTimer = setTimeout(() => { toast.value.show = false }, 2400)
}

function modelOptionText(m) {
  const tier = m.pro_only ? '👑 PRO' : '免费可用'
  return `${m.label}（${tier} · ${m.desc.split('·')[0].trim()}）`
}

async function loadConfig() {
  configCtrl?.abort()
  const ctrl = configCtrl = new AbortController()
  try {
    const data = await creationApi.config(ctrl.signal)
    if (disposed || configCtrl !== ctrl) return
    if (Array.isArray(data.models) && data.models.length) {
      models.value = data.models
    }
    serviceEnabled.value = data.enabled !== false
    if (data.limits) planLimits.value = data.limits
    quota.value = data.quota || null
    if (!models.value.some((m) => m.id === selectedModel.value)) {
      selectedModel.value = data.default_model || 'deepseek'
    }
  } catch (e) {
    if (!disposed && e.name !== 'AbortError') {
      /* Keep fallback models interactive; surface errors on explicit submit */
    }
  }
}

async function refreshQuotaOnly() {
  if (!account.loggedIn) {
    quota.value = null
    return
  }
  try {
    const q = await creationApi.quota()
    if (!disposed) quota.value = q
  } catch { /* ignore transient refresh errors */ }
}

function fillSample() {
  referenceText.value = SAMPLES[sampleIdx % SAMPLES.length]
  sampleIdx += 1
}

async function pasteClipboard() {
  try {
    const txt = await navigator.clipboard.readText()
    if (txt) referenceText.value = txt.slice(0, 5000)
    else showToast('剪贴板为空', 'err')
  } catch {
    showToast('浏览器未授权读取剪贴板，请使用 Ctrl+V 粘贴', 'err')
  }
}

function clearReference() {
  referenceText.value = ''
  errorText.value = ''
}

function switchToFreeModel() {
  selectedModel.value = 'deepseek'
}

function stopGeneration() {
  streamCtrl?.abort()
  streamCtrl = null
  loading.value = false
  statusText.value = '已停止生成'
}

async function executeGenerate() {
  if (loading.value) return
  const cleanRef = referenceText.value.trim()
  if (cleanRef.length < 10) {
    errorText.value = '参考文案内容过短，请输入至少 10 个有效字符'
    return
  }
  if (proModelBlocked.value) return

  loading.value = true
  errorText.value = ''
  statusText.value = '正在准备创作参数…'
  markdown.value = ''
  meta.value = null

  const ctrl = streamCtrl = new AbortController()
  await nextTick()
  resultSectionEl.value?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })

  try {
    await creationApi.generate(
      {
        reference_text: cleanRef,
        model: selectedModel.value,
        platform: platform.value,
        style: style.value,
        tone: tone.value,
        length: length.value,
        instruction: instruction.value.trim(),
      },
      (event, data) => {
        if (disposed || streamCtrl !== ctrl) return
        if (event === 'meta') meta.value = data
        else if (event === 'status') statusText.value = String(data || '')
        else if (event === 'delta') markdown.value += String(data || '')
        else if (event === 'error') errorText.value = String(data || '生成失败')
      },
      ctrl.signal,
    )
    if (!disposed && streamCtrl === ctrl) {
      await refreshQuotaOnly()
    }
  } catch (e) {
    if (!disposed && e.name !== 'AbortError') {
      errorText.value = e.message || 'AI 爆款文案生成失败，请稍后重试'
      await refreshQuotaOnly()
    }
  } finally {
    if (streamCtrl === ctrl) streamCtrl = null
    if (!disposed) {
      loading.value = false
      statusText.value = ''
    }
  }
}

async function submit() {
  if (disposed || checking.value || loading.value) return
  if (trimmedLength.value < 10) {
    errorText.value = '参考文案内容过短，请输入至少 10 个有效字符'
    return
  }
  const current = actionVersion
  const valid = () => !disposed && current === actionVersion
  checking.value = true
  try {
    await account.ensure()
    if (!valid()) return
    if (!account.loggedIn) {
      openAuth({
        notice: '登录后即可使用 AI 爆款文案创作（免费版每月可体验 3 次 DeepSeek）',
        onSuccess: async () => {
          if (!valid()) return
          await loadConfig()
          if (!valid() || proModelBlocked.value) return
          executeGenerate()
        },
      })
      return
    }
    if (!quota.value) {
      await refreshQuotaOnly()
      if (!valid()) return
    }
  } finally {
    if (!disposed) checking.value = false
  }
  if (proModelBlocked.value) return
  await executeGenerate()
}

async function copyContent(text, successMsg) {
  const val = String(text || '').trim()
  if (!val) return
  try {
    await navigator.clipboard.writeText(val)
    showToast(successMsg)
  } catch {
    showToast('复制失败，请手动选中复制', 'err')
  }
}

function exportContent(content, suffix, ext) {
  const val = String(content || '').trim()
  if (!val) return
  const plat = activePlatformLabel.value.replace(/[\\/:*?"<>|\s]+/g, '-')
  const filename = `AI爆款文案-${plat}-${suffix}.${ext}`
  const blob = new Blob([val], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  triggerDownload(url, filename)
  setTimeout(() => URL.revokeObjectURL(url), 1500)
  showToast(`已导出 ${filename}`)
}

function copyScriptOnly() {
  copyContent(parsed.value.pureScriptText, '已单独复制脚本正文，可直接粘贴到提词器或剪映')
}

function exportScriptTxt() {
  exportContent(parsed.value.pureScriptText, '脚本正文', 'txt')
}

function exportScriptMd() {
  const mdBody = (parsed.value.script || parsed.value.pureScriptText || '').trim()
  exportContent(mdBody, '脚本正文', 'md')
}

function copyFullPlan() {
  copyContent(parsed.value.fullText, '已复制整篇爆款方案')
}

function exportFullMd() {
  exportContent(parsed.value.fullText, '完整方案', 'md')
}

function exportFullTxt() {
  exportContent(stripMarkdownFormatting(parsed.value.fullText), '完整方案', 'txt')
}

watch(() => account.user?.id, (now, before) => {
  if (now === before) return
  streamCtrl?.abort()
  streamCtrl = null
  loading.value = false
  errorText.value = ''
  if (!now) {
    quota.value = null
    markdown.value = ''
    meta.value = null
    selectedModel.value = 'deepseek'
  } else {
    loadConfig()
  }
})

onMounted(async () => {
  if (typeof route.query.text === 'string' && route.query.text.trim()) {
    referenceText.value = route.query.text.trim().slice(0, 5000)
  }
  await account.ensure()
  if (!disposed) await loadConfig()
})

onUnmounted(() => {
  disposed = true
  configCtrl?.abort()
  streamCtrl?.abort()
  clearTimeout(toastTimer)
})
</script>

<template>
  <section class="hero-bg min-h-[78vh] py-10 sm:py-14">
    <!-- Toast -->
    <Transition
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="opacity-0 -translate-y-2"
      enter-to-class="opacity-100 translate-y-0"
      leave-active-class="transition duration-150 ease-in"
      leave-from-class="opacity-100"
      leave-to-class="opacity-0"
    >
      <div v-if="toast.show" role="status" class="fixed left-1/2 top-20 z-50 -translate-x-1/2 rounded-xl border px-4 py-2.5 text-sm font-semibold shadow-xl"
        :class="toast.kind === 'err' ? 'border-rose-200 bg-rose-50 text-rose-700' : 'border-emerald-200 bg-emerald-50 text-emerald-800'">
        {{ toast.text }}
      </div>
    </Transition>

    <div class="mx-auto max-w-4xl px-4 sm:px-6">
      <!-- Header & Live Quota Pill -->
      <header class="text-center">
        <div class="inline-flex flex-wrap items-center justify-center gap-2 rounded-full border border-indigo-100 bg-white/90 px-3.5 py-1.5 text-xs font-semibold text-slate-700 shadow-xs">
          <template v-if="account.loggedIn && quota">
            <span>📊 本期爆款创作剩余 <strong class="text-sm font-extrabold tabular-nums" :class="quota.remaining === 0 ? 'text-rose-600' : 'text-indigo-600'">{{ quota.remaining }}</strong> / {{ quota.limit }} 次（{{ quota.plan_name }}）</span>
            <RouterLink v-if="!quota.is_pro" to="/pricing" class="btn-gold rounded-full px-2.5 py-0.5 text-xs font-bold">
              开通 Pro 享 {{ planLimits.monthly }} 次 + 全模型
            </RouterLink>
            <RouterLink v-else-if="quota.plan === 'monthly'" to="/pricing" class="btn-gold rounded-full px-2.5 py-0.5 text-xs font-bold">
              升级年卡享 {{ planLimits.yearly }} 次
            </RouterLink>
          </template>
          <template v-else>
            <Icon name="sparkles" :size="14" class="text-indigo-600" />
            <span>免费用户每月 {{ planLimits.free }} 次 DeepSeek 创作 · Pro 月卡 {{ planLimits.monthly }} 次 / 年卡 {{ planLimits.yearly }} 次并解锁全部旗舰大模型</span>
          </template>
        </div>

        <h1 class="mt-4 text-3xl font-extrabold tracking-tight text-slate-950 sm:text-5xl">
          <span class="text-grad">AI 爆款文案创作</span>
        </h1>
        <p class="mx-auto mt-3 max-w-2xl text-sm leading-relaxed text-slate-600 sm:text-base">
          粘贴一段参考文案，点选平台与风格并选择大模型，直接在下方流式生成爆款标题、前 3 秒钩子与可独立复制导出的脚本正文。
        </p>
      </header>

      <!-- Service Disabled Notice -->
      <div v-if="!serviceEnabled" role="alert" class="mt-6 flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <Icon name="alert" :size="18" class="mt-0.5 shrink-0 text-amber-600" />
        <span>AI 爆款创作服务暂未启用，请联系管理员配置大模型密钥后再试。</span>
      </div>

      <!-- Upper Single-Column Configuration Card -->
      <div class="input-shell mt-7 rounded-[1.75rem] p-4 sm:p-6 md:p-7">
        <!-- 1. Large Reference Copy Input -->
        <div class="flex flex-wrap items-center justify-between gap-2">
          <label for="reference-copy-input" class="text-sm font-bold text-slate-900 sm:text-base">
            参考文案 / 素材原文
          </label>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" :disabled="loading" class="btn-ghost rounded-lg px-2.5 py-1.5 text-xs font-semibold disabled:opacity-50" @click="fillSample">
              填入示例
            </button>
            <button type="button" :disabled="loading" class="btn-ghost inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold disabled:opacity-50" @click="pasteClipboard">
              <Icon name="clipboard" :size="13" /> 一键粘贴
            </button>
            <button v-if="referenceText" type="button" :disabled="loading" class="btn-ghost rounded-lg px-2.5 py-1.5 text-xs font-semibold text-slate-500 disabled:opacity-50" @click="clearReference">
              清空
            </button>
          </div>
        </div>

        <textarea
          id="reference-copy-input"
          v-model="referenceText"
          :disabled="loading"
          rows="8"
          maxlength="5000"
          placeholder="在此粘贴参考爆款视频的口播逐字稿、小红书种草笔记正文、文章段落或产品核心卖点（至少 10 个字）…"
          class="input-control mt-2.5 min-h-[220px] w-full resize-y rounded-2xl p-4 text-sm leading-7 text-slate-900 placeholder-slate-400 sm:text-[15px]"
        ></textarea>

        <div class="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
          <span>提示：支持在首页提取视频字幕文案后粘贴至此，自动去重改写为全新爆款结构</span>
          <span class="tabular-nums" :class="trimmedLength > 0 && trimmedLength < 10 ? 'text-amber-600 font-semibold' : ''">
            {{ referenceText.length }} / 5000 字
          </span>
        </div>

        <!-- 2. Creation Options -->
        <div class="mt-5 space-y-3.5 border-t border-slate-200/80 pt-5">
          <!-- Platform -->
          <div class="grid grid-cols-1 items-start gap-2 sm:grid-cols-[84px_1fr] sm:items-center">
            <span class="text-xs font-bold text-slate-700 sm:text-sm">目标平台</span>
            <div class="flex flex-wrap gap-2" role="radiogroup" aria-label="目标平台">
              <button v-for="item in PLATFORMS" :key="item.id" type="button" role="radio" :aria-checked="platform === item.id" :disabled="loading"
                class="rounded-full border px-3.5 py-1.5 text-xs font-semibold transition sm:text-sm disabled:opacity-60"
                :class="platform === item.id ? 'border-indigo-600 bg-indigo-600 text-white shadow-sm shadow-indigo-500/30' : 'border-slate-200 bg-white text-slate-600 hover:border-indigo-300 hover:text-indigo-600'"
                @click="platform = item.id">
                {{ item.label }}
              </button>
            </div>
          </div>

          <!-- Style -->
          <div class="grid grid-cols-1 items-start gap-2 sm:grid-cols-[84px_1fr] sm:items-center">
            <span class="text-xs font-bold text-slate-700 sm:text-sm">创作方式</span>
            <div class="flex flex-wrap gap-2" role="radiogroup" aria-label="创作方式">
              <button v-for="item in STYLES" :key="item.id" type="button" role="radio" :aria-checked="style === item.id" :disabled="loading"
                class="rounded-full border px-3.5 py-1.5 text-xs font-semibold transition sm:text-sm disabled:opacity-60"
                :class="style === item.id ? 'border-indigo-600 bg-indigo-600 text-white shadow-sm shadow-indigo-500/30' : 'border-slate-200 bg-white text-slate-600 hover:border-indigo-300 hover:text-indigo-600'"
                @click="style = item.id">
                {{ item.label }}
              </button>
            </div>
          </div>

          <!-- Tone -->
          <div class="grid grid-cols-1 items-start gap-2 sm:grid-cols-[84px_1fr] sm:items-center">
            <span class="text-xs font-bold text-slate-700 sm:text-sm">语气风格</span>
            <div class="flex flex-wrap gap-2" role="radiogroup" aria-label="语气风格">
              <button v-for="item in TONES" :key="item.id" type="button" role="radio" :aria-checked="tone === item.id" :disabled="loading"
                class="rounded-full border px-3.5 py-1.5 text-xs font-semibold transition sm:text-sm disabled:opacity-60"
                :class="tone === item.id ? 'border-indigo-600 bg-indigo-600 text-white shadow-sm shadow-indigo-500/30' : 'border-slate-200 bg-white text-slate-600 hover:border-indigo-300 hover:text-indigo-600'"
                @click="tone = item.id">
                {{ item.label }}
              </button>
            </div>
          </div>

          <!-- Length Dropdown -->
          <div class="grid grid-cols-1 items-start gap-2 sm:grid-cols-[84px_1fr] sm:items-center">
            <label for="target-length-select" class="text-xs font-bold text-slate-700 sm:text-sm">目标篇幅</label>
            <div class="relative w-full sm:max-w-xs">
              <select
                id="target-length-select"
                v-model="length"
                :disabled="loading"
                class="input-control min-h-11 w-full appearance-none rounded-xl pl-3.5 pr-10 text-sm font-semibold text-slate-900"
              >
                <option v-for="item in LENGTHS" :key="item.id" :value="item.id">
                  {{ item.label }}
                </option>
              </select>
              <Icon name="chevron" :size="16" class="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
            </div>
          </div>

          <!-- Extra Instruction (3-row multiline textarea, up to 1000 chars) -->
          <div class="grid grid-cols-1 items-start gap-2 sm:grid-cols-[84px_1fr]">
            <label for="extra-instruction-input" class="text-xs font-bold text-slate-700 sm:pt-2.5 sm:text-sm">补充要求</label>
            <div>
              <textarea
                id="extra-instruction-input"
                v-model="instruction"
                :disabled="loading"
                rows="3"
                maxlength="1000"
                placeholder="选填：如 1. 第一句话直接抛出反常识观点；2. 面向职场新人、突出零成本实操、避免焦虑词等"
                class="input-control min-h-[92px] w-full resize-y rounded-xl px-3.5 py-2.5 text-sm leading-6 text-slate-800 placeholder-slate-400"
              ></textarea>
              <div class="mt-1 flex justify-end text-xs tabular-nums text-slate-400">
                {{ instruction.length }} / 1000 字
              </div>
            </div>
          </div>
        </div>

        <!-- 3. Bottom Action Bar: Model Dropdown + Submit Button -->
        <div class="mt-5 flex flex-col gap-3 border-t border-slate-200/80 pt-5 sm:flex-row sm:items-center sm:justify-between">
          <div class="flex flex-col gap-1.5 sm:flex-row sm:items-center sm:gap-3 sm:flex-1">
            <label for="creation-model-select" class="shrink-0 text-xs font-bold text-slate-700 sm:text-sm">
              选择大模型
            </label>
            <div class="relative w-full sm:max-w-sm">
              <select
                id="creation-model-select"
                v-model="selectedModel"
                :disabled="loading"
                class="input-control min-h-12 w-full appearance-none rounded-xl pl-3.5 pr-10 text-sm font-bold text-slate-900"
              >
                <option v-for="m in models" :key="m.id" :value="m.id">
                  {{ modelOptionText(m) }}
                </option>
              </select>
              <Icon name="chevron" :size="16" class="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
            </div>
          </div>

          <button
            v-if="loading"
            type="button"
            class="inline-flex min-h-12 items-center justify-center gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-7 text-sm font-bold text-rose-700 transition hover:bg-rose-100 sm:text-base"
            @click="stopGeneration"
          >
            <Icon name="x" :size="17" /> 停止生成
          </button>
          <button
            v-else
            type="button"
            :disabled="!canSubmit"
            class="btn-primary inline-flex min-h-12 items-center justify-center gap-2 rounded-2xl px-8 text-sm font-extrabold sm:text-base"
            @click="submit"
          >
            <Icon :name="checking ? 'loader' : 'sparkles'" :size="18" :class="{ 'animate-spin': checking }" />
            <span>{{ checking ? '正在检查登录状态…' : '一键生成爆款文案' }}</span>
          </button>
        </div>

        <!-- Free User Selecting PRO Model Upgrade Banner -->
        <div v-if="proModelBlocked" role="region" aria-label="Pro 专属模型提示"
          class="mt-4 flex flex-col justify-between gap-3 rounded-2xl border border-amber-300 bg-gradient-to-r from-amber-50 to-orange-50 p-4 text-sm text-amber-950 sm:flex-row sm:items-center">
          <div class="leading-6">
            <p class="font-bold">👑 「{{ currentModelObj?.label }}」为 Pro 会员专属旗舰模型</p>
            <p class="mt-0.5 text-xs text-amber-900/90 sm:text-sm">
              免费用户可切换使用 <b>DeepSeek</b>（每月 {{ planLimits.free }} 次）；升级 Pro 月卡享 {{ planLimits.monthly }} 次/月、年卡享 {{ planLimits.yearly }} 次/月并解锁全部 6 款大模型。
            </p>
          </div>
          <div class="flex shrink-0 flex-wrap items-center gap-2">
            <button type="button" class="rounded-xl border border-amber-300 bg-white px-3 py-2 text-xs font-bold text-amber-900 hover:bg-amber-100/60" @click="switchToFreeModel">
              切回 DeepSeek
            </button>
            <RouterLink to="/pricing" class="btn-gold inline-flex items-center gap-1 rounded-xl px-4 py-2 text-xs font-extrabold">
              <Icon name="crown" :size="14" /> 立即升级 Pro →
            </RouterLink>
          </div>
        </div>

        <!-- Error Alert -->
        <div v-if="errorText" role="alert" class="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">
          <div class="flex items-start gap-2">
            <Icon name="alert" :size="17" class="mt-0.5 shrink-0" />
            <span>{{ errorText }}</span>
          </div>
          <RouterLink v-if="errorText.includes('定价页') || errorText.includes('升级')" to="/pricing" class="shrink-0 font-bold text-indigo-700 underline">
            查看会员套餐 →
          </RouterLink>
        </div>
      </div>

      <!-- Lower Streaming Result Card (Directly Below) -->
      <section
        v-if="loading || markdown"
        ref="result-section"
        aria-label="爆款文案生成结果"
        class="mt-6 rounded-[1.75rem] border border-slate-200/90 bg-white p-5 shadow-[0_20px_60px_-34px_rgba(15,23,42,0.22)] sm:p-7"
      >
        <!-- Top Overall Result Toolbar -->
        <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
          <div class="flex flex-wrap items-center gap-2.5">
            <h2 class="text-lg font-extrabold text-slate-950 sm:text-xl">生成结果</h2>
            <span class="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-3 py-0.5 text-xs font-bold text-indigo-700">
              ⚡ {{ activeModelLabel }} · {{ activePlatformLabel }}
            </span>
            <span v-if="loading" class="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600">
              <Icon name="loader" :size="14" class="animate-spin" /> {{ statusText || '正在流式创作中…' }}
            </span>
          </div>

          <div v-if="markdown && !loading" class="flex flex-wrap items-center gap-2">
            <button type="button" class="btn-ghost inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold" @click="copyFullPlan">
              <Icon name="copy" :size="14" /> 复制整篇方案
            </button>
            <button type="button" class="btn-ghost inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold" @click="exportFullMd">
              <Icon name="download" :size="14" /> 导出整篇 MD
            </button>
            <button type="button" class="btn-ghost inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold" @click="exportFullTxt">
              <Icon name="download" :size="14" /> 导出整篇 TXT
            </button>
            <button type="button" class="btn-ghost inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold text-indigo-600" @click="submit">
              <Icon name="refresh" :size="14" /> 重新生成
            </button>
          </div>
        </div>

        <!-- Structured View (Titles + Hook + Standalone Script Card + Ending) -->
        <div v-if="parsed.structured" class="mt-5 space-y-5">
          <!-- 1. Viral Titles -->
          <section v-if="parsed.titles" class="rounded-2xl border border-slate-200/80 bg-slate-50/70 p-4 sm:p-5">
            <div class="mb-2.5 flex items-center justify-between gap-2">
              <h3 class="text-sm font-extrabold text-slate-900 sm:text-base">🔥 爆款备选标题</h3>
              <button type="button" class="btn-ghost rounded-lg px-2.5 py-1 text-xs font-semibold"
                @click="copyContent(stripMarkdownFormatting(parsed.titles), '备选标题已复制')">
                复制标题
              </button>
            </div>
            <div class="prose-ai text-sm text-slate-800" v-html="titlesHtml"></div>
          </section>

          <!-- 2. Golden 3s Hook -->
          <section v-if="parsed.hook">
            <div class="mb-2 flex items-center justify-between gap-2">
              <h3 class="text-sm font-extrabold text-slate-900 sm:text-base">⚡ 黄金前 3 秒留人钩子</h3>
              <button type="button" class="btn-ghost rounded-lg px-2.5 py-1 text-xs font-semibold"
                @click="copyContent(stripMarkdownFormatting(parsed.hook), '前3秒钩子已复制')">
                复制钩子
              </button>
            </div>
            <div class="rounded-xl border-l-4 border-amber-500 bg-gradient-to-r from-amber-50 to-yellow-50/60 px-4 py-3 text-sm font-bold leading-7 text-amber-950" v-html="hookHtml"></div>
          </section>

          <!-- 3. STANDALONE SCRIPT BODY CARD (独立复制 & 导出 TXT/MD) -->
          <section v-if="parsed.script" aria-label="脚本正文专属区"
            class="rounded-2xl border-2 border-indigo-200 bg-gradient-to-b from-indigo-50/50 via-white to-white p-4 shadow-sm sm:p-6">
            <div class="flex flex-wrap items-center justify-between gap-3 border-b border-dashed border-indigo-200 pb-3.5">
              <div class="flex flex-wrap items-center gap-2">
                <h3 class="text-base font-extrabold text-indigo-950">🎬 脚本正文</h3>
                <span class="rounded-md bg-indigo-100/80 px-2 py-0.5 text-xs font-semibold text-indigo-700">
                  纯正文稿 · 可直接放入提词器或发布框
                </span>
              </div>

              <div class="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  :disabled="!parsed.pureScriptText"
                  class="inline-flex min-h-9 items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-1.5 text-xs font-bold text-white shadow-sm shadow-indigo-600/25 transition hover:bg-indigo-500 disabled:opacity-50"
                  @click="copyScriptOnly"
                >
                  <Icon name="copy" :size="14" /> 复制正文
                </button>
                <button
                  type="button"
                  :disabled="!parsed.pureScriptText"
                  class="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-indigo-200 bg-white px-3 py-1.5 text-xs font-bold text-indigo-700 transition hover:bg-indigo-50 disabled:opacity-50"
                  @click="exportScriptTxt"
                >
                  <Icon name="download" :size="14" /> 导出正文 TXT
                </button>
                <button
                  type="button"
                  :disabled="!parsed.pureScriptText"
                  class="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-indigo-200 bg-white px-3 py-1.5 text-xs font-bold text-indigo-700 transition hover:bg-indigo-50 disabled:opacity-50"
                  @click="exportScriptMd"
                >
                  <Icon name="download" :size="14" /> 导出正文 MD
                </button>
              </div>
            </div>

            <div class="prose-ai mt-4 text-[15px] leading-8 text-slate-800" v-html="scriptHtml"></div>
          </section>

          <!-- 4. Ending CTA & Hashtags -->
          <section v-if="parsed.ending" class="rounded-2xl border border-slate-200/80 bg-slate-50/50 p-4 sm:p-5">
            <div class="mb-2 flex items-center justify-between gap-2">
              <h3 class="text-sm font-extrabold text-slate-900 sm:text-base">💬 结尾互动引导 & 推荐话题</h3>
              <button v-if="parsed.hashtags.length" type="button" class="btn-ghost rounded-lg px-2.5 py-1 text-xs font-semibold"
                @click="copyContent(parsed.hashtags.map((t) => `#${t}`).join(' '), '已复制全部推荐话题')">
                复制全部话题
              </button>
            </div>
            <div class="prose-ai text-sm text-slate-700" v-html="endingHtml"></div>
            <div v-if="parsed.hashtags.length" class="mt-3 flex flex-wrap gap-2">
              <button v-for="tag in parsed.hashtags" :key="tag" type="button"
                class="rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-600 transition hover:bg-indigo-100"
                @click="copyContent(`#${tag}`, `已复制话题 #${tag}`)">
                #{{ tag }}
              </button>
            </div>
          </section>
        </div>

        <!-- Fallback Unstructured / Early Stream View (still includes standalone script actions!) -->
        <div v-else-if="markdown" class="mt-5">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-indigo-50/70 px-3.5 py-2.5">
            <span class="text-xs font-bold text-indigo-900">🎬 脚本正文内容</span>
            <div class="flex flex-wrap gap-2">
              <button type="button" class="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-bold text-white" @click="copyScriptOnly">复制正文</button>
              <button type="button" class="rounded-lg border border-indigo-200 bg-white px-2.5 py-1 text-xs font-bold text-indigo-700" @click="exportScriptTxt">导出正文 TXT</button>
              <button type="button" class="rounded-lg border border-indigo-200 bg-white px-2.5 py-1 text-xs font-bold text-indigo-700" @click="exportScriptMd">导出正文 MD</button>
            </div>
          </div>
          <div class="prose-ai text-sm leading-7 text-slate-800 sm:text-[15px]" v-html="fullHtml"></div>
        </div>
      </section>
    </div>
  </section>
</template>
