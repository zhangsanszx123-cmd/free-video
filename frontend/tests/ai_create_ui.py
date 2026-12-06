"""Playwright UI tests for AI Viral Copy Creation (/create).

Start Vite on 127.0.0.1:5178, then run:
  python -P frontend/tests/ai_create_ui.py
All API calls are mocked; no external network or paid LLM calls are made.
"""
import json
import os
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright, expect

BASE = os.getenv("FREEVIDEO_UI_BASE", "http://127.0.0.1:5178")
SHOT_DIR = os.getenv("AI_CREATE_SHOT_DIR", "")

MODELS = [
    {"id": "deepseek", "label": "DeepSeek", "provider": "DeepSeek", "badge": "免费可用", "desc": "极速中文改写 · 免费/Pro 通用", "pro_only": False, "available": True},
    {"id": "gpt-6-sol", "label": "GPT-6 Sol", "provider": "OpenAI", "badge": "PRO", "desc": "经典旗舰创作 · 稳定高质", "pro_only": True, "available": True},
    {"id": "gpt-6.1-sol", "label": "GPT-6.1 Sol", "provider": "OpenAI", "badge": "PRO", "desc": "深度逻辑重构 · 观点犀利", "pro_only": True, "available": True},
    {"id": "gpt-6.2-sol", "label": "GPT-6.2 Sol", "provider": "OpenAI", "badge": "PRO · 旗舰", "desc": "最新旗舰推理 · 爆款逻辑极强", "pro_only": True, "available": True},
    {"id": "gemini-3.8", "label": "Gemini 3.8", "provider": "Google", "badge": "PRO", "desc": "脑洞创意发散 · 多角度标题", "pro_only": True, "available": True},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "provider": "Anthropic", "badge": "PRO", "desc": "细腻去 AI 味 · 种草共鸣首选", "pro_only": True, "available": True},
]

SAMPLE_OUTPUT_CHUNKS = [
    "## 爆款备选标题\n1. 别再盲目买设备了！新手起号只看这1点\n2. 拍10条不过百播？问题出在前3秒\n\n",
    "## 黄金前3秒钩子\n先把你购物车里那台五千块的相机删掉！\n\n",
    "## 脚本正文\n先把你购物车里那台五千块的相机删掉！新手拍视频播放量卡在两百，跟画质真没关系。\n\n真正能跑出来的爆款就靠两步：第一秒直接戳痛点，第二选题替观众省时间。今晚就拿起手机先拍第一条！\n\n",
    "## 结尾互动与话题标签\n- 评论区引导：你现在做号卡在哪一步？评论区聊聊！\n- 推荐话题：#自媒体干货 #短视频起号 #口播脚本\n",
]

PURE_SCRIPT_EXPECTED = (
    "先把你购物车里那台五千块的相机删掉！新手拍视频播放量卡在两百，跟画质真没关系。\n\n"
    "真正能跑出来的爆款就靠两步：第一秒直接戳痛点，第二选题替观众省时间。今晚就拿起手机先拍第一条！"
)


def make_sse_body(model_id: str, model_label: str, platform: str) -> str:
    frames = [
        f"event: meta\ndata: {json.dumps({'model': model_id, 'model_label': model_label, 'platform': platform}, ensure_ascii=False)}\n\n",
        f"event: status\ndata: {json.dumps(f'正在调用 {model_label}…', ensure_ascii=False)}\n\n",
    ]
    for ch in SAMPLE_OUTPUT_CHUNKS:
        frames.append(f"event: delta\ndata: {json.dumps(ch, ensure_ascii=False)}\n\n")
    frames.append("event: done\ndata: true\n\n")
    return "".join(frames)


class AiCreateUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        if SHOT_DIR:
            Path(SHOT_DIR).mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def _setup_context(self, width=1440, height=920, initial_user=None, initial_quota=None):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2)
        ctx.add_init_script(
            """
            window.__copiedText = '';
            Object.defineProperty(navigator, 'clipboard', {
              configurable: true,
              value: {
                writeText: async (t) => { window.__copiedText = String(t); },
                readText: async () => '这是从剪贴板一键粘贴进来的参考爆款文案素材，长度超过十个字符。'
              }
            });
            """
        )
        state = {
            "user": initial_user,
            "quota": initial_quota,
            "generate_requests": [],
            "errors": [],
        }

        def handle_api(route):
            url = route.request.url
            path = url.split("/api/", 1)[1].split("?", 1)[0]
            method = route.request.method

            if path == "health":
                return route.fulfill(json={"ok": True, "ai_enabled": True, "asr_enabled": False, "max_batch": 20, "asr_max_minutes": 60})
            if path == "auth/me":
                return route.fulfill(json={"user": state["user"]})
            if path == "auth/login" and method == "POST":
                state["user"] = {"id": 10, "username": "freeuser", "email": "free@example.com", "nickname": "体验创作者"}
                state["quota"] = {"plan": "free", "plan_name": "免费用户", "is_pro": False, "limit": 3, "used": 0, "remaining": 3}
                return route.fulfill(json={"user": state["user"]})
            if path == "account/membership":
                q = state["quota"] or {"plan": "free", "name": "免费用户", "limit": 3}
                return route.fulfill(json={
                    "plan": q["plan"],
                    "name": q.get("plan_name", "免费用户"),
                    "limit_seconds": 1800,
                    "available_seconds": 1800,
                    "used_seconds": 0,
                    "reserved_seconds": 0,
                    "ai_limit": 10,
                    "ai_used": 0,
                    "chat_daily_limit": 1,
                    "chat_used_today": 0,
                    "batch_max_links": 3,
                    "asr_max_minutes": 8,
                })
            if path == "create/models":
                return route.fulfill(json={
                    "enabled": True,
                    "default_model": "deepseek",
                    "limits": {"free": 3, "monthly": 50, "yearly": 60},
                    "models": MODELS,
                    "quota": state["quota"] if state["user"] else None,
                })
            if path == "create/quota":
                if not state["user"]:
                    return route.fulfill(status=401, json={"detail": "请先登录", "code": "AUTH_REQUIRED"})
                return route.fulfill(json=state["quota"])
            if path == "create/generate" and method == "POST":
                if not state["user"]:
                    return route.fulfill(status=401, json={"detail": "请先登录", "code": "AUTH_REQUIRED"})
                body = route.request.post_data_json
                state["generate_requests"].append(body)
                m = next((x for x in MODELS if x["id"] == body["model"]), MODELS[0])
                if m["pro_only"] and not state["quota"]["is_pro"]:
                    return route.fulfill(status=403, json={"detail": "Pro 专属模型", "code": "PRO_MODEL_REQUIRED"})
                state["quota"]["used"] += 1
                state["quota"]["remaining"] = max(0, state["quota"]["limit"] - state["quota"]["used"])
                return route.fulfill(
                    status=200,
                    headers={"Content-Type": "text/event-stream; charset=utf-8"},
                    body=make_sse_body(m["id"], m["label"], body["platform"]),
                )
            return route.fulfill(json={"ok": True})

        ctx.route("**/api/**", handle_api)
        page = ctx.new_page()
        page.on("pageerror", lambda e: state["errors"].append(str(e)))
        return ctx, page, state

    def test_navbar_and_single_column_layout_across_viewports(self):
        for w, h in ((1440, 920), (1024, 768), (768, 900), (390, 844)):
            ctx, page, state = self._setup_context(
                width=w,
                height=h,
                initial_user={"id": 1, "username": "u", "nickname": "创作者"},
                initial_quota={"plan": "monthly", "plan_name": "月卡会员", "is_pro": True, "limit": 50, "used": 3, "remaining": 47},
            )
            try:
                page.goto(BASE + "/")
                if w < 768:
                    page.get_by_role("button", name="打开导航菜单").click()
                    page.locator("#mobile-navigation").get_by_role("link", name="AI 创作").click()
                else:
                    page.locator("nav").get_by_role("link", name="AI 创作").click()
                expect(page).to_have_url(BASE + "/create")
                expect(page.get_by_role("heading", name="AI 爆款文案创作")).to_be_visible()

                # Default model MUST be deepseek & default length MUST be 500
                select = page.locator("#creation-model-select")
                expect(select).to_have_value("deepseek")
                expect(page.locator("#target-length-select")).to_have_value("500")
                expect(page.locator("#reference-copy-input")).to_have_attribute("maxlength", "5000")
                expect(page.locator("#extra-instruction-input")).to_have_attribute("maxlength", "1000")
                expect(page.locator("#extra-instruction-input")).to_have_attribute("rows", "3")

                # Spacious textarea (>= 200px tall)
                ta_box = page.locator("#reference-copy-input").bounding_box()
                self.assertGreaterEqual(ta_box["height"], 200)

                # Zero horizontal scroll overflow across all viewports
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                self.assertFalse(overflow, f"Horizontal overflow detected at {w}x{h}")
                self.assertEqual(state["errors"], [])
            finally:
                ctx.close()

    def test_guest_login_resume_and_free_user_pro_model_gate(self):
        ctx, page, state = self._setup_context(width=1440, height=960, initial_user=None, initial_quota=None)
        try:
            page.goto(BASE + "/create")
            expect(page.locator("#creation-model-select")).to_have_value("deepseek")

            page.get_by_role("button", name="填入示例").click()
            page.get_by_role("button", name="一键生成爆款文案").click()

            # AuthModal pops up for guest; logging in resumes generation automatically!
            dialog = page.locator("dialog[open]")
            expect(dialog).to_be_visible()
            dialog.get_by_label("邮箱").fill("free@example.com")
            dialog.get_by_label("密码", exact=True).fill("Password123")
            dialog.get_by_role("button", name="登录", exact=True).click()

            result_card = page.get_by_role("region", name="爆款文案生成结果")
            expect(result_card).to_be_visible()
            expect(page.get_by_role("region", name="脚本正文专属区")).to_be_visible()

            # Verify single-column vertical placement: result card is strictly below input card
            in_box = page.locator(".input-shell").bounding_box()
            out_box = result_card.bounding_box()
            self.assertGreater(out_box["y"], in_box["y"] + in_box["height"] - 5)

            # Free user quota updated to 2 / 3
            expect(page.locator("header")).to_contain_text("2 / 3 次（免费用户）")

            # Free user selecting GPT-6.2 Sol shows Pro gate alert & disables submit
            page.locator("#creation-model-select").select_option("gpt-6.2-sol")
            gate = page.get_by_role("region", name="Pro 专属模型提示")
            expect(gate).to_be_visible()
            expect(gate).to_contain_text("GPT-6.2 Sol")
            expect(page.get_by_role("button", name="一键生成爆款文案")).to_be_disabled()

            if SHOT_DIR:
                page.screenshot(path=str(Path(SHOT_DIR) / "real_app_free_gate.png"), full_page=True)

            # Switching back to DeepSeek clears gate & re-enables submit
            gate.get_by_role("button", name="切回 DeepSeek").click()
            expect(page.locator("#creation-model-select")).to_have_value("deepseek")
            expect(gate).to_be_hidden()
            expect(page.get_by_role("button", name="一键生成爆款文案")).to_be_enabled()
            self.assertEqual(state["errors"], [])
        finally:
            ctx.close()

    def test_pro_user_all_models_and_standalone_script_copy_and_export(self):
        ctx, page, state = self._setup_context(
            width=1440,
            height=960,
            initial_user={"id": 88, "username": "vip", "nickname": "Pro达人"},
            initial_quota={"plan": "monthly", "plan_name": "月卡会员", "is_pro": True, "limit": 50, "used": 2, "remaining": 48},
        )
        try:
            page.goto(BASE + "/create")
            # Default model is still deepseek even for Pro users
            expect(page.locator("#creation-model-select")).to_have_value("deepseek")
            expect(page.locator("header")).to_contain_text("48 / 50 次（月卡会员）")

            # Paste reference copy, pick options & switch to GPT-6.2 Sol
            page.get_by_role("button", name="一键粘贴").click()
            page.get_by_role("radio", name="小红书种草图文").click()
            page.get_by_role("radio", name="前3秒强钩子重构").click()
            page.get_by_role("radio", name="亲切走心").click()
            page.locator("#target-length-select").select_option("800")
            long_inst = "1. 第一句话直接抛出反常识观点\n2. 面向自媒体新手，真诚接地气：" + ("干货细节" * 90)
            page.locator("#extra-instruction-input").fill(long_inst)
            page.locator("#creation-model-select").select_option("gpt-6.2-sol")

            page.get_by_role("button", name="一键生成爆款文案").click()
            script_region = page.get_by_role("region", name="脚本正文专属区")
            expect(script_region).to_be_visible()
            expect(page.locator("header")).to_contain_text("47 / 50 次（月卡会员）")

            self.assertEqual(len(state["generate_requests"]), 1)
            req = state["generate_requests"][0]
            self.assertEqual(req["model"], "gpt-6.2-sol")
            self.assertEqual(req["platform"], "xiaohongshu")
            self.assertEqual(req["style"], "hook")
            self.assertEqual(req["tone"], "warm")
            self.assertEqual(req["length"], "800")
            self.assertEqual(req["instruction"], long_inst)

            # 1) Standalone Script Copy: MUST contain pure script ONLY (no titles/ending)
            script_region.get_by_role("button", name="复制正文").click()
            copied_script = page.evaluate("window.__copiedText")
            self.assertEqual(copied_script, PURE_SCRIPT_EXPECTED)
            self.assertNotIn("爆款备选标题", copied_script)
            self.assertNotIn("评论区引导", copied_script)

            # 2) Standalone Script Export TXT & MD
            with page.expect_download() as dl_txt_info:
                script_region.get_by_role("button", name="导出正文 TXT").click()
            dl_txt = dl_txt_info.value
            self.assertTrue(dl_txt.suggested_filename.endswith("脚本正文.txt"))
            txt_body = Path(dl_txt.path()).read_text(encoding="utf-8")
            self.assertEqual(txt_body, PURE_SCRIPT_EXPECTED)

            with page.expect_download() as dl_md_info:
                script_region.get_by_role("button", name="导出正文 MD").click()
            dl_md = dl_md_info.value
            self.assertTrue(dl_md.suggested_filename.endswith("脚本正文.md"))
            md_body = Path(dl_md.path()).read_text(encoding="utf-8")
            self.assertEqual(md_body, PURE_SCRIPT_EXPECTED)

            # 3) Full Plan Copy contains all 4 sections
            page.get_by_role("button", name="复制整篇方案").click()
            copied_full = page.evaluate("window.__copiedText")
            self.assertIn("爆款备选标题", copied_full)
            self.assertIn("脚本正文", copied_full)
            self.assertIn("#自媒体干货", copied_full)

            if SHOT_DIR:
                page.screenshot(path=str(Path(SHOT_DIR) / "real_app_desktop.png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(150)
                page.screenshot(path=str(Path(SHOT_DIR) / "real_app_mobile.png"), full_page=False)

            self.assertEqual(state["errors"], [])
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
