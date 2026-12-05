/** Deterministic parser for structured viral copy Markdown output. */

const FENCE_WRAP_RE = /^```(?:markdown|md|text)?\s*\r?\n([\s\S]*?)\r?\n```\s*$/i

export function stripOuterFence(raw) {
  const text = String(raw || '').trim()
  const m = FENCE_WRAP_RE.exec(text)
  return m ? m[1].trim() : text
}

export function extractHashtags(text) {
  if (!text) return []
  const re = /#([^\s#，。！？、；：,.!?;:]+)/g
  const out = []
  const seen = new Set()
  let m
  while ((m = re.exec(text)) !== null) {
    const tag = m[1].trim()
    if (tag && !seen.has(tag)) {
      seen.add(tag)
      out.push(tag)
    }
  }
  return out
}

export function stripMarkdownFormatting(md) {
  return String(md || '')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/__([^_]+)__/g, '$1')
    .replace(/^>\s?/gm, '')
    .trim()
}

export function parseViralMarkdown(rawMarkdown) {
  const cleaned = stripOuterFence(rawMarkdown)
  if (!cleaned) {
    return {
      structured: false,
      titles: '',
      hook: '',
      script: '',
      ending: '',
      hashtags: [],
      pureScriptText: '',
      fullText: '',
    }
  }

  const lines = cleaned.split(/\r?\n/)
  const sections = []
  let current = null

  for (const line of lines) {
    const headingMatch = /^##\s+(.+?)\s*$/.exec(line)
    if (headingMatch) {
      if (current) sections.push(current)
      current = { heading: headingMatch[1].trim(), bodyLines: [] }
    } else if (current) {
      current.bodyLines.push(line)
    } else {
      current = { heading: '__preamble__', bodyLines: [line] }
    }
  }
  if (current) sections.push(current)

  let titles = ''
  let hook = ''
  let script = ''
  let ending = ''
  let matchedKnown = false

  for (const sec of sections) {
    const h = sec.heading
    const body = sec.bodyLines.join('\n').trim()
    if (!body) continue
    if (h === '__preamble__') continue
    if (/标题/.test(h) && !titles) {
      titles = body
      matchedKnown = true
    } else if (/钩子|前\s*3\s*秒|开场/.test(h) && !hook) {
      hook = body
      matchedKnown = true
    } else if (/脚本正文|口播正文|种草正文|正文脚本|正文内容|^正文$/.test(h) && !script) {
      script = body
      matchedKnown = true
    } else if (/互动|话题|结尾|标签/.test(h) && !ending) {
      ending = body
      matchedKnown = true
    }
  }

  const pureScriptText = script
    ? stripMarkdownFormatting(script)
    : (!matchedKnown ? stripMarkdownFormatting(cleaned) : '')

  return {
    structured: matchedKnown,
    titles,
    hook,
    script,
    ending,
    hashtags: extractHashtags(ending || cleaned),
    pureScriptText,
    fullText: cleaned,
  }
}
