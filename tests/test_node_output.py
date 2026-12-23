"""What a Node harness prints must arrive whole, however large it is.

On Linux a write to a pipe goes on after the call returns (64 KB at a time); on Windows
it is finished at once. A harness that called process.exit straight after writing was
therefore cut off in CI only ("Unterminated string"). tests/js/linux_pipe.js gives every
computer the Linux behaviour, so such a mistake fails here too.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from test_export_menu import run_page as saved_profile_page
from test_pair_review import NODE, needs_node, page as pair_page
from test_signin import run_js as signin_page

TESTS = Path(__file__).resolve().parent
LINUX_PIPE = TESTS / "js" / "linux_pipe.js"
SIZE = 1_500_000
LARGE = f'"start" + "x".repeat({SIZE}) + "end"'
WHOLE = "start" + "x" * SIZE + "end"


@pytest.fixture(params=["this computer", "as on Linux"])
def pipe(request, monkeypatch):
    if request.param == "as on Linux":
        monkeypatch.setenv("NODE_OPTIONS", f'--require="{LINUX_PIPE.as_posix()}"')


@needs_node
@pytest.mark.parametrize("run, script", [
    (pair_page, f"return {LARGE};"),
    (saved_profile_page, f"return {LARGE};"),
    (signin_page, f"out({LARGE});"),
], ids=["pair manager", "saved profile", "sign-in"])
def test_a_result_of_more_than_1_mb_arrives_whole(pipe, run, script):
    got = run(script)
    assert len(got) == len(WHOLE) and got == WHOLE


@needs_node
@pytest.mark.parametrize("run", [pair_page, signin_page], ids=["pair manager", "sign-in"])
def test_a_long_error_arrives_whole_and_still_fails_the_test(pipe, run, monkeypatch):
    done = []
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: done.append(real(*a, **k)) or done[-1])
    with pytest.raises(AssertionError):
        run(f"throw new Error({LARGE});")
    assert done[0].returncode == 1 and WHOLE in done[0].stderr


@needs_node
def test_the_linux_pipe_does_cut_off_a_script_that_exits_too_early(monkeypatch):
    # Otherwise the tests above would prove nothing on Windows.
    monkeypatch.setenv("NODE_OPTIONS", f'--require="{LINUX_PIPE.as_posix()}"')
    early = "process.stdout.write('x'.repeat(1500000)); process." + "exit(0);"
    assert len(subprocess.run([NODE, "-e", early], capture_output=True, timeout=60).stdout) == 65536


def test_no_test_script_exits_before_its_output_is_written():
    # Allowed: stream.write(text, () => process.exit(code)), or no exit at all.
    files = [*TESTS.glob("*.py"), *(TESTS / "js").glob("*.js")]
    early = re.compile(r"(?<!\(\) => )process\.exit\(")
    found = [p.name for p in files if p != Path(__file__).resolve() and early.search(p.read_text(encoding="utf-8"))]
    assert len(files) > 40 and found == []
