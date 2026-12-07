"""Qwen3-ASR-Flash-Filetrans async HTTP adapter (submit task_id + poll result)."""
import json
import math
from urllib.parse import quote, urlparse

import httpx

from . import config
from .errors import TranscriptionError
from .subtitles import Cue, timestamp_from_ms


def _word_cues_for_sentence(sentence: dict, s_start: int, s_end: int, s_text: str) -> list[Cue] | None:
    """Split a long sentence into readable clause cues using word timestamps when aligned."""
    words = sentence.get("words")
    if not isinstance(words, list) or not words:
        return None
    aligned = []
    pos = 0
    prev_start = s_start
    for word in words:
        if not isinstance(word, dict):
            return None
        w_start, w_end = word.get("begin_time"), word.get("end_time")
        w_text = word.get("text")
        punct = word.get("punctuation") or ""
        if (type(w_start) is not int or type(w_end) is not int or w_start < 0 or w_end < w_start
                or w_start < prev_start or not isinstance(w_text, str) or not isinstance(punct, str)):
            return None
        prev_start = w_start
        token = w_text + punct
        if not token:
            continue
        # Preserve any inter-word spaces present in the sentence text (e.g. English / mixed tokens).
        prefix = ""
        while pos < len(s_text) and s_text[pos].isspace() and not token[0].isspace():
            prefix += s_text[pos]
            pos += 1
        if s_text[pos:pos + len(token)] != token:
            return None
        pos += len(token)
        aligned.append((w_start, w_end, prefix + token, bool(punct.strip())))
    if s_text[pos:].strip() or not aligned:
        return None

    cues: list[Cue] = []
    group: list[tuple[int, int, str]] = []

    def flush():
        if not group:
            return
        text = "".join(item[2] for item in group).strip()
        if text:
            start_ms = group[0][0]
            end_ms = max(group[-1][1], start_ms + 80)
            if s_end > start_ms:
                end_ms = min(max(end_ms, group[-1][1]), max(s_end, end_ms))
            cues.append(Cue(timestamp_from_ms(start_ms), timestamp_from_ms(end_ms), text))
        group.clear()

    for w_start, w_end, piece, has_punct in aligned:
        current_len = sum(len(item[2]) for item in group)
        if group and (current_len + len(piece) > 36 or max(w_end, w_start) - group[0][0] > 8000):
            flush()
        group.append((w_start, w_end, piece))
        if has_punct and sum(len(item[2]) for item in group) >= 12:
            flush()
    flush()
    return cues or None


def normalize_qwen_transcript(data: dict) -> tuple[list[Cue], str | None]:
    if not isinstance(data, dict):
        raise TranscriptionError("INVALID_RESULT", "识别结果格式无效")
    sentences = [s for t in data.get("transcripts", []) if isinstance(t, dict) and t.get("channel_id", 0) == 0
                 for s in (t.get("sentences") or [])]
    cues: list[Cue] = []
    language: str | None = None
    previous = -1
    for sentence in sentences:
        if not isinstance(sentence, dict):
            raise TranscriptionError("INVALID_RESULT", "识别结果句子格式无效")
        if language is None and isinstance(sentence.get("language"), str) and sentence["language"].strip():
            language = sentence["language"].strip()
        text = sentence.get("text", "")
        if not isinstance(text, str):
            raise TranscriptionError("INVALID_RESULT", "识别结果文字格式无效")
        if not text.strip():
            continue
        start, end = sentence.get("begin_time"), sentence.get("end_time")
        if (type(start) is not int or type(end) is not int or start < 0 or end < start or start < previous):
            raise TranscriptionError("INVALID_RESULT", "识别结果时间轴无效，请联系管理员")
        previous = start
        word_cues = _word_cues_for_sentence(sentence, start, end, text)
        if word_cues:
            cues.extend(word_cues)
        else:
            cues.append(Cue(timestamp_from_ms(start), timestamp_from_ms(max(end, start + 80)), text.strip()))
    return cues, language


class QwenFiletrans:
    """DashScope async HTTP API for qwen3-asr-flash-filetrans; never auto-retries submissions."""
    @staticmethod
    def configured() -> bool:
        return bool(config.DASHSCOPE_API_KEY and config.DASHSCOPE_BASE_URL.startswith("https://"))

    def _request(self, method: str, path: str, *, extra_headers: dict | None = None, **kwargs) -> dict:
        headers = {"Authorization": f"Bearer {config.DASHSCOPE_API_KEY}"}
        if extra_headers:
            headers.update(extra_headers)
        try:
            response = httpx.request(method, config.DASHSCOPE_BASE_URL + path,
                                     headers=headers, timeout=30, **kwargs)
        except httpx.HTTPError:
            raise TranscriptionError("CLOUD_NETWORK", "连接识别服务失败，请稍后查询任务状态", True) from None
        if response.status_code >= 500 or response.status_code == 408:
            raise TranscriptionError("CLOUD_NETWORK", "识别服务暂时不可用，请稍后查询", True)
        if response.status_code in (401, 403):
            raise TranscriptionError("CLOUD_AUTH", "识别服务鉴权失败，请管理员检查百炼配置")
        if response.status_code == 429:
            raise TranscriptionError("CLOUD_LIMIT", "识别服务请求限流，请稍后重试", True)
        if not response.is_success:
            raise TranscriptionError("CLOUD_REJECTED", "识别服务拒绝了请求，请检查模型、地域和音频配置")
        try:
            return response.json()
        except ValueError:
            raise TranscriptionError("CLOUD_NETWORK", "识别服务返回异常，暂无法确认任务状态", True) from None

    def submit(self, audio_url: str) -> str:
        headers = {"X-DashScope-Async": "enable"}
        if audio_url.startswith("oss://"):
            headers["X-DashScope-OssResourceResolve"] = "enable"
        data = self._request("POST", "/services/audio/asr/transcription", extra_headers=headers, json={
            "model": config.ASR_MODEL,
            "input": {"file_url": audio_url},
            "parameters": {
                "channel_id": [0],
                "enable_itn": False,
                "enable_words": True,
            },
        })
        task_id = (data.get("output") or {}).get("task_id")
        if not isinstance(task_id, str) or not task_id or len(task_id) > 200:
            raise TranscriptionError("CLOUD_NETWORK", "识别任务提交状态不明，已保留额度，请管理员核对")
        return task_id

    def query(self, task_id: str):
        from .asr import Recognition

        data = self._request("GET", "/tasks/" + quote(task_id, safe=""))
        output = data.get("output") or {}
        status = output.get("task_status")
        usage = data.get("usage") or {}
        duration = usage.get("seconds") if "seconds" in usage else usage.get("duration")
        if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
            duration = None
        if status in ("PENDING", "RUNNING"):
            return Recognition(status)
        if status in ("FAILED", "CANCELED"):
            return Recognition("FAILED", duration=duration)
        if status != "SUCCEEDED":
            raise TranscriptionError("CLOUD_NETWORK", "无法确认云端任务状态，请管理员核对", True)

        result_obj = output.get("result")
        if not isinstance(result_obj, dict):
            results = output.get("results") or []
            if not results or not isinstance(results[0], dict) or results[0].get("subtask_status", "SUCCEEDED") != "SUCCEEDED":
                return Recognition("FAILED", duration=duration)
            result_obj = results[0]
        elif result_obj.get("subtask_status", "SUCCEEDED") != "SUCCEEDED":
            return Recognition("FAILED", duration=duration)

        # Result URLs are service-supplied and pre-signed; upgrade to HTTPS and never log them.
        url = result_obj.get("transcription_url", "")
        parsed = urlparse(url)
        if parsed.scheme not in ("https", "http") or not parsed.hostname or not parsed.hostname.endswith(".aliyuncs.com"):
            raise TranscriptionError("INVALID_RESULT", "识别结果地址无效")
        if parsed.scheme == "http":
            url = "https://" + url[len("http://"):]
        try:
            with httpx.stream("GET", url, timeout=30, follow_redirects=False) as response:
                response.raise_for_status()
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > 20 * 1024 * 1024:
                        raise TranscriptionError("INVALID_RESULT", "识别结果超过大小限制")
            cues, language = normalize_qwen_transcript(json.loads(content))
        except TranscriptionError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise TranscriptionError("RESULT_DOWNLOAD", "识别已完成，但结果获取失败，请稍后查询", True) from None
        return Recognition("SUCCEEDED", cues=cues, duration=duration, language=language)
