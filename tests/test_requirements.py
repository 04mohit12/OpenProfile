"""Every package in requirements.txt is pinned to an exact version.

Unpinned packages install the newest release on each Render build, so a
new release could change or break the live app without any commit.
Upgrades happen on purpose: change the pin after a compatibility check.
"""

import re
from pathlib import Path

REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"
PINNED = re.compile(r"^[A-Za-z0-9_.-]+(\[[A-Za-z0-9_,.-]+\])?==[A-Za-z0-9_.+-]+$")


def requirement_lines():
    for line in REQUIREMENTS.read_text(encoding="utf-8-sig").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            yield line


def test_every_requirement_is_pinned():
    unpinned = [line for line in requirement_lines() if not PINNED.match(line)]
    assert not unpinned, f"Pin with ==<version> after a compatibility check: {unpinned}"

