"""Temporary audio uploads: private OSS bucket (optional) or DashScope temporary upload space."""
from pathlib import Path
import re
from urllib.parse import urlparse

import httpx

from . import config
from .errors import TranscriptionError

_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")


def oss_configured() -> bool:
    return bool(config.OSS_BUCKET and config.OSS_ACCESS_KEY_ID and config.OSS_ACCESS_KEY_SECRET
                and config.OSS_URL_TTL >= config.ASR_TIMEOUT + 300)


class TemporaryStorage:
    """Private temporary OSS objects. Use the official SDK, V4 signing, no public ACL."""
    def __init__(self):
        import oss2
        from oss2.credentials import StaticCredentialsProvider
        provider = StaticCredentialsProvider(config.OSS_ACCESS_KEY_ID, config.OSS_ACCESS_KEY_SECRET,
                                             config.OSS_SECURITY_TOKEN)
        auth = oss2.ProviderAuthV4(provider)
        self.bucket = oss2.Bucket(auth, config.OSS_ENDPOINT, config.OSS_BUCKET,
                                  region=config.OSS_REGION, connect_timeout=30)

    def upload(self, key: str, path: Path) -> str:
        self._validate(key)
        try:
            # Explicit private ACL, even if an operator accidentally selected a public bucket.
            self.bucket.put_object_from_file(key, str(path), headers={"x-oss-object-acl": "private"})
            return self.bucket.sign_url("GET", key, config.OSS_URL_TTL, slash_safe=True)
        except Exception:
            raise TranscriptionError("UPLOAD_FAILED", "临时音频上传失败，请检查 OSS 配置或稍后重试", True) from None

    def delete(self, key: str):
        self._validate(key)
        self.bucket.delete_object(key)

    @staticmethod
    def _validate(key):
        if not key.startswith(config.OSS_PREFIX) or ".." in key or "\\" in key:
            raise ValueError("invalid temporary object key")


class DashScopeStorage:
    """Key-only binary upload to DashScope's 48h temporary space (`oss://dashscope-instant/...`)."""
    def upload(self, key: str, path: Path) -> str:
        name = Path(key).name
        if not name or not _SAFE_NAME.match(name) or ".." in name:
            raise ValueError("invalid temporary audio filename")
        try:
            policy_resp = httpx.get(
                config.DASHSCOPE_BASE_URL + "/uploads",
                params={"action": "getPolicy", "model": config.ASR_MODEL},
                headers={"Authorization": f"Bearer {config.DASHSCOPE_API_KEY}"},
                timeout=30,
            )
        except httpx.HTTPError:
            raise TranscriptionError("UPLOAD_FAILED", "连接百炼临时上传服务失败，请稍后重试", True) from None
        if policy_resp.status_code in (401, 403):
            raise TranscriptionError("CLOUD_AUTH", "识别服务鉴权失败，请管理员检查百炼配置")
        if policy_resp.status_code == 429:
            raise TranscriptionError("CLOUD_LIMIT", "识别服务请求限流，请稍后重试", True)
        if not policy_resp.is_success:
            raise TranscriptionError("UPLOAD_FAILED", "获取临时音频上传凭证失败，请稍后重试", True)
        try:
            data = (policy_resp.json() or {}).get("data") or {}
            upload_host = data["upload_host"]
            upload_dir = data["upload_dir"].strip("/")
            parsed = urlparse(upload_host)
            if (parsed.scheme != "https" or not parsed.hostname or not parsed.hostname.endswith(".aliyuncs.com")
                    or not upload_dir or ".." in upload_dir or "\\" in upload_dir):
                raise ValueError("untrusted upload target")
            target_key = f"{upload_dir}/{name}"
            form = {
                "OSSAccessKeyId": str(data["oss_access_key_id"]),
                "Signature": str(data["signature"]),
                "policy": str(data["policy"]),
                "x-oss-object-acl": str(data["x_oss_object_acl"]),
                "x-oss-forbid-overwrite": str(data.get("x_oss_forbid_overwrite", "true")),
                "key": target_key,
                "success_action_status": "200",
            }
            if any(not form[k] for k in ("OSSAccessKeyId", "Signature", "policy", "x-oss-object-acl")):
                raise ValueError("incomplete upload policy")
        except (ValueError, KeyError, TypeError, AttributeError):
            raise TranscriptionError("UPLOAD_FAILED", "临时音频上传凭证异常，请稍后重试", True) from None

        try:
            with path.open("rb") as audio_file:
                up_resp = httpx.post(
                    upload_host,
                    data=form,
                    files={"file": (name, audio_file, "audio/mpeg")},
                    timeout=httpx.Timeout(300, connect=20, write=240),
                )
        except (httpx.HTTPError, OSError):
            raise TranscriptionError("UPLOAD_FAILED", "临时音频上传超时或网络中断，请稍后重试", True) from None
        if up_resp.status_code not in (200, 201, 204):
            raise TranscriptionError("UPLOAD_FAILED", "临时音频上传被拒绝，请稍后重试", True)
        return f"oss://{target_key}"

    def delete(self, key: str):
        # Objects in dashscope-instant expire automatically within 48 hours.
        return None
