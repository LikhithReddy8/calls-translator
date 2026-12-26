"""M210 (zero live API): Mocked tests for TTS_PRONUNCIATION_DICT upload, cache reuse, model filter, and fallback."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
for _p in (APP_DIR, APP_DIR / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from calls_translator import pronunciation_dict, sarvam_client  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402


class _FakeWS:
    def __init__(self) -> None:
        self.state = type("S", (), {"name": "OPEN"})()
        self.sent: list[dict] = []

    async def send(self, payload: str) -> None:
        self.sent.append(json.loads(payload))

    async def close(self) -> None:
        self.state.name = "CLOSED"


class TestM210PronunciationDict(unittest.TestCase):
    def test_evals_pronunciations_json_is_valid_and_bounded(self) -> None:
        data = json.loads(pronunciation_dict.DEFAULT_PRONUNCIATIONS_PATH.read_text(encoding="utf-8"))
        prons = data.get("pronunciations")
        self.assertIsInstance(prons, dict)
        self.assertGreaterEqual(len(prons), 6)
        for lang, mapping in prons.items():
            self.assertIsInstance(mapping, dict)
            self.assertLessEqual(len(mapping), 30, f"{lang} exceeds 30 entries")

    def test_upload_once_cache_reuse_and_put_on_change(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = dataclasses.replace(_make_cfg(td), sarvam_api_key="test-key", tts_pronunciation_dict=True)
                dict_file = Path(td) / "prons.json"
                dict_file.write_text('{"pronunciations":{"en-IN":{"BP":"B P"}}}', encoding="utf-8")

                calls: list[tuple[str, str]] = []

                def handler(request: httpx.Request) -> httpx.Response:
                    calls.append((request.method, str(request.url)))
                    if request.method == "POST":
                        return httpx.Response(200, json={"dictionary_id": "p_1234abcd"})
                    if request.method == "PUT":
                        return httpx.Response(200, json={"dictionary_id": "p_1234abcd"})
                    return httpx.Response(404)

                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    # First call uploads via POST
                    id1 = await pronunciation_dict.ensure_pronunciation_dict(cfg, dict_file, client)
                    self.assertEqual(id1, "p_1234abcd")
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(calls[0][0], "POST")

                    # Second call with unchanged file reuses cached id (0 HTTP calls)
                    id2 = await pronunciation_dict.ensure_pronunciation_dict(cfg, dict_file, client)
                    self.assertEqual(id2, "p_1234abcd")
                    self.assertEqual(len(calls), 1)

                    # Changing the file triggers PUT with ?dict_id=
                    dict_file.write_text('{"pronunciations":{"en-IN":{"BP":"B P","ECG":"E C G"}}}', encoding="utf-8")
                    id3 = await pronunciation_dict.ensure_pronunciation_dict(cfg, dict_file, client)
                    self.assertEqual(id3, "p_1234abcd")
                    self.assertEqual(len(calls), 2)
                    self.assertEqual(calls[1][0], "PUT")
                    self.assertIn("dict_id=p_1234abcd", calls[1][1])

        asyncio.run(run())

    def test_dict_id_only_on_bulbul_v4_flash_and_v3_and_absent_on_clone_or_env_off(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                # 1. Env OFF -> absent even for bulbul:v4-flash
                cfg_off = dataclasses.replace(_make_cfg(td), sarvam_api_key="test-key", tts_pronunciation_dict=False)
                pronunciation_dict._write_cache(cfg_off.cache_dir, "abc", "p_deadbeef")
                ws_off = _FakeWS()

                async def fake_connect_off(*args, **kwargs):
                    return ws_off

                with patch("calls_translator.sarvam_client.acquire_ws_open_slot", return_value=None), patch(
                    "calls_translator.sarvam_client.websockets.connect", side_effect=fake_connect_off
                ):
                    s_off = sarvam_client.PersistentTTSStream(cfg_off, "en-IN", model="bulbul:v4-flash")
                    await s_off.connect()
                    await s_off.close()
                self.assertNotIn("dict_id", ws_off.sent[0]["data"])

                # 2. Env ON -> present for bulbul:v4-flash and bulbul:v3, absent for CloneTTSStream
                cfg_on = dataclasses.replace(_make_cfg(td), sarvam_api_key="test-key", tts_pronunciation_dict=True)
                for model in ("bulbul:v4-flash", "bulbul:v3"):
                    ws = _FakeWS()

                    async def fake_connect(*args, **kwargs):
                        return ws

                    with patch("calls_translator.sarvam_client.acquire_ws_open_slot", return_value=None), patch(
                        "calls_translator.sarvam_client.websockets.connect", side_effect=fake_connect
                    ):
                        s = sarvam_client.PersistentTTSStream(cfg_on, "en-IN", model=model)
                        await s.connect()
                        await s.close()
                    self.assertEqual(ws.sent[0]["data"].get("dict_id"), "p_deadbeef", f"missing for {model}")

                ws_clone = _FakeWS()

                async def fake_connect_clone(*args, **kwargs):
                    return ws_clone

                with patch("calls_translator.sarvam_client.acquire_ws_open_slot", return_value=None), patch(
                    "calls_translator.sarvam_client.websockets.connect", side_effect=fake_connect_clone
                ):
                    sc = sarvam_client.CloneTTSStream(cfg_on, "en-IN", ref_wav=b"RIFF" + b"\x00" * 44)
                    await sc.connect()
                    await sc.close()
                self.assertNotIn("dict_id", ws_clone.sent[0]["data"])

        asyncio.run(run())

    def test_rest_client_passes_dict_id_only_for_supported_models(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                seen_payloads: list[dict] = []

                def handler(request: httpx.Request) -> httpx.Response:
                    seen_payloads.append(json.loads(request.content.decode("utf-8")))
                    return httpx.Response(200, json={"audios": ["UklGRg=="]})

                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                    cfg_v3 = dataclasses.replace(
                        _make_cfg(td), sarvam_api_key="k", tts_pronunciation_dict=True, premium_tts_model="bulbul:v3"
                    )
                    pronunciation_dict._write_cache(cfg_v3.cache_dir, "abc", "p_rest1234")
                    c_v3 = sarvam_client.PremiumTTSClient(cfg_v3, http_client=http)
                    await c_v3.synthesize_pcm("Take Dolo 650", "en-IN")
                    self.assertEqual(seen_payloads[-1].get("dict_id"), "p_rest1234")

                    cfg_other = dataclasses.replace(
                        _make_cfg(td), sarvam_api_key="k", tts_pronunciation_dict=True, premium_tts_model="other-model"
                    )
                    c_other = sarvam_client.PremiumTTSClient(cfg_other, http_client=http)
                    await c_other.synthesize_pcm("Take Dolo 650", "en-IN")
                    self.assertNotIn("dict_id", seen_payloads[-1])

        asyncio.run(run())

    def test_upload_failure_falls_back_to_empty_dict_id(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = dataclasses.replace(_make_cfg(td), sarvam_api_key="test-key", tts_pronunciation_dict=True)
                dict_file = Path(td) / "prons.json"
                dict_file.write_text('{"pronunciations":{"en-IN":{"BP":"B P"}}}', encoding="utf-8")

                def handler(_request: httpx.Request) -> httpx.Response:
                    return httpx.Response(500, json={"error": "server error"})

                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    did = await pronunciation_dict.ensure_pronunciation_dict(cfg, dict_file, client)
                    self.assertEqual(did, "")
                    self.assertEqual(pronunciation_dict.get_cached_dict_id(cfg.cache_dir), "")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
