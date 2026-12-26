"""M136 (zero API): Static checks on Dockerfile and .dockerignore (no docker daemon needed)."""

from __future__ import annotations

import fnmatch
from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent


def _parse_copy_sources(dockerfile_text: str) -> set[str]:
    sources: set[str] = set()
    for raw in dockerfile_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper().startswith("COPY "):
            parts = [p for p in line.split()[1:] if not p.startswith("--")]
            if len(parts) >= 2:
                for src in parts[:-1]:
                    sources.add(src.lstrip("./").rstrip("/"))
    return sources


def _is_docker_ignored(rel_path: str, patterns: list[str]) -> bool:
    """Evaluate Docker-style ordered ignore rules (last matching rule wins)."""
    ignored = False
    norm = rel_path.lstrip("./").rstrip("/")
    parts = norm.split("/")
    for raw in patterns:
        pat = raw.strip()
        if not pat or pat.startswith("#"):
            continue
        neg = pat.startswith("!")
        rule = pat[1:].lstrip("./").rstrip("/") if neg else pat.lstrip("./").rstrip("/")
        if not rule:
            continue
        matched = False
        if "/" not in rule:
            # Match file/dir name or any parent directory
            if fnmatch.fnmatch(norm, rule) or fnmatch.fnmatch(parts[-1], rule):
                matched = True
            elif any(fnmatch.fnmatch(p, rule) for p in parts[:-1]):
                matched = True
        else:
            if fnmatch.fnmatch(norm, rule):
                matched = True
            elif any(fnmatch.fnmatch("/".join(parts[: i + 1]), rule) for i in range(len(parts))):
                matched = True
        if matched:
            ignored = not neg
    return ignored


class TestDockerfileStatic(unittest.TestCase):
    def setUp(self) -> None:
        self.dockerfile = (APP_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.dockerignore = (APP_DIR / ".dockerignore").read_text(encoding="utf-8").splitlines()
        self.copy_sources = _parse_copy_sources(self.dockerfile)

    def test_routing_table_copied_and_not_ignored(self) -> None:
        self.assertIn("evals/routing_table.json", self.copy_sources)
        self.assertTrue((APP_DIR / "evals" / "routing_table.json").is_file())
        self.assertFalse(
            _is_docker_ignored("evals/routing_table.json", self.dockerignore),
            "evals/routing_table.json must not be excluded by .dockerignore",
        )
        # Other files in evals/ should stay ignored
        self.assertTrue(_is_docker_ignored("evals/M35_LATENCY.md", self.dockerignore))

    def test_required_runtime_dirs_copied(self) -> None:
        for req in ("calls_translator", "web", "demo_assets"):
            self.assertIn(req, self.copy_sources, f"Missing COPY for runtime dir {req}")
            self.assertFalse(
                _is_docker_ignored(req, self.dockerignore),
                f"Runtime dir {req} must not be excluded by .dockerignore",
            )

    def test_secrets_and_usage_log_ignored(self) -> None:
        for sensitive in (".env", "spikes.env", "prod.env", "usage.jsonl"):
            self.assertTrue(
                _is_docker_ignored(sensitive, self.dockerignore),
                f"{sensitive} must be excluded by .dockerignore",
            )

    def test_user_is_not_root(self) -> None:
        users = [
            line.split()[1].strip()
            for line in (l.strip() for l in self.dockerfile.splitlines())
            if line.upper().startswith("USER ") and len(line.split()) >= 2
        ]
        self.assertTrue(users, "Dockerfile must set a non-root USER")
        final_user = users[-1].split(":")[0].lower()
        self.assertNotIn(final_user, ("root", "0"))


if __name__ == "__main__":
    unittest.main()
