"""M203 (zero API): Verify all 110 ordered language pairs have a primary model + fallback chain."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.languages import LANGUAGES  # noqa: E402
from calls_translator.model_router import (  # noqa: E402
    DEFAULT_TABLE_PATH,
    GEMMA4,
    MODEL_URLS,
    SARVAM_105B,
    ModelRouter,
    default_order,
)


class TestM203RoutingCoverage(unittest.TestCase):
    def _all_110_pairs(self) -> list[tuple[str, str]]:
        langs = list(LANGUAGES.keys())
        self.assertEqual(len(langs), 11)
        pairs = [(a, b) for a in langs for b in langs if a != b]
        self.assertEqual(len(pairs), 110)
        return pairs

    def test_all_110_pairs_have_primary_and_fallback_chain(self) -> None:
        router = ModelRouter()
        table_routes = json.loads(DEFAULT_TABLE_PATH.read_text(encoding="utf-8")).get("routes") or {}
        measured_count = 0
        unmeasured_count = 0

        for src, tgt in self._all_110_pairs():
            cands = router.candidates(src, tgt)
            self.assertGreaterEqual(len(cands), 2, f"{src}>{tgt} missing fallback candidates")
            self.assertEqual(len(cands), len(set(cands)), f"{src}>{tgt} has duplicate candidates")

            primary, url = router.pick(src, tgt)
            self.assertIn(primary, MODEL_URLS)
            self.assertEqual(url, MODEL_URLS[primary])

            nxt = router.next_after(primary, src, tgt)
            self.assertIsNotNone(nxt, f"{src}>{tgt} has no next_after fallback")
            fb_model, fb_url = nxt  # type: ignore[misc]
            self.assertNotEqual(fb_model, primary)
            self.assertEqual(fb_url, MODEL_URLS[fb_model])

            if f"{src}>{tgt}" in table_routes:
                measured_count += 1
            else:
                unmeasured_count += 1
                # Unmeasured pairs must use default_order(src, tgt) cleanly
                self.assertEqual(cands, default_order(src, tgt))

        self.assertEqual(measured_count, 36)
        self.assertEqual(unmeasured_count, 74)

    def test_benched_errors_fall_through_for_every_pair(self) -> None:
        now = [100.0]
        router = ModelRouter(clock=lambda: now[0])
        for src, tgt in self._all_110_pairs():
            # Reset health per pair by using a fresh router or benching primary
            r = ModelRouter(clock=lambda: now[0])
            primary, _ = r.pick(src, tgt)
            r.record_error(primary)
            r.record_error(primary)
            self.assertTrue(r.is_benched(primary))
            fallback, fb_url = r.pick(src, tgt)
            self.assertNotEqual(fallback, primary, f"{src}>{tgt} did not fall through when {primary} benched")
            self.assertEqual(fb_url, MODEL_URLS[fallback])

    def test_slow_latency_benches_primary_and_falls_through(self) -> None:
        now = [200.0]
        router = ModelRouter(slow_ms=900.0, cooldown_s=60.0, clock=lambda: now[0])
        primary, _ = router.pick("en-IN", "kn-IN")
        self.assertEqual(primary, SARVAM_105B)

        router.record_latency(primary, 1200.0)
        self.assertTrue(router.is_benched(primary))
        fallback, _ = router.pick("en-IN", "kn-IN")
        self.assertEqual(fallback, GEMMA4)

        # Even if every candidate is benched, pick() never dead-ends
        router.record_latency(fallback, 1200.0)
        last_resort, url = router.pick("en-IN", "kn-IN")
        self.assertEqual(last_resort, primary)
        self.assertEqual(url, MODEL_URLS[last_resort])


if __name__ == "__main__":
    unittest.main()
