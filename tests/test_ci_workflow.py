"""The GitHub Actions workflow runs the whole suite the way Render runs the app.

It must use Render's Python, the pinned requirements as they are, Node for
the JS harness tests, and a throwaway PostgreSQL container for the login
tests: never a repository secret, never .env, never a login bypass.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"


def workflow():
    return WORKFLOW.read_text(encoding="utf-8").replace("\r\n", "\n")


def render_python():
    doc = (ROOT / "docs" / "environment.md").read_text(encoding="utf-8")
    match = re.search(r"\*\*Python:\*\* pinned to (\d+\.\d+\.\d+)", doc)
    assert match, "docs/environment.md no longer names Render's Python"
    return match.group(1)


def test_runs_on_push_and_pull_request_to_the_deploy_and_pair_review_branches():
    text = workflow()
    branches = r"branches: \[feature/advanced-profiling, feature/pair-review\]"
    assert re.search(r"push:\n\s+" + branches, text)
    assert re.search(r"pull_request:\n\s+" + branches, text)
    assert "runs-on: ubuntu-" in text


def test_uses_renders_python_node_and_the_pinned_requirements():
    text = workflow()
    assert f'python-version: "{render_python()}"' in text
    assert "actions/setup-node@" in text
    assert "pip install -r requirements.txt" in text
    assert not re.search(r"pip install[^\n]*(-U\b|--upgrade)", text)
    assert "python -m pytest -q tests" in text


def test_login_tests_use_a_throwaway_postgres_container_only():
    text = workflow()
    assert re.search(r"services:\n\s+postgres:\n\s+image: postgres:", text)
    urls = re.findall(r"TEST_DATABASE_URL: (\S+)", text)
    assert urls and all("@localhost:5432/" in url for url in urls)
    assert "DATABASE_URL: " not in text.replace("TEST_DATABASE_URL: ", "")
    assert "secrets." not in text and ".env" not in text
    assert not re.search(r"bypass|skip_login|SKIP_AUTH|AUTH_DISABLED", text, re.I)


def test_checks_out_with_crlf_like_the_windows_working_copy():
    text = workflow()
    assert text.index("git config --global core.autocrlf true") < text.index("actions/checkout@")
