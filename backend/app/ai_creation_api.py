"""FastAPI router (/api/create/*) for AI viral copy creation."""
import json
import logging
import os
import threading
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import ai, ai_creation, ai_creation_store, transcription_auth
from .account_auth import current_user, require_user
from .errors import AccountError

log = logging.getLogger("freevideo.ai_creation")
router = APIRouter(prefix="/api/create", tags=["ai-creation"])

_rate_lock = threading.Lock()
_peer_hits: dict[str, list[float]] = {}

ModelIdLiteral = Literal[
    "deepseek",
    "gpt-6-sol",
    "gpt-6.1-sol",
    "gpt-6.2-sol",
    "gemini-3.8",
    "claude-sonnet-5-5",
]


class CreateViralReq(BaseModel):
    reference_text: str = Field(min_length=1, max_length=5000)
    model: ModelIdLiteral = "deepseek"
    platform: ai_creation.PlatformKey = "douyin"
    style: ai_creation.StyleKey = "rewrite"
    tone: ai_creation.ToneKey = "sharp"
    length: ai_creation.LengthKey = "500"
    instruction: str = Field(default="", max_length=1000)


def reset_limits() -> None:
    with _rate_lock:
        _peer_hits.clear()


def _check_rate_limit(request: Request, user_id: int) -> None:
    limit = int(os.getenv("AI_CREATION_RATE_LIMIT", "15"))
    peer = request.client.host if request.client else "unknown"
    key = f"{user_id}:{peer}"
    now = time.monotonic()
    with _rate_lock:
        for k in list(_peer_hits):
            _peer_hits[k] = [t for t in _peer_hits[k] if now - t < 60]
            if not _peer_hits[k]:
                del _peer_hits[k]
        hits = _peer_hits.get(key, [])
        if len(hits) >= limit:
            raise HTTPException(status_code=429, detail="创作请求过于频繁，请一分钟后再试")
        _peer_hits.setdefault(key, []).append(now)


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/models")
def list_creation_models(response: Response, user: dict | None = Depends(current_user)):
    response.headers["Cache-Control"] = "no-store"
    quota = None
    if user:
        try:
            quota = ai_creation_store.quota_summary(user["id"])
        except AccountError:
            quota = None
    return {
        "enabled": ai_creation.enabled(),
        "default_model": ai_creation.DEFAULT_MODEL_ID,
        "limits": ai_creation_store.plan_limits_map(),
        "models": ai_creation.list_models(),
        "quota": quota,
    }


@router.get("/quota", dependencies=[Depends(require_user)])
def get_creation_quota(response: Response, user: dict = Depends(require_user)):
    response.headers["Cache-Control"] = "no-store"
    return ai_creation_store.quota_summary(user["id"])


@router.post("/generate", dependencies=[Depends(require_user)])
def generate_viral_copy(
    req: CreateViralReq,
    request: Request,
    user: dict = Depends(require_user),
):
    transcription_auth.check_origin(request)

    cleaned_ref = req.reference_text.strip()
    if len(cleaned_ref) < 10:
        raise HTTPException(status_code=400, detail="参考文案内容过短，请输入至少 10 个有效字符")

    spec = ai_creation.get_model(req.model)
    if not ai_creation.model_available(spec):
        raise HTTPException(
            status_code=503,
            detail=f"当前大模型（{spec.label}）尚未启用，请联系管理员在 backend/.env 中配置 TOAPIS_API_KEY",
        )

    _check_rate_limit(request, user["id"])

    # Pre-flight DB check: enforces Pro-only model restriction & personal cycle quota BEFORE opening SSE stream.
    token = ai_creation_store.begin(user["id"], pro_only=spec.pro_only)

    def events():
        produced = False
        try:
            yield _sse(
                "meta",
                {
                    "model": spec.id,
                    "model_label": spec.label,
                    "platform": req.platform,
                    "style": req.style,
                    "tone": req.tone,
                    "length": req.length,
                },
            )
            yield _sse("status", f"正在调用 {spec.label} 构思爆款结构…")
            for delta in ai_creation.generate_viral_stream(
                reference_text=cleaned_ref,
                model_id=spec.id,
                platform=req.platform,
                style=req.style,
                tone=req.tone,
                length=req.length,
                instruction=req.instruction,
            ):
                if delta:
                    produced = True
                    yield _sse("delta", delta)
            if not produced:
                yield _sse("error", "大模型未返回有效内容，本次不扣除创作次数，请重试")
            else:
                yield _sse("done", True)
        except ai.AIDisabled as e:
            yield _sse("error", str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("generate_viral_copy failed for model=%s", spec.id)
            yield _sse("error", ai_creation.friendly_llm_error(e, refunded=not produced))
        finally:
            if not produced:
                try:
                    ai_creation_store.release(token)
                except Exception:  # noqa: BLE001
                    log.exception("Failed to release unused creation quota")

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
