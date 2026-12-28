"""Mock-HTTP tests for model_client (no real server needed)."""
from __future__ import annotations

import base64
import io
import json
import threading
import time

import httpx
import pytest
from PIL import Image

from model_client import (CapabilityError, ChatStream, ConfigError, ConversationContext, LocalModelClient,
                          ModelClientConfig, ModelHTTPError, ModelResponseError, ModelTimeoutError,
                          ModelUnavailableError, RequestCancelledError, encode_image, iter_sse_events,
                          system_message, user_message)

MODEL_ID = "ui-tars-served-id"   # deliberately different from the GGUF file name
MODELS = {
    "models": [{"name": "UI-TARS-1.5-7B.Q8_0.gguf", "model": "UI-TARS-1.5-7B.Q8_0.gguf",
                "capabilities": ["completion", "multimodal"]}],
    "object": "list",
    "data": [{"id": MODEL_ID, "aliases": ["UI-TARS-1.5-7B.Q8_0.gguf"], "object": "model", "owned_by": "llamacpp",
              "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
              "meta": {"n_ctx": 32768, "n_ctx_train": 128000, "n_params": 7615616512, "size": 8092571648}}],
}
PROPS = {"model_path": "UI-TARS-1.5-7B.Q8_0.gguf", "modalities": {"vision": True, "audio": False},
         "default_generation_settings": {"n_ctx": 32768}, "build_info": "b13662-532f04bf6"}
TIMINGS = {"prompt_n": 29, "prompt_ms": 45.0, "prompt_per_second": 640.0, "predicted_n": 6,
           "predicted_ms": 64.0, "predicted_per_second": 77.0, "cache_n": 0}


def completion(content="1+1等于2。", finish="stop"):
    return {"choices": [{"finish_reason": finish, "index": 0, "message": {"role": "assistant", "content": content}}],
            "model": MODEL_ID, "usage": {"completion_tokens": 6, "prompt_tokens": 29, "total_tokens": 35,
                                         "prompt_tokens_details": {"cached_tokens": 0}},
            "timings": TIMINGS}


def sse(obj) -> bytes:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode()


def delta(text=None, finish=None, **extra):
    d = {} if text is None else {"content": text}
    c = {"choices": [{"index": 0, "delta": d, "finish_reason": finish}], "model": MODEL_ID}
    c.update(extra)
    return c


def stream_body(pieces=("Hel", "lo", "!")):
    yield b": keep-alive comment\n\n"
    yield sse(delta(None) | {"choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]})
    for p in pieces:
        yield sse(delta(p))
    yield sse(delta(None, "stop", timings=TIMINGS))
    yield sse({"choices": [], "model": MODEL_ID, "usage": {"completion_tokens": 3, "prompt_tokens": 10,
                                                          "total_tokens": 13}})
    yield b"data: [DONE]\n\n"


class FakeServer:
    def __init__(self, *, vision=True, health_status=200):
        self.requests: list[httpx.Request] = []
        self.vision = vision
        self.health_status = health_status
        self.chat_handler = lambda req: httpx.Response(200, json=completion())

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        p = request.url.path
        if p == "/health":
            if self.health_status == 200:
                return httpx.Response(200, json={"status": "ok"})
            return httpx.Response(self.health_status, json={"error": {"message": "Loading model", "code": 503}})
        if p == "/v1/models":
            return httpx.Response(200, json=MODELS)
        if p == "/props":
            props = json.loads(json.dumps(PROPS))
            props["modalities"]["vision"] = self.vision
            return httpx.Response(200, json=props)
        if p == "/v1/chat/completions":
            return self.chat_handler(request)
        return httpx.Response(404, json={"error": {"message": "not found"}})

    def chat_bodies(self):
        return [json.loads(r.content) for r in self.requests if r.url.path == "/v1/chat/completions"]


def make_client(server, **cfg) -> LocalModelClient:
    cfg.setdefault("retry_backoff", 0)
    return LocalModelClient(ModelClientConfig(**cfg), transport=httpx.MockTransport(server))


def png_bytes(w, h, color=(10, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


# ------------------------------------------------------------------ config
def test_config_defaults_and_local_only():
    c = ModelClientConfig()
    assert c.base_url == "http://127.0.0.1:8080/v1" and c.server_root == "http://127.0.0.1:8080"
    for url in ("https://api.openai.com/v1", "http://example.com:8080/v1", "http://8.8.8.8:8080/v1"):
        with pytest.raises(ConfigError):
            ModelClientConfig(base_url=url)
    with pytest.raises(ConfigError):
        ModelClientConfig(base_url="http://192.168.1.20:8080/v1")
    assert ModelClientConfig(base_url="http://192.168.1.20:8080/v1", allow_lan=True).allow_lan
    assert ModelClientConfig(base_url="http://localhost:9000/v1/").base_url == "http://localhost:9000/v1"


def test_config_load_toml_env_and_overrides(tmp_path, monkeypatch):
    cfgdir = tmp_path / "config"
    cfgdir.mkdir()
    f = cfgdir / "model_client.toml"
    f.write_text('[model_client]\nbase_url = "http://127.0.0.1:8081/v1"\nread_timeout = 12.5\n'
                 'raw_log_dir = "logs/x"\nmax_retries = 4\n', encoding="utf-8")
    monkeypatch.setenv("LCA_MODEL_API_KEY", "secret-key")
    c = ModelClientConfig.load(f, connect_timeout=2.0)
    assert (c.base_url, c.read_timeout, c.max_retries, c.connect_timeout) == ("http://127.0.0.1:8081/v1", 12.5, 4, 2.0)
    assert c.api_key == "secret-key" and "secret-key" not in repr(c)
    assert c.raw_log_dir == str((tmp_path / "logs" / "x").resolve())
    f.write_text("[model_client]\nbogus = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        ModelClientConfig.load(f)


def test_api_key_header_sent():
    srv = FakeServer()
    with make_client(srv, api_key="k123") as cl:
        cl.health()
    assert all(r.headers.get("authorization") == "Bearer k123" for r in srv.requests)


# ------------------------------------------------------------------ health / models
def test_health_online_reports_models_vision_and_latency():
    srv = FakeServer()
    with make_client(srv) as cl:
        h = cl.health()
    assert h.online and h.status == "ok"
    assert h.model_id == MODEL_ID and h.model_path == "UI-TARS-1.5-7B.Q8_0.gguf"
    assert h.vision is True and h.n_ctx == 32768 and h.build_info.startswith("b13662")
    assert set(h.checks) == {"health", "models", "props"} and all(c.ok for c in h.checks.values())
    assert h.latency_ms is not None and h.latency_ms >= 0
    m = h.models[0]
    assert m.supports_images is True and m.capabilities == ["completion", "multimodal"] and m.n_params == 7615616512


def test_health_offline_and_ensure_online():
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)
    cl = LocalModelClient(ModelClientConfig(retry_backoff=0), transport=httpx.MockTransport(refuse))
    h = cl.health()
    assert not h.online and h.status == "offline" and "ConnectError" in h.errors[0]
    with pytest.raises(ModelUnavailableError, match="No other model provider"):
        cl.ensure_online()
    with pytest.raises(ModelUnavailableError):
        cl.chat([user_message("hi")])


def test_health_loading_503():
    srv = FakeServer(health_status=503)
    with make_client(srv) as cl:
        h = cl.health()
    assert not h.online and h.status == "loading"


def test_model_id_comes_from_v1_models_not_gguf_name():
    srv = FakeServer()
    with make_client(srv) as cl:
        assert cl.resolve_model() == MODEL_ID
        cl.chat([user_message("hi")])
    assert srv.chat_bodies()[0]["model"] == MODEL_ID


def test_use_model_accepts_alias_and_rejects_unknown():
    srv = FakeServer()
    with make_client(srv) as cl:
        assert cl.use_model("UI-TARS-1.5-7B.Q8_0.gguf").id == MODEL_ID
        assert cl.current_model == MODEL_ID
        with pytest.raises(ConfigError):
            cl.use_model("some-other-model")


# ------------------------------------------------------------------ text chat
def test_chat_text_body_and_result():
    srv = FakeServer()
    with make_client(srv) as cl:
        res = cl.chat([system_message("你是助手"), user_message("1+1?")], temperature=0.2, max_tokens=64,
                      stop=["\n\n", "Observation:"], seed=7)
    body = srv.chat_bodies()[0]
    assert body["messages"] == [{"role": "system", "content": "你是助手"}, {"role": "user", "content": "1+1?"}]
    assert (body["temperature"], body["max_tokens"], body["stop"], body["seed"], body["stream"]) == \
        (0.2, 64, ["\n\n", "Observation:"], 7, False)
    assert res.content == "1+1等于2。" and res.finish_reason == "stop" and not res.streamed
    assert res.usage.completion_tokens == 6 and res.timings.predicted_per_second == 77.0
    assert res.tokens_per_second == 77.0 and res.raw["timings"] == TIMINGS


def test_multi_turn_messages_sent_in_order():
    srv = FakeServer()
    ctx = ConversationContext("system prompt")
    ctx.add_user("记住暗号：蓝色鲸鱼").add_assistant("好的").add_user("暗号是什么？")
    with make_client(srv) as cl:
        cl.chat(ctx.messages())
    roles = [(m["role"], m["content"]) for m in srv.chat_bodies()[0]["messages"]]
    assert roles == [("system", "system prompt"), ("user", "记住暗号：蓝色鲸鱼"), ("assistant", "好的"),
                     ("user", "暗号是什么？")]


def test_extra_cannot_override_reserved_keys():
    with make_client(FakeServer()) as cl:
        with pytest.raises(ValueError):
            cl.chat([user_message("x")], extra={"stream": True})


def test_http_error_status_maps_to_model_http_error():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(400, json={"error": {"message": "bad request: max_tokens"}})
    with make_client(srv) as cl:
        with pytest.raises(ModelHTTPError) as ei:
            cl.chat([user_message("x")])
    assert ei.value.status_code == 400 and "max_tokens" in str(ei.value)


def test_non_json_response_raises_model_response_error():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, text="<html>oops</html>")
    with make_client(srv) as cl:
        with pytest.raises(ModelResponseError):
            cl.chat([user_message("x")])


# ------------------------------------------------------------------ errors, timeouts, retries
def test_read_timeout_maps_to_model_timeout_error_without_retry():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/v1/chat/completions":
            raise httpx.ReadTimeout("timed out", request=request)
        return FakeServer()(request)

    cl = LocalModelClient(ModelClientConfig(retry_backoff=0, max_retries=3), transport=httpx.MockTransport(handler))
    with pytest.raises(ModelTimeoutError):
        cl.chat([user_message("x")])
    assert calls.count("/v1/chat/completions") == 1   # generation must not be silently re-run


def test_connect_error_retries_then_fails():
    calls = []

    def handler(request):
        if request.url.path == "/v1/chat/completions":
            calls.append(1)
            raise httpx.ConnectError("refused", request=request)
        return FakeServer()(request)

    cl = LocalModelClient(ModelClientConfig(retry_backoff=0, max_retries=2), transport=httpx.MockTransport(handler))
    with pytest.raises(ModelUnavailableError, match="after 3 attempt"):
        cl.chat([user_message("x")])
    assert len(calls) == 3


def test_503_is_retried_then_succeeds():
    srv = FakeServer()
    state = {"n": 0}

    def handler(req):
        state["n"] += 1
        if state["n"] < 3:
            return httpx.Response(503, json={"error": {"message": "Loading model"}})
        return httpx.Response(200, json=completion("ok"))

    srv.chat_handler = handler
    with make_client(srv, max_retries=2) as cl:
        assert cl.chat([user_message("x")]).content == "ok"
    assert state["n"] == 3


# ------------------------------------------------------------------ streaming
def test_sse_parser_handles_comments_multiline_and_missing_trailing_blank():
    lines = [": comment", "event: message", "data: a", "data: b", "", "data: [DONE]"]
    assert list(iter_sse_events(lines)) == ["a\nb", "[DONE]"]


def test_stream_text_deltas_and_metrics():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"},
                                                  content=stream_body())
    seen = []
    states = []
    cl = LocalModelClient(ModelClientConfig(retry_backoff=0), transport=httpx.MockTransport(srv),
                          status_callback=lambda s, i: states.append(s))
    st = cl.stream_chat([user_message("hi")], on_delta=seen.append)
    assert isinstance(st, ChatStream)
    deltas = list(st)
    res = st.result()
    assert deltas == ["Hel", "lo", "!"] == seen
    assert res.content == "Hello!" and res.streamed and not res.cancelled and res.finish_reason == "stop"
    assert res.first_token_s is not None and res.first_token_s <= res.latency_s and res.headers_s is not None
    assert res.timings.predicted_per_second == 77.0 and res.usage.completion_tokens == 3
    assert res.chunks == 6
    body = srv.chat_bodies()[0]
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
    assert states == ["request_sent", "waiting_first_token", "generating", "done"]


def test_stream_is_incremental_not_buffered():
    """The first delta must reach the caller while the server is still holding back the rest."""
    release = threading.Event()

    def body():
        yield sse(delta("first"))
        assert release.wait(5), "test did not release the server"
        yield sse(delta(" second", "stop"))
        yield b"data: [DONE]\n\n"

    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, content=body())
    with make_client(srv) as cl:
        st = cl.stream_chat([user_message("x")])
        it = iter(st)
        assert next(it) == "first"           # received before the server sent the remainder
        assert not st.finished
        release.set()
        assert list(it) == [" second"]
        assert st.result().content == "first second"


def test_stream_cancel_from_another_thread():
    def body():
        for i in range(200):
            yield sse(delta(f"t{i} "))
            time.sleep(0.01)
        yield sse(delta(None, "stop"))

    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, content=body())
    got = []
    with make_client(srv) as cl:
        st = cl.stream_chat([user_message("count")])

        def consume():
            try:
                for d in st:
                    got.append(d)
            except RequestCancelledError as e:
                got.append(("cancelled", e.partial_text))

        th = threading.Thread(target=consume)
        th.start()
        while len(got) < 5:
            time.sleep(0.005)
        t0 = time.perf_counter()
        st.cancel()
        th.join(2)
    assert not th.is_alive() and time.perf_counter() - t0 < 1.0
    assert got[-1][0] == "cancelled" and got[-1][1].startswith("t0 t1 t2 t3 t4")
    res = st.result()
    assert res.cancelled and res.error.startswith("RequestCancelledError") and len(got) < 100


def test_stream_with_block_break_closes_and_marks_cancelled():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, content=stream_body(("a", "b", "c", "d")))
    with make_client(srv) as cl:
        with cl.stream_chat([user_message("x")]) as st:
            for d in st:
                break
        res = st.result()
    assert res.cancelled and res.content == "a"


def test_stream_interrupted_by_server_maps_to_unavailable():
    def body():
        yield sse(delta("partial"))
        raise httpx.RemoteProtocolError("peer closed connection")

    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, content=body())
    with make_client(srv) as cl:
        st = cl.stream_chat([user_message("x")])
        with pytest.raises(ModelUnavailableError, match="stream interrupted"):
            list(st)
    assert st.result().content == "partial" and st.result().error


def test_stream_error_event_and_http_error():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, content=iter([sse({"error": {"message": "context full"}})]))
    with make_client(srv) as cl:
        with pytest.raises(ModelResponseError, match="context full"):
            cl.stream_chat([user_message("x")]).result()
    srv.chat_handler = lambda req: httpx.Response(500, json={"error": {"message": "boom"}})
    with make_client(srv) as cl:
        with pytest.raises(ModelHTTPError, match="boom"):
            list(cl.stream_chat([user_message("x")]))


def test_stream_read_timeout_maps_to_timeout():
    def body():
        yield sse(delta("x"))
        raise httpx.ReadTimeout("read timed out")

    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, content=body())
    with make_client(srv) as cl:
        with pytest.raises(ModelTimeoutError):
            list(cl.stream_chat([user_message("x")]))


def test_ask_uses_configured_mode():
    srv = FakeServer()
    srv.chat_handler = lambda req: (httpx.Response(200, content=stream_body()) if json.loads(req.content)["stream"]
                                    else httpx.Response(200, json=completion("plain")))
    with make_client(srv, stream=True) as cl:
        assert cl.ask([user_message("x")]).streamed
    with make_client(srv, stream=False) as cl:
        assert cl.ask([user_message("x")]).content == "plain"


# ------------------------------------------------------------------ JSON
def test_json_object_with_schema():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, json=completion('{"answer": 7}'))
    schema = {"type": "object", "properties": {"answer": {"type": "integer"}}, "required": ["answer"]}
    with make_client(srv) as cl:
        jr = cl.chat_json([user_message("3+4")], schema=schema)
    assert jr.data == {"answer": 7}
    assert srv.chat_bodies()[0]["response_format"] == {"type": "json_object", "schema": schema}


def test_json_schema_mode_and_fenced_output():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, json=completion('```json\n{"ok": true}\n```'))
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
    with make_client(srv) as cl:
        jr = cl.chat_json([user_message("x")], schema=schema, mode="json_schema", schema_name="flag")
    assert jr.data == {"ok": True}
    rf = srv.chat_bodies()[0]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["schema"] == schema and rf["json_schema"]["name"] == "flag"


def test_invalid_json_raises_and_keeps_raw():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, json=completion("Thought: no json here"))
    with make_client(srv) as cl:
        with pytest.raises(ModelResponseError) as ei:
            cl.chat_json([user_message("x")])
    assert ei.value.raw == "Thought: no json here"


# ------------------------------------------------------------------ images / vision
def test_encode_png_resized_to_model_size_keeps_original_size():
    img = encode_image(png_bytes(2560, 1440))
    assert img.mime == "image/png" and img.original_size == (2560, 1440) and img.sent_size == (1708, 952)
    assert img.resized and img.aligned_to_patch_grid and img.expected_tokens == 2074 and not img.server_may_rescale
    head, b64 = img.data_url.split(",", 1)
    assert head == "data:image/png;base64"
    assert Image.open(io.BytesIO(base64.b64decode(b64))).size == (1708, 952)


def test_encode_jpeg_and_pil_source():
    img = encode_image(Image.new("RGBA", (1920, 1080), (1, 2, 3, 255)), fmt="jpg")
    assert img.mime == "image/jpeg" and img.data_url.startswith("data:image/jpeg;base64,")
    raw = base64.b64decode(img.data_url.split(",", 1)[1])
    assert raw[:3] == b"\xff\xd8\xff" and Image.open(io.BytesIO(raw)).size == img.sent_size


def test_encode_forwards_original_bytes_when_no_change_needed(tmp_path):
    data = png_bytes(1708, 952)
    p = tmp_path / "shot.png"
    p.write_bytes(data)
    img = encode_image(p)
    assert not img.resized and base64.b64decode(img.data_url.split(",", 1)[1]) == data
    raw = encode_image(png_bytes(2560, 1440), resize=False)
    assert raw.sent_size == (2560, 1440) and raw.server_may_rescale


def test_vision_request_sends_image_part_and_records_sizes():
    srv = FakeServer()
    img = encode_image(png_bytes(2560, 1440))
    with make_client(srv) as cl:
        res = cl.chat([user_message("描述截图", [img])])
    content = srv.chat_bodies()[0]["messages"][0]["content"]
    assert content[0]["type"] == "image_url" and content[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert content[1] == {"type": "text", "text": "描述截图"}
    assert res.images == [{"mime": "image/png", "width": 1708, "height": 952, "bytes": img.byte_size,
                           "aligned_to_patch_grid": True, "tokens_if_not_rescaled": 2074}]
    assert "base64," not in json.dumps(res.request)       # sanitized copy does not inline the image


def test_text_only_model_rejects_images_before_sending():
    srv = FakeServer(vision=False)
    with make_client(srv) as cl:
        with pytest.raises(CapabilityError):
            cl.chat([user_message("x", [encode_image(png_bytes(64, 64))])])
    assert srv.chat_bodies() == []


def test_image_misuse_is_rejected():
    img = encode_image(png_bytes(64, 64))
    with make_client(FakeServer()) as cl:
        with pytest.raises(ValueError, match="plain text"):
            cl.chat([{"role": "user", "content": img.data_url}])
        with pytest.raises(ValueError, match="local base64"):
            cl.chat([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://x/y.png"}}]}])
        jpeg_bytes_as_png = img.data_url.replace("image/png", "image/jpeg")
        with pytest.raises(ValueError, match="declares image/jpeg"):
            cl.chat([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": jpeg_bytes_as_png}}]}])
    with pytest.raises(TypeError):
        user_message("x", ["not-an-ImageInput"])


def test_vision_stream():
    srv = FakeServer()
    srv.chat_handler = lambda req: httpx.Response(200, content=stream_body(("菜单", "栏")))
    with make_client(srv) as cl:
        res = cl.stream_chat([user_message("x", [encode_image(png_bytes(1232, 672))])]).result()
    assert res.content == "菜单栏" and res.images[0]["width"] == 1232


# ------------------------------------------------------------------ context + logging
def test_context_keeps_only_newest_images():
    ctx = ConversationContext("sys", max_images=1)
    a, b = encode_image(png_bytes(56, 56, (1, 1, 1))), encode_image(png_bytes(56, 56, (2, 2, 2)))
    ctx.add_user("first", [a]).add_assistant("r1").add_user("second", [b])
    assert ctx.image_count() == 1
    msgs = ctx.messages()
    assert msgs[0] == {"role": "system", "content": "sys"}
    assert msgs[1]["content"][0] == {"type": "text", "text": "[earlier screenshot omitted]"}
    assert msgs[3]["content"][0]["image_url"]["url"] == b.data_url
    assert ctx.raw_outputs == ["r1"]


def test_context_message_window_never_starts_with_assistant():
    ctx = ConversationContext(max_messages=3)
    for i in range(5):
        ctx.add_user(f"u{i}").add_assistant(f"a{i}")
    msgs = ctx.messages()
    assert msgs[0]["role"] == "user" and len(msgs) <= 3 and msgs[-1]["content"] == "a4"


def test_raw_log_written_without_base64(tmp_path):
    srv = FakeServer()
    srv.chat_handler = lambda req: (httpx.Response(200, content=stream_body()) if json.loads(req.content)["stream"]
                                    else httpx.Response(200, json=completion()))
    with make_client(srv, raw_log_dir=str(tmp_path)) as cl:
        cl.chat([user_message("x", [encode_image(png_bytes(56, 56))])])
        cl.stream_chat([user_message("y")], ).result()
    files = list(tmp_path.glob("model_calls_*.jsonl"))
    lines = files[0].read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2 and "base64," not in lines[0]
    rec = json.loads(lines[0])
    assert rec["response"]["content"] == "1+1等于2。" and rec["response"]["raw"]["timings"] == TIMINGS
    assert json.loads(lines[1])["kind"] == "stream"
