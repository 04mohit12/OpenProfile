"""Sign-in page (email code): messages shown for server replies.

The page scripts run with Node.js against a stubbed fetch; no request leaves the test.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
APP = STATIC / "app.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

FULL_EMAIL = "Enter a full email address, like name@company.com."


def _js_function(name):
    text = APP.read_text(encoding="utf-8").replace("\r\n", "\n")
    match = re.search(r"(?:async )?function " + name + r"\([^)]*\) \{\n.*?\n\}\n", text, re.S)
    assert match, name
    return match.group(0)


def auth_error(status, body):
    """The message authRequest throws for a reply with this status and JSON body."""
    script = (
        "const API_BASE = '/api/v1';"
        + _js_function("authErrorMessage")
        + _js_function("authRequest")
        + "const body = JSON.parse(process.argv[1]);"
        "globalThis.fetch = async () => ({ ok: false, status: Number(process.argv[2]),"
        "  json: async () => { if (body === null) throw new Error('not json'); return body; } });"
        "authRequest('request-otp').then(() => process.stdout.write('NO ERROR'),"
        "  (e) => process.stdout.write(e.message));"
    )
    result = subprocess.run(
        [NODE, "-e", script, json.dumps(body), str(status)],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return result.stdout


# What FastAPI returns for {"email": "asha@company"}: a list of validation errors.
EMAIL_422 = {"detail": [{
    "type": "value_error", "loc": ["body", "email"],
    "msg": "value is not a valid email address: The part after the @-sign is not valid.",
    "input": "asha@company",
}]}


@needs_node
def test_email_validation_list_shows_a_plain_message():
    assert auth_error(422, EMAIL_422) == FULL_EMAIL


@needs_node
def test_missing_email_field_shows_the_same_message():
    body = {"detail": [{"type": "missing", "loc": ["body", "email"], "msg": "Field required"}]}
    assert auth_error(422, body) == FULL_EMAIL


@needs_node
def test_code_validation_list_asks_for_the_six_digit_code():
    body = {"detail": [{"type": "string_pattern_mismatch", "loc": ["body", "otp"], "msg": "x"}]}
    assert auth_error(422, body) == "Enter the 6-digit code from the email."


@needs_node
def test_server_text_is_shown_as_it_is():
    detail = "Please wait before requesting another verification code."
    assert auth_error(429, {"detail": detail}) == detail


@needs_node
def test_unreadable_reply_falls_back_to_a_plain_message():
    message = auth_error(502, None)
    assert message and "object" not in message.lower()
