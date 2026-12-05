"""MySQL quota persistence for AI viral copy creation (/create).

Reads per-plan `create_monthly_limit` live from `membership_plans` (editable in `/admin/limits`)
and tracks per-cycle usage in `ai_creation_usage`.
"""
import os

from . import account_store as store
from . import membership
from .errors import AccountError

DEFAULT_CREATE_LIMITS = {"free": 3, "monthly": 50, "yearly": 60}

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ai_creation_usage (
  user_id BIGINT UNSIGNED NOT NULL,
  period VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  used INT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, period),
  CONSTRAINT fk_ai_creation_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
""".strip()


def _fallback_limits() -> dict[str, int]:
    return {
        "free": max(1, int(os.getenv("AI_CREATE_LIMIT_FREE", str(DEFAULT_CREATE_LIMITS["free"])))),
        "monthly": max(1, int(os.getenv("AI_CREATE_LIMIT_MONTHLY", str(DEFAULT_CREATE_LIMITS["monthly"])))),
        "yearly": max(1, int(os.getenv("AI_CREATE_LIMIT_YEARLY", str(DEFAULT_CREATE_LIMITS["yearly"])))),
    }


def plan_limits_map() -> dict[str, int]:
    fallback = _fallback_limits()
    try:
        with store._cursor() as cur:
            cur.execute("SELECT code, create_monthly_limit FROM membership_plans")
            rows = cur.fetchall() or []
        out = dict(fallback)
        for r in rows:
            val = int(r.get("create_monthly_limit") or 0)
            if val > 0 and r["code"] in out:
                out[r["code"]] = val
        return out
    except Exception:  # noqa: BLE001
        return fallback


def _resolve_plan_limit(cur, code: str) -> int:
    fallback = _fallback_limits()
    plan = membership._plan_limits(cur, code)
    live_val = int(plan.get("create_monthly_limit") or 0)
    return live_val if live_val > 0 else fallback.get(code, fallback["free"])


def init_schema() -> None:
    with store._cursor() as cur:
        cur.execute(CREATE_TABLE_SQL)


def quota_summary(user_id: int) -> dict:
    with store._cursor() as cur:
        user = membership._lock_user(cur, user_id)
        now = store.utcnow()
        ent = membership._entitlement(cur, user_id, now)
        code = ent["code"]
        limit = _resolve_plan_limit(cur, code)
        quota, _, end = membership._quota(cur, user, ent, now)
        period = quota["period"]
        cur.execute(
            "SELECT used FROM ai_creation_usage WHERE user_id=%s AND period=%s",
            (user_id, period),
        )
        row = cur.fetchone()
    is_pro = code in ("monthly", "yearly")
    used = int(row["used"]) if row else 0
    return {
        "plan": code,
        "plan_name": ent["name"],
        "is_pro": is_pro,
        "limit": limit,
        "used": used,
        "remaining": max(0, limit - used),
        "resets_at": membership.iso(end),
        "ends_with_membership": ent["expires_at"] == end,
    }


def begin(user_id: int, pro_only: bool = False) -> tuple[int, str]:
    """Verify Pro model access and atomically reserve 1 creation count in the current personal cycle."""
    with store._cursor() as cur:
        user = membership._lock_user(cur, user_id)
        now = store.utcnow()
        ent = membership._entitlement(cur, user_id, now)
        code = ent["code"]
        is_pro = code in ("monthly", "yearly")
        if pro_only and not is_pro:
            raise AccountError(
                "PRO_MODEL_REQUIRED",
                "该大模型为 Pro 会员专属，免费用户可使用 DeepSeek 模型，或在定价页升级 Pro 解锁全部旗舰模型。",
                403,
            )
        limit = _resolve_plan_limit(cur, code)
        quota, _, _ = membership._quota(cur, user, ent, now)
        period = quota["period"]
        cur.execute(
            "SELECT used FROM ai_creation_usage WHERE user_id=%s AND period=%s FOR UPDATE",
            (user_id, period),
        )
        row = cur.fetchone()
        used = int(row["used"]) if row else 0
        if used >= limit:
            raise AccountError(
                "CREATE_QUOTA_EXCEEDED",
                f"本期 AI 爆款创作次数已用完（{used}/{limit} 次），下个周期重置，或在定价页升级会员提高次数。",
                403,
            )
        cur.execute(
            "INSERT INTO ai_creation_usage (user_id, period, used) VALUES (%s, %s, 1) "
            "ON DUPLICATE KEY UPDATE used = used + 1",
            (user_id, period),
        )
        return (user_id, period)


def release(token: tuple[int, str] | None) -> None:
    """Refund 1 creation count when streaming fails or produces no content."""
    if token is None:
        return
    user_id, period = token
    with store._cursor() as cur:
        membership._lock_user(cur, user_id)
        cur.execute(
            "UPDATE ai_creation_usage SET used = used - 1 WHERE user_id=%s AND period=%s AND used > 0",
            (user_id, period),
        )
