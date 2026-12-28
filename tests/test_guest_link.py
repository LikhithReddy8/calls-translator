"""Public /test link (zero API): guests can test calls, never see the access key, and have their own caps."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
import pytest

APP_DIR = Path(__file__).resolve().parent.parent
for _p in (APP_DIR, APP_DIR / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import server  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402

KEY = "s3cret-key"
OWNER = {"Cookie": f"ct_access={KEY}"}
PAIR = {"lang_a": "en-IN", "lang_b": "kn-IN"}


def _ip(n=7, **extra):
    return {"CF-Connecting-IP": f"203.0.113.{n}", **extra}


def _guest(n=7):
    return _ip(n, Cookie="ct_guest=1")


def _run(body, *, key=KEY, **over):
    async def run():
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"ACCESS_KEY": key}):
            cfg = dataclasses.replace(_make_cfg(td), **{"guest_daily_calls": 15, "max_concurrent_rooms": 30,
                                                       "guest_max_rooms": 30, **over})
            app = server.create_app(cfg)
            async with TestClient(TestServer(app)) as c:
                c.session.cookie_jar.clear()
                await body(app, c)
    asyncio.run(run())


async def _get(c, path, headers):
    c.session.cookie_jar.clear()
    return await c.get(path, headers=headers, allow_redirects=False)


async def _post(c, path, headers, body=None):
    c.session.cookie_jar.clear()
    return await c.post(path, headers=headers, json=body or {})


def test_guest_opens_test_page_without_key_and_home_leads_back_to_it():
    async def body(app, c):
        r = await _get(c, "/test", _ip())
        assert r.status == 200 and r.cookies["ct_guest"].value == "1"
        for path in ("/", "/memories", "/autotalk"):
            r = await _get(c, path, _guest())
            assert (r.status, r.headers["Location"]) == (302, "/test"), path
        for path in ("/try", "/privacy", "/static/style.css", "/api/languages"):
            assert (await _get(c, path, _guest())).status == 200, path
        # Without opening /test first, everything stays locked.
        for path in ("/", "/try", "/api/status"):
            assert (await _get(c, path, _ip())).status == 403, path
    _run(body)


def test_guest_cannot_use_paid_extras_or_see_usage():
    async def body(app, c):
        for path in ("/api/autotalk", "/api/memories", "/api/demo/run", "/twilio/twiml", "/api/rooms/x/memory"):
            assert (await _post(c, path, _guest())).status == 403, path
        assert (await _get(c, "/api/greeting/kn-IN", _guest())).status == 403
        d = await (await _get(c, "/api/status", _guest())).json()
        assert d["limits"]["max_call_seconds"] == 120 and d["limits"]["max_calls_per_ip_day"] == 3
        assert "usage" not in d and "models" not in d
    _run(body)


def test_access_key_never_reaches_a_guest():
    async def body(app, c):
        made = await _post(c, "/api/rooms", _guest(), PAIR)
        assert made.status == 201
        text = await made.text()
        rid = json.loads(text)["room_id"]
        info = await (await _get(c, f"/api/rooms/{rid}", _guest())).text()
        assert KEY not in text and KEY not in info
        assert json.loads(info)["max_call_seconds"] == 120
        # The owner's own rooms still get the one-tap link, and guests cannot look at them.
        mine = await (await _post(c, "/api/rooms", _ip(1, **OWNER), PAIR)).json()
        assert KEY in mine["callee_url"]
        for path in (f"/api/rooms/{mine['room_id']}", f"/ws/call/{mine['room_id']}/caller"):
            assert (await _get(c, path, _guest())).status == 403, path
    _run(body)


def test_friend_opens_a_guest_invite_but_not_a_private_one():
    async def body(app, c):
        rid = (await (await _post(c, "/api/rooms", _guest(), PAIR)).json())["room_id"]
        r = await _get(c, f"/call/{rid}?role=callee", _ip(8))
        assert r.status == 200 and r.cookies["ct_guest"].value == "1"
        mine = (await (await _post(c, "/api/rooms", _ip(1, **OWNER), PAIR)).json())["room_id"]
        assert (await _get(c, f"/call/{mine}?role=callee", _ip(8))).status == 403
    _run(body)


def test_guest_caps_are_per_person_and_separate_from_the_owner():
    async def body(app, c):
        for _ in range(3):
            assert (await _post(c, "/api/rooms", _guest(7), PAIR)).status == 201
        assert (await _post(c, "/api/rooms", _guest(7), PAIR)).status == 429
        assert (await _post(c, "/api/rooms", _guest(8), PAIR)).status == 201
        assert (await _post(c, "/api/rooms", _guest(9), PAIR)).status == 429  # 4 a day in total here
        assert app[server.LIMITER_KEY].status()["calls_today"] == 0
        assert (await _post(c, "/api/rooms", _ip(7, **OWNER), PAIR)).status == 201
    _run(body, guest_daily_calls=4)


def test_guests_leave_call_slots_free_for_the_owner():
    async def body(app, c):
        assert (await _post(c, "/api/rooms", _guest(7), PAIR)).status == 201
        assert (await _post(c, "/api/rooms", _guest(8), PAIR)).status == 503
        assert (await _post(c, "/api/rooms", _ip(1, **OWNER), PAIR)).status == 201
    _run(body, guest_max_rooms=1, max_concurrent_rooms=4)


def test_guest_link_is_off_by_default():
    async def body(app, c):
        assert (await _get(c, "/test", _ip())).status == 403
        assert (await _get(c, "/try", _guest())).status == 403
    _run(body, guest_daily_calls=0)


def test_opening_the_key_link_upgrades_a_guest():
    async def body(app, c):
        r = await _get(c, f"/?key={KEY}", _guest())
        assert r.status == 302 and r.cookies["ct_access"].value == KEY and r.cookies["ct_guest"]["max-age"] in ("0", 0)
        both = _ip(7, Cookie=f"ct_access={KEY}; ct_guest=1")
        assert (await _get(c, "/", both)).status == 200
        assert "ct_guest" not in (await _get(c, "/test", _ip(7, **OWNER))).cookies
    _run(body)


@pytest.mark.parametrize("trusted,expect", [("", "172.17.0.1"), ("172.17.0.1", "203.0.113.7")])
def test_docker_gateway_can_be_trusted_for_the_real_visitor_address(monkeypatch, trusted, expect):
    class Req:
        remote = "172.17.0.1"
        headers = {"CF-Connecting-IP": "203.0.113.7"}
    monkeypatch.setenv("TRUSTED_PROXIES", trusted)
    assert server._client_ip(Req()) == expect
