"""Shim so `python3 -m app.usage` works cleanly from the workspace root."""

from app.calls_translator.usage import main

if __name__ == "__main__":
    raise SystemExit(main())
