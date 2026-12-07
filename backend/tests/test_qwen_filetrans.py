import json
import time

import httpx
import pytest

from app import asr, asr_qwen_filetrans, config, downloader, main, membership, storage, transcriptions
from app.asr import Recognition
from app.errors import NoSubtitles, TranscriptionError
from app.subtitles import Cue, parse_srt


def wait(client, job_id):
    for _ in range(200):
        resp = client.get(f"/api/transcriptions/{job_id}")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        if data["status"] in ("done", "error"):
            return data
        time.sleep(0.01)
    raise AssertionError("job timeout")


@pytest.fixture
def qwen_env(monkeypatch):
    for name, value in {
        "ASR_PROVIDER": "qwen-asr-filetrans",
        "ASR_MODEL": "qwen3-asr-flash-filetrans",
        "DASHSCOPE_API_KEY": "test-key",
        "DASHSCOPE_BASE_URL": "https://dashscope.aliyuncs.com/api/v1",
        "ASR_PRICE_PER_SECOND": "0.00022",
        "ASR_POLL_SECONDS": 0.001,
        "OSS_BUCKET": None,
        "OSS_ACCESS_KEY_ID": None,
        "OSS_ACCESS_KEY_SECRET": None,
    }.items():
        monkeypatch.setattr(config, name, value)


def test_qwen_enabled_key_only_and_broken_oss_guard(monkeypatch, qwen_env):
    assert asr.enabled() is True
    # Half-configured custom OSS must fail validation instead of silently ignoring OSS_BUCKET.
    monkeypatch.setattr(config, "OSS_BUCKET", "half-configured-bucket")
    assert asr.enabled() is False


def test_dashscope_storage_policy_and_upload(monkeypatch, tmp_path, qwen_env):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(("GET", url, kwargs))
        assert kwargs["params"] == {"action": "getPolicy", "model": "qwen3-asr-flash-filetrans"}
        assert kwargs["headers"]["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={
            "data": {
                "upload_host": "https://dashscope-file-mgr.oss-cn-beijing.aliyuncs.com",
                "upload_dir": "dashscope-instant/abc123/2026-12-07/uuid",
                "oss_access_key_id": "STS.test",
                "signature": "sig",
                "policy": "pol",
                "x_oss_object_acl": "private",
                "x_oss_forbid_overwrite": "true",
            }
        })

    def fake_post(url, **kwargs):
        calls.append(("POST", url, kwargs))
        assert url == "https://dashscope-file-mgr.oss-cn-beijing.aliyuncs.com"
        assert kwargs["data"]["key"] == "dashscope-instant/abc123/2026-12-07/uuid/job1.mp3"
        assert kwargs["data"]["x-oss-object-acl"] == "private"
        return httpx.Response(200)

    monkeypatch.setattr(storage.httpx, "get", fake_get)
    monkeypatch.setattr(storage.httpx, "post", fake_post)
    mp3 = tmp_path / "input.mp3"
    mp3.write_bytes(b"mp3-bytes")
    oss_uri = storage.DashScopeStorage().upload("job1.mp3", mp3)
    assert oss_uri == "oss://dashscope-instant/abc123/2026-12-07/uuid/job1.mp3"
    assert len(calls) == 2


@pytest.mark.parametrize("bad_host,bad_dir", [
    ("http://dashscope-file-mgr.oss-cn-beijing.aliyuncs.com", "dashscope-instant/ok"),
    ("https://evil.example.com", "dashscope-instant/ok"),
    ("https://dashscope-file-mgr.oss-cn-beijing.aliyuncs.com", "../escape"),
])
def test_dashscope_storage_rejects_untrusted_policy(monkeypatch, tmp_path, qwen_env, bad_host, bad_dir):
    monkeypatch.setattr(storage.httpx, "get", lambda *a, **k: httpx.Response(200, json={
        "data": {
            "upload_host": bad_host,
            "upload_dir": bad_dir,
            "oss_access_key_id": "id",
            "signature": "sig",
            "policy": "pol",
            "x_oss_object_acl": "private",
        }
    }))
    monkeypatch.setattr(storage.httpx, "post", lambda *a, **k: pytest.fail("must not upload to untrusted host"))
    mp3 = tmp_path / "input.mp3"
    mp3.write_bytes(b"mp3")
    with pytest.raises(TranscriptionError) as exc:
        storage.DashScopeStorage().upload("job1.mp3", mp3)
    assert exc.value.code == "UPLOAD_FAILED"


def test_normalize_qwen_transcript_zero_length_words_and_mixed_english():
    sample = {
        "transcripts": [{
            "channel_id": 0,
            "text": "如果你确定这辈子想自己做生意，自己当老板，Hello world!",
            "sentences": [{
                "sentence_id": 0,
                "begin_time": 320,
                "end_time": 4200,
                "language": "zh",
                "text": "如果你确定这辈子想自己做生意，自己当老板，Hello world!",
                "words": [
                    {"begin_time": 320, "end_time": 320, "text": "如", "punctuation": ""},
                    {"begin_time": 320, "end_time": 500, "text": "果你确定这辈子想自己做生", "punctuation": ""},
                    {"begin_time": 1680, "end_time": 1760, "text": "意", "punctuation": "，"},
                    {"begin_time": 1920, "end_time": 2400, "text": "自己当老板", "punctuation": "，"},
                    {"begin_time": 2600, "end_time": 3100, "text": "Hello", "punctuation": ""},
                    {"begin_time": 3200, "end_time": 4200, "text": "world", "punctuation": "!"},
                ],
            }],
        }]
    }
    cues, lang = asr_qwen_filetrans.normalize_qwen_transcript(sample)
    assert lang == "zh"
    assert len(cues) == 2
    assert cues[0].text == "如果你确定这辈子想自己做生意，"
    assert cues[0].start == "00:00:00,320" and cues[0].end == "00:00:01,760"
    assert cues[1].text == "自己当老板，Hello world!"
    assert cues[1].start == "00:00:01,920" and cues[1].end == "00:00:04,200"


def test_qwen_filetrans_submit_and_query_http_upgrade(monkeypatch, qwen_env):
    requests_seen = []
    stream_urls = []

    def fake_request(method, url, **kwargs):
        requests_seen.append((method, url, kwargs))
        if method == "POST":
            return httpx.Response(200, json={"output": {"task_id": "qwen-task-1", "task_status": "PENDING"}})
        return httpx.Response(200, json={
            "output": {
                "task_id": "qwen-task-1",
                "task_status": "SUCCEEDED",
                "result": {
                    "transcription_url": "http://dashscope-result-bj.oss-cn-beijing.aliyuncs.com/prod/result.json?Signature=secret"
                },
            },
            "usage": {"seconds": 442},
        })

    class FakeStreamResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def raise_for_status(self):
            pass
        def iter_bytes(self):
            yield json.dumps({
                "transcripts": [{
                    "channel_id": 0,
                    "sentences": [{"begin_time": 100, "end_time": 1500, "language": "zh", "text": "长视频识别成功。"}],
                }]
            }).encode("utf-8")

    def fake_stream(method, url, **kwargs):
        stream_urls.append(url)
        return FakeStreamResponse()

    monkeypatch.setattr(asr_qwen_filetrans.httpx, "request", fake_request)
    monkeypatch.setattr(asr_qwen_filetrans.httpx, "stream", fake_stream)

    provider = asr_qwen_filetrans.QwenFiletrans()
    task_id = provider.submit("oss://dashscope-instant/abc/job.mp3")
    assert task_id == "qwen-task-1"
    post_headers = requests_seen[0][2]["headers"]
    assert post_headers["X-DashScope-Async"] == "enable"
    assert post_headers["X-DashScope-OssResourceResolve"] == "enable"
    assert requests_seen[0][2]["json"]["input"] == {"file_url": "oss://dashscope-instant/abc/job.mp3"}
    assert requests_seen[0][2]["json"]["parameters"]["enable_words"] is True

    rec = provider.query("qwen-task-1")
    assert rec.status == "SUCCEEDED"
    assert rec.duration == 442
    assert rec.language == "zh"
    assert rec.cues[0].text == "长视频识别成功。"
    # http:// result URL from DashScope is upgraded to https:// before download.
    assert stream_urls == ["https://dashscope-result-bj.oss-cn-beijing.aliyuncs.com/prod/result.json?Signature=secret"]


def test_qwen_job_key_only_flow_and_on_demand_status_recovery(client, monkeypatch, qwen_env):
    monkeypatch.setattr(transcriptions, "read_subtitles", lambda *a, **k: (_ for _ in ()).throw(NoSubtitles("无字幕")))
    monkeypatch.setattr(downloader, "parse", lambda url: {"title": "7分21秒长视频", "url": url, "duration": 442})

    def fake_audio(url, directory, report):
        path = directory / "input.mp3"
        path.write_bytes(b"mp3-audio")
        return path, 441.6
    monkeypatch.setattr(transcriptions, "acquire_audio", fake_audio)
    monkeypatch.setattr(transcriptions, "TemporaryStorage", lambda: pytest.fail("must not require custom OSS"))

    uploads = []
    class FakeDashScopeStorage:
        def upload(self, key, path):
            uploads.append(key)
            return f"oss://dashscope-instant/test/{key}"
        def delete(self, key):
            return None
    monkeypatch.setattr(transcriptions, "DashScopeStorage", FakeDashScopeStorage)

    submits = []
    ready = {"done": False}
    class FakeProvider:
        def submit(self, audio_url):
            submits.append(audio_url)
            return "cloud-qwen-task"
        def query(self, task_id):
            assert task_id == "cloud-qwen-task"
            if not ready["done"]:
                return Recognition("RUNNING")
            return Recognition("SUCCEEDED", [Cue("00:00:00,320", "00:00:03,920", "恢复的千问转写文案")], 442, "zh")
    monkeypatch.setattr(asr, "get_provider", FakeProvider)

    # Simulate polling timeout first -> SUBMISSION_UNCERTAIN
    monkeypatch.setattr(config, "ASR_TIMEOUT", 0)
    job = client.post("/api/transcriptions", json={"url": "https://v.douyin.com/long721/", "allow_asr": True}).json()
    first = wait(client, job["id"])
    assert first["error_code"] == "SUBMISSION_UNCERTAIN"
    assert len(uploads) == 1 and len(submits) == 1

    # Once cloud task finishes and >=2s elapses, clicking "查看处理状态" (GET) auto-reconciles without resubmitting!
    ready["done"] = True
    main.transcription_manager.jobs[job["id"]].finished_at = time.time() - 5
    recovered = client.get(f"/api/transcriptions/{job['id']}").json()
    assert recovered["status"] == "done" and recovered["error"] is None
    assert recovered["result"]["text"] == "恢复的千问转写文案"
    assert parse_srt(recovered["result"]["srt"])[0].text == "恢复的千问转写文案"
    assert len(submits) == 1
    entry = main.transcription_manager.ledger.entries()[job["id"]]
    assert entry["state"] == "settled" and entry["charged"] == "0.09724"


def test_reconcile_restores_persisted_record_after_restart(monkeypatch, qwen_env):
    manager = main.transcription_manager
    manager.ledger.reserve("restarted-job", 100, None, "fp-restart")
    manager.ledger.update("restarted-job", state="submitted", task_id="persisted-task-id")

    completed = []
    monkeypatch.setattr(membership, "load_for_reconcile", lambda job_id: {
        "id": job_id,
        "user_id": 7,
        "fingerprint": "fp-restart",
        "url": "https://v.douyin.com/restart/",
        "status": "error",
        "payload": {
            "id": job_id,
            "status": "error",
            "stage": "error",
            "error_code": "SUBMISSION_UNCERTAIN",
            "title": "重启前任务",
        },
    })
    monkeypatch.setattr(membership, "complete", lambda job, payload, state: completed.append((job.id, payload["status"], state)))

    class FakeProvider:
        def query(self, task_id):
            assert task_id == "persisted-task-id"
            return Recognition("SUCCEEDED", [Cue("00:00:00,100", "00:00:02,000", "重启后自动恢复")], 98, "zh")
    monkeypatch.setattr(asr, "get_provider", FakeProvider)

    # Memory has no job (simulating container restart)
    assert "restarted-job" not in manager.jobs
    manager.reconcile()
    assert completed == [("restarted-job", "done", "settled")]
    assert manager.jobs["restarted-job"].status == "done"
    assert manager.jobs["restarted-job"].result["text"] == "重启后自动恢复"
