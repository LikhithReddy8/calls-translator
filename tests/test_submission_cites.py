"""M91 (zero API): Verify file:line product citations in docs/SUBMISSION.md stay accurate."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
SUBMISSION_PATH = APP_DIR / "docs" / "SUBMISSION.md"

PRODUCT_TOKENS = {
    "saaras:v4": "saaras:v4",
    "sarvam-105b": "CHAT_URL",
    "mayura:v1": "TRANSLATE_URL",
    "bulbul:v4-flash": "TTS_WS_BASE",
    "Gemma 4": "gemma4",
    "Voice cloning": "voices/clone",
    "/transliterate": "transliterate",
    "Sarvam's latest TTS model": "PremiumTTSClient",
}


class TestSubmissionCites(unittest.TestCase):
    def test_product_citations_match_source_lines(self):
        text = SUBMISSION_PATH.read_text(encoding="utf-8")
        rows = [ln for ln in text.splitlines() if ln.startswith("|") and ".py:" in ln]
        self.assertGreaterEqual(len(rows), len(PRODUCT_TOKENS))

        for prod_label, token in PRODUCT_TOKENS.items():
            matched_rows = [r for r in rows if prod_label in r]
            self.assertTrue(matched_rows, f"Missing product row for {prod_label!r} in SUBMISSION.md")
            row = matched_rows[0]
            cites = re.findall(r"([a-zA-Z0-9_./-]+\.py):(\d+)", row)
            self.assertTrue(cites, f"No file:line citation found in row: {row}")

            found = False
            for fname, line_str in cites:
                fpath = APP_DIR / fname
                if not fpath.is_file():
                    fpath = APP_DIR / "calls_translator" / fname
                self.assertTrue(fpath.is_file(), f"Cited file not found: {fname}")
                lines = fpath.read_text(encoding="utf-8").splitlines()
                ln = int(line_str)
                lo = max(0, ln - 4)
                hi = min(len(lines), ln + 3)
                window = "\n".join(lines[lo:hi])
                if token in window:
                    found = True
                    break
            self.assertTrue(
                found,
                f"Token {token!r} not within ±3 lines of cited {cites} for {prod_label!r}",
            )


if __name__ == "__main__":
    unittest.main()
