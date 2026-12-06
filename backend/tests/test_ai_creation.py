"""Unit & MySQL integration tests for AI viral copy creation (/api/create/*)."""
from datetime import timedelta
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import account_auth, account_store, ai_creation, ai_creation_api, ai_creation_store, config, main, membership

REAL_INIT_SCHEMA = account_store.init_schema
REAL_SEED = membership.seed


def _parse_sse(raw: str) -> list[tuple[str, object]]:
    events: list[tuple[str, object]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        ev = "message"
        data_str = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data_str = line[5:].strip()
        try:
            payload = json.loads(data_str)
        except Exception:
            payload = data_str
        events.append((ev, payload))
    return events


def _mock_openai_factory(monkeypatch, chunks=("## 爆款备选标题\n1. 测试标题\n\n", "## 脚本正文\n这是一段纯正文脚本内容。\n")):
    calls: list[dict] = []

    class FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            items = []
            # Include an empty keepalive chunk to ensure stream parser guards empty choices/content
            items.append(SimpleNamespace(choices=[]))
            for ch in chunks:
                items.append(
                    SimpleNamespace(
                        choices=[SimpleNamespace(delta=SimpleNamespace(content=ch))]
                    )
                )
            return iter(items)

    class FakeClient:
        def __init__(self, **init_kwargs):
            self.init_kwargs = init_kwargs
            self.chat = SimpleNamespace(completions=FakeCompletions())

    init_records: list[dict] = []

    def build_client(**init_kwargs):
        init_records.append(init_kwargs)
        return FakeClient(**init_kwargs)

    monkeypatch.setattr(ai_creation, "OpenAI", build_client)
    return calls, init_records


def test_models_catalog_defaults_to_deepseek_and_hides_secrets(client, monkeypatch):
    monkeypatch.setattr(config, "TOAPIS_API_KEY", None)
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", None)
    # Mock quota_summary for offline unit test without MySQL
    monkeypatch.setattr(
        ai_creation_store,
        "quota_summary",
        lambda uid: {"plan": "free", "plan_name": "免费用户", "is_pro": False, "limit": 3, "used": 0, "remaining": 3},
    )

    res = client.get("/api/create/models")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    body = res.json()
    assert body["enabled"] is False
    assert body["default_model"] == "deepseek"
    assert body["limits"] == {"free": 3, "monthly": 50, "yearly": 60}
    ids = [m["id"] for m in body["models"]]
    assert ids == [
        "deepseek",
        "gpt-6-sol",
        "gpt-6.1-sol",
        "gpt-6.2-sol",
        "gemini-3.8",
        "claude-sonnet-5-5",
    ]
    assert body["models"][0]["pro_only"] is False
    assert all(m["pro_only"] is True for m in body["models"][1:])
    assert all(m["available"] is False for m in body["models"])

    monkeypatch.setattr(config, "TOAPIS_API_KEY", "sk-secret-toapis-token")
    res2 = client.get("/api/create/models")
    text2 = res2.text
    assert "sk-secret-toapis-token" not in text2
    body2 = res2.json()
    assert body2["enabled"] is True
    assert all(m["available"] is True for m in body2["models"])


@pytest.mark.parametrize(
    "model_id,expected_upstream,expect_reasoning",
    [
        ("deepseek", "deepseek-flash", False),
        ("gpt-6-sol", "gpt-6-sol", True),
        ("gpt-6.1-sol", "gpt-6.1-sol", True),
        ("gpt-6.2-sol", "gpt-6.2-sol", True),
        ("gemini-3.8", "gemini-3.8-flash", False),
        ("claude-sonnet-5-5", "claude-sonnet-5-5", False),
    ],
)
def test_toapis_parameter_rules_per_model_family(
    client, monkeypatch, model_id, expected_upstream, expect_reasoning
):
    ai_creation_api.reset_limits()
    monkeypatch.setattr(config, "TOAPIS_API_KEY", "sk-test-key")
    monkeypatch.setattr(config, "TOAPIS_BASE_URL", "https://toapis.cn/v1")
    monkeypatch.setattr(ai_creation_store, "begin", lambda uid, pro_only=False: (uid, "pro:2026-12"))
    monkeypatch.setattr(ai_creation_store, "release", lambda token: None)
    calls, inits = _mock_openai_factory(monkeypatch)

    res = client.post(
        "/api/create/generate",
        json={
            "reference_text": "这是一段超过十个字的参考短视频文案素材内容，用于测试爆款文案生成。",
            "model": model_id,
            "platform": "xiaohongshu",
            "style": "hook",
            "tone": "warm",
            "length": "medium",
            "instruction": "突出真实感",
        },
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    event_names = [e for e, _ in events]
    assert "meta" in event_names and "delta" in event_names and "done" in event_names

    assert len(inits) == 1
    assert inits[0]["base_url"] == "https://toapis.cn/v1"
    assert inits[0]["api_key"] == "sk-test-key"

    assert len(calls) == 1
    call = calls[0]
    assert call["model"] == expected_upstream
    assert call["stream"] is True
    assert "top_p" not in call
    if expect_reasoning:
        assert call["reasoning_effort"] == "medium"
        assert "temperature" not in call
    else:
        assert call["temperature"] == 0.75


def test_validation_origin_rate_limit_and_disabled_service(client, monkeypatch):
    ai_creation_api.reset_limits()
    monkeypatch.setattr(config, "TOAPIS_API_KEY", "sk-test-key")
    monkeypatch.setattr(ai_creation_store, "begin", lambda uid, pro_only=False: (uid, "free:2026-12"))
    monkeypatch.setattr(ai_creation_store, "release", lambda token: None)
    _mock_openai_factory(monkeypatch)

    # Cross-origin rejected
    bad_origin = client.post(
        "/api/create/generate",
        headers={"Origin": "https://evil.attacker.com"},
        json={"reference_text": "这是一段足够长度的参考文案素材内容"},
    )
    assert bad_origin.status_code == 403

    # Too short reference text rejected before hitting DB or LLM
    short = client.post("/api/create/generate", json={"reference_text": "太短了"})
    assert short.status_code == 400
    assert "至少 10 个" in short.json()["detail"]

    # Over 5000 chars rejected with 422
    too_long = client.post("/api/create/generate", json={"reference_text": "字" * 5001})
    assert too_long.status_code == 422

    # Extra instruction up to 1000 chars accepted; 1001 chars rejected with 422
    too_long_inst = client.post(
        "/api/create/generate",
        json={"reference_text": "这是一段足够长度的参考文案素材内容", "instruction": "要" * 1001},
    )
    assert too_long_inst.status_code == 422

    # Unlisted model rejected with 422
    bad_model = client.post(
        "/api/create/generate",
        json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": "gpt-999-ultra"},
    )
    assert bad_model.status_code == 422

    # Unconfigured key returns 503 without consuming quota
    monkeypatch.setattr(config, "TOAPIS_API_KEY", None)
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", None)
    disabled = client.post(
        "/api/create/generate",
        json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": "deepseek"},
    )
    assert disabled.status_code == 503

    # Rate limit check
    monkeypatch.setattr(config, "TOAPIS_API_KEY", "sk-test-key")
    monkeypatch.setenv("AI_CREATION_RATE_LIMIT", "2")
    assert client.post("/api/create/generate", json={"reference_text": "这是一段足够长度的参考文案素材内容"}).status_code == 200
    assert client.post("/api/create/generate", json={"reference_text": "这是一段足够长度的参考文案素材内容"}).status_code == 200
    limited = client.post("/api/create/generate", json={"reference_text": "这是一段足够长度的参考文案素材内容"})
    assert limited.status_code == 429


def test_upstream_503_surfaces_clear_message_and_releases_quota(client, monkeypatch):
    import httpx
    from openai import InternalServerError

    ai_creation_api.reset_limits()
    monkeypatch.setattr(config, "TOAPIS_API_KEY", "sk-test-key")
    released: list[tuple] = []
    monkeypatch.setattr(ai_creation_store, "begin", lambda uid, pro_only=False: (uid, "pro:2026-12"))
    monkeypatch.setattr(ai_creation_store, "release", lambda token: released.append(token))

    def fail_stream(**_kwargs):
        req = httpx.Request("POST", "https://toapis.cn/v1/chat/completions")
        resp = httpx.Response(503, request=req)
        raise InternalServerError("请求的模型暂无可用服务", response=resp, body=None)

    monkeypatch.setattr(ai_creation, "generate_viral_stream", fail_stream)

    res = client.post(
        "/api/create/generate",
        json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": "claude-sonnet-5-5"},
    )
    assert res.status_code == 200
    events = dict(_parse_sse(res.text))
    assert "503" in str(events.get("error", ""))
    assert "未扣次数" in str(events.get("error", ""))
    assert len(released) == 1


@pytest.mark.skipif(not config.MYSQL_TEST_DATABASE, reason="MYSQL_TEST_DATABASE not configured")
def test_mysql_free_vs_pro_models_and_3_50_60_quotas(monkeypatch):
    from .test_accounts import query, register

    assert config.MYSQL_TEST_DATABASE and config.MYSQL_TEST_DATABASE != "freevideo"
    monkeypatch.setattr(config, "MYSQL_DATABASE", config.MYSQL_TEST_DATABASE)
    monkeypatch.setattr(config, "AUTH_REGISTER_RATE_LIMIT", 500)
    monkeypatch.setattr(config, "AUTH_LOGIN_RATE_LIMIT", 500)
    monkeypatch.setattr(config, "TOAPIS_API_KEY", "sk-test-key")
    main.app.dependency_overrides.pop(account_auth.require_user, None)
    main.app.dependency_overrides.pop(account_auth.current_user, None)

    REAL_INIT_SCHEMA()
    for tbl in ("ai_creation_usage", "user_memberships", "user_quota_periods", "sessions", "users", "membership_plans"):
        query(f"DELETE FROM {tbl}")
    REAL_SEED()
    ai_creation_api.reset_limits()
    _mock_openai_factory(monkeypatch)

    with TestClient(main.app) as anon:
        # Guest can read models, cannot generate
        m_res = anon.get("/api/create/models")
        assert m_res.status_code == 200 and m_res.json()["quota"] is None
        g_res = anon.post("/api/create/generate", json={"reference_text": "这是一段足够长度的参考文案素材内容"})
        assert g_res.status_code == 401 and g_res.json()["code"] == "AUTH_REQUIRED"

        # Register free user -> limit = 3, only deepseek allowed
        reg = register(anon, username="creator1")
        assert reg.status_code == 200
        q0 = anon.get("/api/create/quota").json()
        assert (q0["plan"], q0["is_pro"], q0["limit"], q0["used"], q0["remaining"]) == ("free", False, 3, 0, 3)

        # Free user blocked on all 5 Pro models, quota untouched
        for pro_model in ("gpt-6-sol", "gpt-6.1-sol", "gpt-6.2-sol", "gemini-3.8", "claude-sonnet-5-5"):
            blocked = anon.post(
                "/api/create/generate",
                json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": pro_model},
            )
            assert blocked.status_code == 403
            assert blocked.json()["code"] == "PRO_MODEL_REQUIRED"
        assert anon.get("/api/create/quota").json()["used"] == 0

        # Empty stream / upstream exception refunds quota automatically
        _mock_openai_factory(monkeypatch, chunks=())
        empty_res = anon.post(
            "/api/create/generate",
            json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": "deepseek"},
        )
        assert "error" in [e for e, _ in _parse_sse(empty_res.text)]
        assert anon.get("/api/create/quota").json()["used"] == 0

        # Restore valid stream -> 3 free DeepSeek generations succeed, 4th blocked
        _mock_openai_factory(monkeypatch)
        for _ in range(3):
            ok = anon.post(
                "/api/create/generate",
                json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": "deepseek"},
            )
            assert ok.status_code == 200
            assert "done" in [e for e, _ in _parse_sse(ok.text)]

        q3 = anon.get("/api/create/quota").json()
        assert (q3["used"], q3["remaining"]) == (3, 0)
        fourth = anon.post(
            "/api/create/generate",
            json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": "deepseek"},
        )
        assert fourth.status_code == 403 and fourth.json()["code"] == "CREATE_QUOTA_EXCEEDED"

        # Upgrade to Pro monthly -> unlocks 50 quota + all Pro models
        membership.grant("creator1@example.com", "monthly")
        qm = anon.get("/api/create/quota").json()
        assert (qm["plan"], qm["is_pro"], qm["limit"], qm["used"], qm["remaining"]) == ("monthly", True, 50, 0, 50)

        for pro_model in ("gpt-6-sol", "gpt-6.1-sol", "gpt-6.2-sol", "gemini-3.8", "claude-sonnet-5-5"):
            ok_pro = anon.post(
                "/api/create/generate",
                json={"reference_text": "这是一段足够长度的参考文案素材内容", "model": pro_model},
            )
            assert ok_pro.status_code == 200
            assert "done" in [e for e, _ in _parse_sse(ok_pro.text)]
        assert anon.get("/api/create/quota").json()["used"] == 5

        # Switch to Pro yearly -> limit becomes 60 in same Pro period (used=5 preserved, remaining=55)
        uid = reg.json()["user"]["id"]
        now = account_store.utcnow()
        query(
            "UPDATE user_memberships SET plan_code='yearly', plan_name='年卡会员', expires_at=%s WHERE user_id=%s",
            (now + timedelta(days=365), uid),
        )
        qy = anon.get("/api/create/quota").json()
        assert (qy["plan"], qy["is_pro"], qy["limit"], qy["used"], qy["remaining"]) == ("yearly", True, 60, 5, 55)

        # Next personal cycle resets used to 0 (query store directly as 7-day HTTP cookie expires after 35d)
        monkeypatch.setattr(account_store, "utcnow", lambda: now + timedelta(days=35))
        q_next = ai_creation_store.quota_summary(uid)
        assert (q_next["plan"], q_next["limit"], q_next["used"], q_next["remaining"]) == ("yearly", 60, 0, 60)
