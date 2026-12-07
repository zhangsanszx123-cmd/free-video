import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR") or BASE_DIR / "downloads")
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

YTDLP_PROXY = os.getenv("YTDLP_PROXY") or None
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "3"))
FILE_TTL_SECONDS = int(os.getenv("FILE_TTL_MINUTES", "30")) * 60
MAX_FILESIZE_MB = int(os.getenv("MAX_FILESIZE_MB", "1024"))
MAX_BATCH = int(os.getenv("MAX_BATCH", "20"))

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY") or None
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
_raw_deepseek_model = (os.getenv("DEEPSEEK_MODEL") or "deepseek-flash").strip()
DEEPSEEK_MODEL = "deepseek-flash" if _raw_deepseek_model == "deepseek-chat" else _raw_deepseek_model

# Cloud ASR is independent of DeepSeek; keep results/ledger outside DOWNLOAD_DIR.
ASR_DIR = Path(os.getenv("ASR_DIR") or BASE_DIR / "transcriptions")
ASR_PROVIDER = os.getenv("ASR_PROVIDER", "qwen-asr-filetrans")
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY") or None
DASHSCOPE_BASE_URL = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/api/v1").rstrip("/")
ASR_MODEL = os.getenv("ASR_MODEL", {
    "qwen-asr-filetrans": "qwen3-asr-flash-filetrans",
    "fun-asr-flash": "fun-asr-flash-2026-06-15",
    "paraformer-realtime": "paraformer-realtime-v2",
}.get(ASR_PROVIDER, "paraformer-v2"))
DASHSCOPE_WS_URL = os.getenv("DASHSCOPE_WS_URL", "wss://dashscope.aliyuncs.com/api-ws/v1/inference")
OSS_ENDPOINT = os.getenv("OSS_ENDPOINT", "https://oss-cn-beijing.aliyuncs.com")
OSS_REGION = os.getenv("OSS_REGION", "cn-beijing")
OSS_BUCKET = os.getenv("OSS_BUCKET") or None
OSS_ACCESS_KEY_ID = os.getenv("OSS_ACCESS_KEY_ID") or None
OSS_ACCESS_KEY_SECRET = os.getenv("OSS_ACCESS_KEY_SECRET") or None
OSS_SECURITY_TOKEN = os.getenv("OSS_SECURITY_TOKEN") or None
OSS_PREFIX = "freevideo-asr/"
ASR_WORKERS = int(os.getenv("ASR_WORKERS", "2"))
ASR_MAX_QUEUE = int(os.getenv("ASR_MAX_QUEUE", "20"))
ASR_MAX_DURATION = int(os.getenv("ASR_MAX_DURATION", "3600"))
ASR_MAX_FILESIZE_MB = int(os.getenv("ASR_MAX_FILESIZE_MB", "100"))
ASR_DAILY_BUDGET = os.getenv("ASR_DAILY_BUDGET", "10")
ASR_PRICE_PER_SECOND = os.getenv("ASR_PRICE_PER_SECOND", {
    "qwen-asr-filetrans": "0.00022",
    "fun-asr-flash": "0.00022",
    "paraformer-realtime": "0.00024",
}.get(ASR_PROVIDER, "0.00008"))
ASR_TIMEOUT = int(os.getenv("ASR_TIMEOUT",
                            "600" if ASR_PROVIDER == "qwen-asr-filetrans" else
                            "180" if ASR_PROVIDER == "fun-asr-flash" else
                            "3900" if ASR_PROVIDER == "paraformer-realtime" else "3600"))
ASR_SEGMENT_WORKERS = int(os.getenv("ASR_SEGMENT_WORKERS", "2"))
ASR_POLL_SECONDS = float(os.getenv("ASR_POLL_SECONDS", "2" if ASR_PROVIDER == "qwen-asr-filetrans" else "3"))
OSS_URL_TTL = int(os.getenv("OSS_URL_TTL", "7200"))
ASR_RATE_LIMIT = int(os.getenv("ASR_RATE_LIMIT", "10"))
SESSION_SECRET = os.getenv("SESSION_SECRET") or None
SESSION_SECURE = os.getenv("SESSION_SECURE", "false").lower() == "true"
ALLOWED_ORIGINS = [s.strip().rstrip("/") for s in os.getenv("ALLOWED_ORIGINS", "").split(",") if s.strip()]
MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "freevideo")
MYSQL_SSL_CA = os.getenv("MYSQL_SSL_CA") or None
MYSQL_TEST_DATABASE = os.getenv("MYSQL_TEST_DATABASE") or None
AUTH_SESSION_DAYS = int(os.getenv("AUTH_SESSION_DAYS", "7"))
ADMIN_SESSION_HOURS = max(1, int(os.getenv("ADMIN_SESSION_HOURS", "8")))
AUTH_REGISTER_RATE_LIMIT = int(os.getenv("AUTH_REGISTER_RATE_LIMIT", "5"))  # per IP per 10 minutes
AUTH_LOGIN_RATE_LIMIT = int(os.getenv("AUTH_LOGIN_RATE_LIMIT", "10"))  # per IP per minute
AUTH_EMAIL_VERIFICATION_REQUIRED = os.getenv("AUTH_EMAIL_VERIFICATION_REQUIRED", "false").lower() == "true"
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_SSL = os.getenv("SMTP_SSL", "true").lower() == "true"
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
# ZPAY (https://z-pay.cn). The key signs requests; it never leaves the server.
ZPAY_PID = (os.getenv("ZPAY_PID") or "").strip() or None
ZPAY_KEY = (os.getenv("ZPAY_KEY") or "").strip() or None
ZPAY_GATEWAY = (os.getenv("ZPAY_GATEWAY") or "https://zpayz.cn").rstrip("/")
# Local fake cashier for development; refused when SESSION_SECURE=true (production).
ZPAY_MOCK = os.getenv("ZPAY_MOCK", "false").lower() == "true"
PUBLIC_BASE_URL = (os.getenv("PUBLIC_BASE_URL") or "http://127.0.0.1:8000").rstrip("/")
PAYMENT_ORDER_TTL_MINUTES = int(os.getenv("PAYMENT_ORDER_TTL_MINUTES", "30"))
PAYMENT_RECONCILE_SECONDS = int(os.getenv("PAYMENT_RECONCILE_SECONDS", "60"))
FFMPEG_BINARY = os.getenv("FFMPEG_BINARY", "ffmpeg")
FFPROBE_BINARY = os.getenv("FFPROBE_BINARY", "ffprobe")

# ToAPIs gateway for AI viral copy creation (/create). Defaults to Mainland China line.
TOAPIS_API_KEY = (os.getenv("TOAPIS_API_KEY") or "").strip().strip("\"'") or None
TOAPIS_BASE_URL = (os.getenv("TOAPIS_BASE_URL") or "https://toapis.cn/v1").strip().strip("\"'").rstrip("/")
TOAPIS_DEEPSEEK_MODEL = (os.getenv("TOAPIS_DEEPSEEK_MODEL") or "deepseek-flash").strip()
TOAPIS_GEMINI_MODEL = (os.getenv("TOAPIS_GEMINI_MODEL") or "gemini-3.8-flash").strip()
TOAPIS_CLAUDE_MODEL = (os.getenv("TOAPIS_CLAUDE_MODEL") or "claude-sonnet-5-5").strip()
TOAPIS_TIMEOUT = int(os.getenv("TOAPIS_TIMEOUT", "180"))
