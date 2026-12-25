"""Cheap static accessibility checks across app/web/*.html (M45, ZERO API calls)."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import unittest

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class _A11yParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.html_lang = ""
        self.buttons: list[dict] = []
        self._cur_btn: dict | None = None
        self.elements_by_id: dict[str, dict] = {}
        self.label_fors: set[str] = set()
        self.label_depth = 0
        self.inputs: list[dict] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t == "html":
            self.html_lang = ad.get("lang", "").strip()
        if ad.get("id"):
            self.elements_by_id[ad["id"]] = {"tag": t, **ad}
        if t == "label":
            self.label_depth += 1
            if ad.get("for"):
                self.label_fors.add(ad["for"])
        if t == "button":
            self._cur_btn = {"attrs": ad, "text": ""}
        if t in ("input", "select", "textarea"):
            self.inputs.append({"tag": t, "wrapped": self.label_depth > 0, **ad})

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "label" and self.label_depth > 0:
            self.label_depth -= 1
        if t == "button" and self._cur_btn is not None:
            self.buttons.append(self._cur_btn)
            self._cur_btn = None

    def handle_data(self, data: str) -> None:
        if self._cur_btn is not None:
            self._cur_btn["text"] += data


class TestA11yStatic(unittest.TestCase):
    def test_all_pages_have_html_lang_named_buttons_and_labeled_inputs(self) -> None:
        html_files = sorted(WEB_DIR.glob("*.html"))
        self.assertGreaterEqual(len(html_files), 5)
        for fp in html_files:
            parser = _A11yParser()
            parser.feed(fp.read_text(encoding="utf-8"))
            self.assertTrue(parser.html_lang, f"{fp.name}: missing <html lang=...>")
            for btn in parser.buttons:
                has_name = bool(btn["text"].strip() or btn["attrs"].get("aria-label", "").strip())
                self.assertTrue(has_name, f"{fp.name}: button without text or aria-label: {btn['attrs']}")
            for inp in parser.inputs:
                iid = inp.get("id", "")
                labeled = (
                    inp["wrapped"]
                    or (iid and iid in parser.label_fors)
                    or bool(inp.get("aria-label", "").strip())
                    or bool(inp.get("aria-labelledby", "").strip())
                )
                self.assertTrue(labeled, f"{fp.name}: unlabeled {inp['tag']} id={iid!r}")

    def test_call_page_live_regions_and_aria_roles(self) -> None:
        parser = _A11yParser()
        parser.feed((WEB_DIR / "call.html").read_text(encoding="utf-8"))
        self.assertIn(parser.elements_by_id["captions"].get("aria-live"), ("polite", "assertive"))
        self.assertIn(parser.elements_by_id["ownVoiceAsk"].get("aria-live"), ("polite", "assertive"))
        self.assertIn(parser.elements_by_id["ownVoiceNote"].get("aria-live"), ("polite", "assertive"))
        self.assertEqual(parser.elements_by_id["latencyChip"].get("role"), "status")
        self.assertEqual(parser.elements_by_id["callTimer"].get("role"), "timer")


if __name__ == "__main__":
    unittest.main()
