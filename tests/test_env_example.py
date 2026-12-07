"""Keep .env.example in step with the settings the app actually reads.

.env.example is the checklist for setting up a laptop or Render, so every
setting the code reads must be listed, nothing unused may linger, and secret
settings must hold placeholders only.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

READ_PATTERNS = (
    r'os\.getenv\(\s*"([A-Z0-9_]+)"',
    r'os\.environ\.get\(\s*"([A-Z0-9_]+)"',
    r'os\.environ\[\s*"([A-Z0-9_]+)"\s*\]',
    r'_setting\(\s*"([A-Z0-9_]+)"',
)

SECRET_SETTINGS = {"DATABASE_URL", "SESSION_SECRET", "RESEND_API_KEY"}


def settings_read_by_code() -> set[str]:
    names: set[str] = set()
    for path in (ROOT / "backend").rglob("*.py"):
        source = path.read_text(encoding="utf-8-sig")
        for pattern in READ_PATTERNS:
            names.update(re.findall(pattern, source))
    return names


def documented_settings() -> dict[str, str]:
    settings = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            settings[name.strip()] = value.strip()
    return settings


def test_every_setting_the_app_reads_is_documented():
    missing = settings_read_by_code() - set(documented_settings())
    assert not missing, f"Add to .env.example: {sorted(missing)}"


def test_example_lists_only_settings_the_app_reads():
    unused = set(documented_settings()) - settings_read_by_code()
    assert not unused, f"Remove from .env.example (not read by the app): {sorted(unused)}"


def test_example_contains_no_real_secrets():
    settings = documented_settings()
    for name in SECRET_SETTINGS & set(settings):
        value = settings[name]
        assert value == "" or value.startswith("<"), (
            f"{name} in .env.example must be empty or a <placeholder>"
        )
