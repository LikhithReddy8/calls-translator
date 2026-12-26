"""M129 (zero API): Every relative markdown link in README, CHANGELOG, and docs/**/*.md exists."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


class TestDocsLinks(unittest.TestCase):
    def test_all_relative_markdown_links_exist(self):
        md_files = [
            APP_DIR / "README.md",
            APP_DIR / "CHANGELOG.md",
            *sorted((APP_DIR / "docs").rglob("*.md")),
        ]
        self.assertGreater(len(md_files), 10)
        missing: list[str] = []

        for md in md_files:
            rel_md = md.relative_to(APP_DIR)
            text = md.read_text(encoding="utf-8", errors="ignore")
            for lineno, line in enumerate(text.splitlines(), 1):
                for match in LINK_RE.finditer(line):
                    raw_target = match.group(1).strip()
                    if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                        continue
                    path_part = raw_target.split("#", 1)[0].strip()
                    if not path_part:
                        continue
                    resolved = (md.parent / path_part).resolve()
                    if not resolved.exists():
                        missing.append(f"{rel_md}:{lineno} -> {raw_target}")

        self.assertEqual(missing, [], "Broken relative markdown links:\n" + "\n".join(missing))


if __name__ == "__main__":
    unittest.main()
