"""Tests for the local-only fault-injection practice website (no browser used)."""
from __future__ import annotations

import json
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from scripts.faults.server import FAULTS, HOST, render_page, start

EXTERNAL_URL_RE = re.compile(r"""(?:https?:)?//""", re.IGNORECASE)


@pytest.mark.parametrize("fault", FAULTS)
def test_each_fault_page_serves_cleanly_without_external_links(fault: str) -> None:
    with start(port=0) as srv:
        assert srv.host == "127.0.0.1"
        assert HOST == "127.0.0.1"
        assert srv.url.startswith("http://127.0.0.1:")

        with urlopen(f"{srv.url}/?fault={fault}", timeout=5) as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")

        assert "领取材料申请" in html
        assert "测试用户" in html
        assert fault in html
        assert EXTERNAL_URL_RE.search(html) is None, f"External link found in fault={fault}"

        if fault == "rename":
            assert 'aria-label="继续"' in html
            assert 'aria-label="确认领取"' in html
        else:
            assert 'aria-label="下一步"' in html
            assert 'aria-label="提交申请"' in html

        if fault == "popup":
            assert 'aria-label="关闭弹窗"' in html
        if fault == "slow":
            assert "5000" in html
        if fault == "disabled":
            assert 'aria-label="同意领取须知"' in html


def test_event_recording_and_invalid_fault() -> None:
    with start(port=0) as srv:
        assert srv.events() == []

        payload = json.dumps({"name": "name_filled", "detail": {"value": "测试用户"}}).encode("utf-8")
        req = Request(
            f"{srv.url}/event",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8")) == {"ok": True}

        recorded = srv.events()
        assert len(recorded) == 1
        assert recorded[0]["name"] == "name_filled"
        assert recorded[0]["detail"] == {"value": "测试用户"}
        assert isinstance(recorded[0]["time"], float)

        with urlopen(f"{srv.url}/events", timeout=5) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        assert len(body["events"]) == 1

        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"{srv.url}/?fault=does_not_exist", timeout=5)
        assert exc_info.value.code == 400


def test_hidden_parts_stay_hidden_and_the_page_does_not_name_its_fault() -> None:
    """The popup once covered every page: a later "display: flex" beat ".hidden"."""
    html = render_page("popup")
    assert "display: none !important" in html
    assert "故障" not in html.split("<body>")[1].split("<script>")[0]
