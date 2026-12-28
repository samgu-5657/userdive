"""Live integration tests against the running local server (127.0.0.1:8080).

Opt-in:  .venv\\Scripts\\python.exe -m pytest -m live tests\\live
Read-only for the desktop: uses the existing screenshot reports/calibration_screenshot.png,
never captures input or moves the mouse. Keeps the number of model requests small.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import httpx
import pytest

from model_client import (LocalModelClient, ModelClientConfig, ModelTimeoutError, ModelUnavailableError,
                          RequestCancelledError, build_computer_use_messages, encode_image,
                          parse_uitars_output, system_message, user_message)

pytestmark = pytest.mark.live
ROOT = Path(__file__).resolve().parents[2]
SHOT = ROOT / "reports" / "calibration_screenshot.png"
RUN_ID = time.strftime("%Y%m%d_%H%M%S")
METRICS = ROOT / "reports" / "runs" / f"phase1_live_tests_{RUN_ID}.json"   # one file per run
LATEST = ROOT / "reports" / "phase1_live_tests.json"                        # copy of the most recent run
MENUS = ["File", "Edit", "Selection", "View", "Go", "Run", "Terminal", "Help"]
_metrics: dict = {"run_id": RUN_ID}


def record(name, **kw):
    _metrics[name] = kw
    METRICS.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(_metrics, ensure_ascii=False, indent=2, default=str)
    METRICS.write_text(payload, encoding="utf-8")
    LATEST.write_text(payload, encoding="utf-8")


@pytest.fixture(scope="module")
def client():
    c = LocalModelClient(ModelClientConfig.load(raw_log_dir=str(ROOT / "logs" / "live_tests")))
    h = c.health()
    if not h.online:
        pytest.skip(f"local model server not online: {h.status} {h.errors}")
    yield c
    c.close()


@pytest.fixture(scope="module")
def shot_png():
    assert SHOT.exists(), "reports/calibration_screenshot.png is missing"
    return encode_image(SHOT)


def test_live_health_and_models(client):
    h = client.health()
    assert h.online and h.vision is True and h.n_ctx == 32768 and h.model_id
    models = client.list_models()
    record("health", status=h.status, model_id=h.model_id, model_path=h.model_path, vision=h.vision, n_ctx=h.n_ctx,
           build=h.build_info, latency_ms={k: v.latency_ms for k, v in h.checks.items()},
           models=[{"id": m.id, "aliases": m.aliases, "input_modalities": m.input_modalities} for m in models])


def test_live_text_chat(client):
    r = client.chat([user_message("1+1等于几？只回答阿拉伯数字。")], max_tokens=16)
    assert "2" in r.content
    record("text_chat", content=r.content, latency_s=r.latency_s, tps=r.tokens_per_second,
           usage=r.usage.__dict__ if r.usage else None)


def test_live_text_stream(client):
    deltas = []
    st = client.stream_chat([user_message("用一句话介绍北京。")], max_tokens=64, on_delta=deltas.append)
    r = st.result()
    assert len(deltas) > 3 and r.content == "".join(deltas) and r.first_token_s < r.latency_s
    record("text_stream", content=r.content, deltas=len(deltas), headers_s=r.headers_s,
           first_token_s=r.first_token_s, latency_s=r.latency_s, tps=r.tokens_per_second,
           usage=r.usage.__dict__ if r.usage else None)


def test_live_multi_turn(client):
    msgs = [system_message("你是一个简洁的助手。"), user_message("请记住暗号：蓝色鲸鱼。只回答“好的”。")]
    r1 = client.chat(msgs, max_tokens=16)
    msgs += [{"role": "assistant", "content": r1.content}, user_message("刚才的暗号是什么？只回答暗号。")]
    r2 = client.chat(msgs, max_tokens=16)
    assert "蓝色鲸鱼" in r2.content
    record("multi_turn", first=r1.content, second=r2.content)


def _menus_found(text):
    return [m for m in MENUS if m.lower() in text.lower()]


QUESTION = ("List the menu names in the menu bar at the top-left corner of this screenshot. "
            "Output only the names, separated by commas.")


def test_live_vision_png(client, shot_png):
    r = client.chat([user_message(QUESTION, [shot_png])], max_tokens=64)
    found = _menus_found(r.content)
    assert len(found) >= 4, r.content
    assert r.images[0]["width"] == 1708 and r.images[0]["height"] == 952
    assert r.usage.prompt_tokens > shot_png.expected_tokens   # image counted as image tokens, not text
    record("vision_png", content=r.content, menus_found=found, image=shot_png.describe(), sent=r.images,
           latency_s=r.latency_s, usage=r.usage.__dict__, timings=r.timings.__dict__ if r.timings else None)


def test_live_vision_jpeg_stream(client):
    img = encode_image(SHOT, fmt="jpeg", max_tokens=1100)
    deltas = []
    r = client.stream_chat([user_message(QUESTION, [img])], max_tokens=64, on_delta=deltas.append).result()
    found = _menus_found(r.content)
    assert len(found) >= 4, r.content
    assert r.images[0]["mime"] == "image/jpeg" and (r.images[0]["width"], r.images[0]["height"]) == img.sent_size
    assert len(deltas) > 1
    record("vision_jpeg_stream", content=r.content, menus_found=found, image=img.describe(),
           headers_s=r.headers_s, first_token_s=r.first_token_s, latency_s=r.latency_s, deltas=len(deltas),
           usage=r.usage.__dict__ if r.usage else None, timings=r.timings.__dict__ if r.timings else None)


def test_live_uitars_native_action_parse_only(client, shot_png):
    r = client.chat(build_computer_use_messages("Click the \"Help\" menu.", shot_png), max_tokens=200)
    p = parse_uitars_output(r.content)
    assert p.ok and p.actions[0].action_type == "click" and p.actions[0].start is not None, r.content
    record("uitars_native", raw=r.content, action=p.actions[0].action_type, raw_point=p.actions[0].start,
           sent_size=shot_png.sent_size, latency_s=r.latency_s, note="parsed only; nothing executed")


def test_live_json_object_and_schema(client):
    schema = {"type": "object", "properties": {"answer": {"type": "integer"}}, "required": ["answer"]}
    msgs = [user_message("3加4等于几？用 JSON 回答，字段 answer。")]
    a = client.chat_json(msgs, schema=schema, max_tokens=32)
    b = client.chat_json(msgs, schema=schema, mode="json_schema", max_tokens=32)
    assert a.data == {"answer": 7} and b.data == {"answer": 7}, (a.result.content, b.result.content)
    record("json", json_object=a.result.content, json_schema=b.result.content)


def _slots_processing(client):
    try:
        r = httpx.get(client.config.server_root + "/slots", timeout=3)
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    return any(s.get("is_processing") for s in r.json())


def test_live_cancel_stream(client):
    st = client.stream_chat([user_message("从1开始数到300，用逗号分隔，不要省略。")], max_tokens=1200)
    got = []
    err = {}

    def consume():
        try:
            for d in st:
                got.append(d)
        except RequestCancelledError as e:
            err["partial"] = e.partial_text

    th = threading.Thread(target=consume)
    th.start()
    deadline = time.time() + 30
    while len(got) < 10 and time.time() < deadline:
        time.sleep(0.01)
    t0 = time.perf_counter()
    st.cancel()
    th.join(5)
    stop_s = time.perf_counter() - t0
    assert not th.is_alive() and "partial" in err and stop_s < 1.0
    time.sleep(0.5)
    processing = _slots_processing(client)
    assert processing in (False, None)
    assert client.health().online
    r = client.chat([user_message("回答OK")], max_tokens=8)   # server still usable
    record("cancel", deltas_before_cancel=len(got), stop_s=stop_s, slot_processing_after=processing,
           partial=err["partial"][:120], followup=r.content, result=st.result().cancelled)


def test_live_read_timeout_then_recovery(client):
    short = LocalModelClient(ModelClientConfig.load(read_timeout=0.3, max_retries=0))
    t0 = time.perf_counter()
    with pytest.raises(ModelTimeoutError):
        short.chat([user_message("写一段300字的介绍长城的文章。")], max_tokens=400)
    elapsed = time.perf_counter() - t0
    short.close()
    time.sleep(0.5)
    processing = _slots_processing(client)
    assert client.health().online
    record("timeout", raised_after_s=elapsed, slot_processing_after=processing)


def test_live_offline_server_reports_error_no_fallback():
    off = LocalModelClient(ModelClientConfig(base_url="http://127.0.0.1:8099/v1", max_retries=1, retry_backoff=0.1))
    h = off.health()
    assert not h.online and h.status == "offline"
    t0 = time.perf_counter()
    with pytest.raises(ModelUnavailableError) as ei:
        off.chat([user_message("hi")])
    record("offline", status=h.status, errors=h.errors, error=str(ei.value), elapsed_s=time.perf_counter() - t0)
    off.close()
