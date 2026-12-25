import pytest
from aiohttp.test_utils import TestClient, TestServer

from calls_translator import server


@pytest.mark.asyncio
async def test_pages_send_security_headers(monkeypatch):
    monkeypatch.delenv("ACCESS_KEY", raising=False)
    app = server.create_app()
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/")
        assert r.headers["Referrer-Policy"] == "no-referrer"
        assert r.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
        assert "microphone=(self)" in r.headers["Permissions-Policy"]
