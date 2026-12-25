"""Skip the browser test files cleanly when Playwright is not installed."""
import importlib.util

_BROWSER_TESTS = [
    "test_browser_e2e.py",
    "test_browser_mobile_net.py",
    "test_m23_callee_a11y_pw.py",
    "test_mobile_hardening_pw.py",
]

collect_ignore = [] if importlib.util.find_spec("playwright") else list(_BROWSER_TESTS)
