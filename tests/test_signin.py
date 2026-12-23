"""Sign-in page (email, then a 6-digit code).

The page script (frontend/static/signin.js) runs with Node.js against fake page
elements and a stubbed fetch; no request leaves the test. The markup and styles
are checked as text, and colours with the same contrast maths as test_ui_contrast.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_ui_contrast import contrast, tokens

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"
SIGNIN = STATIC / "signin.js"
APP = STATIC / "app.js"
INDEX = STATIC / "index.html"
CSS = STATIC / "styles.css"
AUTH_SERVICE = ROOT / "backend" / "app" / "services" / "auth_service.py"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

FULL_EMAIL = "Enter a full email address, like name@company.com."
SIX_DIGITS = "Enter the 6-digit code from the email."
WRONG_CODE = "That code is wrong or has expired. Check the latest email, or send a new code."
OFFLINE = "Can't reach OpenProfile. Check your connection, then try again."
GENERIC_OK = {"message": "If this email address is approved, a verification code will be sent."}
EMAIL_422 = {"detail": [{"type": "value_error", "loc": ["body", "email"],
                         "msg": "value is not a valid email address", "input": "asha"}]}

# Fake page: each element keeps text, value, attributes and listeners.
HARNESS = r"""
const S = require(process.argv[1]);
const KEYS = ["emailStep", "codeStep", "emailForm", "email", "emailError", "requestButton",
  "codeForm", "code", "codeError", "verifyButton", "address", "expiry", "resend", "resendLabel",
  "resendWait", "countdown", "back", "message"];
let focused = null;
class El {
  constructor(name) {
    Object.assign(this, { name, textContent: "", value: "", hidden: false, disabled: false,
      readOnly: false, className: "", attrs: {}, listeners: {}, selected: false,
      selectionStart: null, selectionEnd: null });
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  focus() { focused = this.name; this.selected = false; }
  select() { this.selected = true; }
  setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; }
  fire(type, event) {
    return Promise.all((this.listeners[type] || []).map((fn) => fn(event || { preventDefault() {} })));
  }
}
function page(replies) {
  const el = {};
  for (const key of KEYS) el[key] = new El(key);
  el.codeStep.hidden = true;
  const calls = [];
  let clock = 1700000000000;
  const timers = new Map();
  let nextTimer = 1;
  const state = { signedIn: false };
  const deps = {
    fetch: async (url, options) => {
      calls.push({ url, method: options.method, body: options.body ? JSON.parse(options.body) : null });
      const reply = replies.shift();
      if (reply === "offline") throw new TypeError("Failed to fetch");
      if (reply && reply.wait) await reply.wait;
      return { ok: reply.status < 300, status: reply.status,
        json: async () => { if (reply.body === null) throw new Error("not json"); return reply.body; } };
    },
    now: () => clock,
    setInterval: (fn) => { timers.set(nextTimer, fn); return nextTimer++; },
    clearInterval: (id) => { timers.delete(id); },
    onSignedIn: () => { state.signedIn = true; },
  };
  const api = S.create(el, deps);
  return {
    el, calls, api,
    tick(seconds) { clock += seconds * 1000; for (const fn of [...timers.values()]) fn(); },
    typeEmail(text) { el.email.value = text; return el.email.fire("input"); },
    sendCode() { return el.emailForm.fire("submit"); },
    typeCode(text) { el.code.value = text; return el.code.fire("input"); },
    signIn() { return el.codeForm.fire("submit"); },
    paste(text) {
      return el.code.fire("paste", { clipboardData: { getData: () => text }, preventDefault() {} });
    },
    view() {
      const pick = (e) => ({ text: e.textContent, value: e.value, hidden: e.hidden, disabled: e.disabled,
        invalid: e.getAttribute("aria-invalid"), busy: e.getAttribute("aria-busy"), selected: e.selected,
        className: e.className });
      const out = { focused, calls, signedIn: state.signedIn, timers: timers.size };
      for (const key of KEYS) out[key] = pick(el[key]);
      return out;
    },
  };
}
const out = (value) => process.stdout.write(JSON.stringify(value));
function deferred() { let resolve; const promise = new Promise((r) => { resolve = r; }); return { promise, resolve }; }
"""


def run_js(body):
    """Run body (inside an async function) with the harness; body calls out(value)."""
    script = HARNESS + "(async () => {\n" + body + "\n})().catch((e) => process.stderr.write(String(e && e.stack), () => process.exit(1)));"
    result = subprocess.run([NODE, "-e", script, str(SIGNIN)], capture_output=True, text=True,
                            encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _text(path):
    return path.read_text(encoding="utf-8")


def _login_html():
    match = re.search(r'<section id="loginScreen".*?</section>', _text(INDEX), re.S)
    assert match
    return match.group(0)


def _setting(name):
    match = re.search(r"^" + name + r"\s*=\s*([\d\s*]+)$", _text(AUTH_SERVICE), re.M)
    assert match, name
    return eval(match.group(1), {"__builtins__": {}})  # digits and * only


# ---------------------------------------------------------------- messages

def error_message(status, body):
    return run_js(
        f"const p = page([{{status: {status}, body: {json.dumps(body)}}}]);"
        "await p.typeEmail('asha@company.com'); await p.sendCode(); out(p.view().emailError.text);"
    )


@needs_node
def test_email_validation_list_shows_a_plain_message():
    assert error_message(422, EMAIL_422) == FULL_EMAIL


@needs_node
def test_missing_email_field_shows_the_same_message():
    body = {"detail": [{"type": "missing", "loc": ["body", "email"], "msg": "Field required"}]}
    assert error_message(422, body) == FULL_EMAIL


@needs_node
def test_code_validation_list_asks_for_the_six_digit_code():
    body = {"detail": [{"type": "string_pattern_mismatch", "loc": ["body", "otp"], "msg": "bad"}]}
    assert run_js(f"out(S.errorMessage({json.dumps(body)}));") == SIX_DIGITS


@needs_node
def test_server_text_is_shown_as_it_is():
    assert error_message(503, {"detail": "Unable to send the verification email."}) == (
        "Unable to send the verification email.")


@needs_node
def test_unreadable_reply_falls_back_to_a_plain_message():
    assert error_message(500, None) == "Sign-in failed. Try again in a moment."


@needs_node
def test_cooldown_reply_says_when_to_try_again():
    text = error_message(429, {"detail": "Please wait before requesting another verification code."})
    assert text == ("Please wait before requesting another verification code. "
                    "You can ask for a new code 60 seconds after the last one.")


@needs_node
def test_hourly_limit_reply_says_when_it_resets():
    text = error_message(429, {"detail": "Too many verification requests for this email. Try again later."})
    assert text.endswith("Try again later. The limit resets within an hour.")


# ---------------------------------------------------------------- email step

@needs_node
def test_incomplete_email_is_caught_before_any_request():
    view = run_js("const p = page([]); await p.typeEmail('asha'); await p.sendCode(); out(p.view());")
    assert view["calls"] == []
    assert view["emailError"]["text"] == FULL_EMAIL
    assert view["email"]["invalid"] == "true"
    assert view["focused"] == "email"


@needs_node
def test_server_rejected_email_marks_the_field():
    view = run_js(f"const p = page([{{status: 422, body: {json.dumps(EMAIL_422)}}}]);"
                  "await p.typeEmail('asha@x.y'); await p.sendCode(); out(p.view());")
    assert view["email"]["invalid"] == "true"
    assert view["emailStep"]["hidden"] is False


@needs_node
def test_typing_clears_the_email_error():
    view = run_js("const p = page([]); await p.typeEmail('asha'); await p.sendCode();"
                  "await p.typeEmail('asha@'); out(p.view());")
    assert view["emailError"]["text"] == "" and view["email"]["invalid"] is None


@needs_node
def test_send_button_shows_loading_and_is_disabled_while_sending():
    view = run_js(
        "const d = deferred(); const p = page([{status: 200, body: {}, wait: d.promise}]);"
        "await p.typeEmail('asha@company.com'); const sending = p.sendCode();"
        "await null; const during = p.view(); d.resolve(); await sending;"
        "out({during, after: p.view()});"
    )
    during, after = view["during"]["requestButton"], view["after"]["requestButton"]
    assert (during["disabled"], during["busy"], during["text"]) == (True, "true", "Sending code")
    assert (after["disabled"], after["busy"], after["text"]) == (False, None, "Send code")


@needs_node
def test_double_submit_sends_one_request():
    view = run_js(
        "const d = deferred(); const p = page([{status: 200, body: {}, wait: d.promise}]);"
        "await p.typeEmail('asha@company.com'); const first = p.sendCode(); await null;"
        "await p.sendCode(); d.resolve(); await first; out(p.view());"
    )
    assert len(view["calls"]) == 1


@needs_node
def test_sent_code_step_shows_masked_address_and_countdown():
    view = run_js(f"const p = page([{{status: 200, body: {json.dumps(GENERIC_OK)}}}]);"
                  "await p.typeEmail(' asha@company.com '); await p.sendCode(); out(p.view());")
    assert view["calls"][0]["body"] == {"email": "asha@company.com"}
    assert view["emailStep"]["hidden"] is True and view["codeStep"]["hidden"] is False
    assert view["address"]["text"] == "a••••@company.com"
    assert view["expiry"]["text"] == "5 minutes"
    assert view["focused"] == "code"
    assert view["resend"]["disabled"] is True and view["resendWait"]["hidden"] is False
    assert view["countdown"]["text"] == "1:00"


@needs_node
def test_network_failure_on_send():
    view = run_js("const p = page(['offline']); await p.typeEmail('asha@company.com');"
                  "await p.sendCode(); out(p.view());")
    assert view["emailError"]["text"] == OFFLINE
    assert view["emailStep"]["hidden"] is False


# ---------------------------------------------------------------- code step

@needs_node
@pytest.mark.parametrize("pasted", ["123456", "123 456", "123-456", " 12-34 56\n", "Code: 123456"])
def test_pasted_code_is_stripped_to_six_digits(pasted):
    view = run_js(f"const p = page([]); await p.paste({json.dumps(pasted)}); out(p.view().code);")
    assert view["value"] == "123456"


@needs_node
def test_paste_replaces_the_selected_part():
    view = run_js("const p = page([]); p.el.code.value = '999999'; p.el.code.selectionStart = 0;"
                  "p.el.code.selectionEnd = 6; await p.paste('12 34 56'); out(p.view().code);")
    assert view["value"] == "123456"


@needs_node
def test_typed_code_keeps_digits_only_up_to_six():
    view = run_js("const p = page([]); await p.typeCode('12a3-4567'); out(p.view().code);")
    assert view["value"] == "123456"


@needs_node
def test_short_code_is_caught_before_any_request():
    view = run_js("const p = page([{status: 200, body: {}}]); await p.typeEmail('asha@company.com');"
                  "await p.sendCode(); await p.typeCode('123'); await p.signIn(); out(p.view());")
    assert len(view["calls"]) == 1
    assert view["codeError"]["text"] == SIX_DIGITS and view["code"]["invalid"] == "true"


@needs_node
def test_right_code_signs_in():
    view = run_js(
        "const p = page([{status: 200, body: {}}, {status: 200, body: {email: 'x'}}]);"
        "await p.typeEmail('asha@company.com'); await p.sendCode(); await p.paste('123 456');"
        "await p.signIn(); out(p.view());"
    )
    assert view["calls"][1]["body"] == {"email": "asha@company.com", "otp": "123456"}
    assert view["signedIn"] is True
    assert view["timers"] == 0


@needs_node
def test_wrong_code_is_selected_so_typing_replaces_it():
    view = run_js(
        "const p = page([{status: 200, body: {}},"
        " {status: 401, body: {detail: 'Invalid or expired verification code.'}}]);"
        "await p.typeEmail('asha@company.com'); await p.sendCode(); await p.typeCode('111111');"
        "await p.signIn(); out(p.view());"
    )
    assert view["codeError"]["text"] == WRONG_CODE
    assert view["code"]["invalid"] == "true"
    assert view["focused"] == "code" and view["code"]["selected"] is True
    assert view["code"]["value"] == "111111"
    assert view["signedIn"] is False


@needs_node
def test_sign_in_button_shows_loading_while_checking():
    view = run_js(
        "const d = deferred();"
        "const p = page([{status: 200, body: {}}, {status: 200, body: {}, wait: d.promise}]);"
        "await p.typeEmail('asha@company.com'); await p.sendCode(); await p.typeCode('123456');"
        "const checking = p.signIn(); await null; const during = p.view(); d.resolve(); await checking;"
        "out(during);"
    )
    button = view["verifyButton"]
    assert (button["disabled"], button["busy"], button["text"]) == (True, "true", "Checking code")
    assert view["resend"]["disabled"] is True


@needs_node
def test_network_failure_on_sign_in_says_the_code_still_works():
    view = run_js(
        "const p = page([{status: 200, body: {}}, 'offline']);"
        "await p.typeEmail('asha@company.com'); await p.sendCode(); await p.typeCode('123456');"
        "await p.signIn(); out(p.view());"
    )
    assert view["codeError"]["text"] == OFFLINE + " Your code still works until it expires."
    assert view["code"]["invalid"] is None


@needs_node
def test_resend_waits_for_the_cooldown_then_sends_a_new_code():
    view = run_js(
        "const p = page([{status: 200, body: {}}, {status: 200, body: {}}]);"
        "await p.typeEmail('asha@company.com'); await p.sendCode();"
        "p.tick(18); const at18 = p.view(); await p.el.resend.fire('click');"
        "const calls18 = p.calls.length; p.tick(42); const at60 = p.view();"
        "await p.el.resend.fire('click'); out({at18, calls18, at60, after: p.view()});"
    )
    assert view["at18"]["countdown"]["text"] == "0:42" and view["at18"]["resend"]["disabled"] is True
    assert view["calls18"] == 1
    assert view["at60"]["resend"]["disabled"] is False and view["at60"]["resendWait"]["hidden"] is True
    after = view["after"]
    assert len(after["calls"]) == 2 and after["calls"][1]["body"] == {"email": "asha@company.com"}
    assert after["message"]["text"] == "New code sent. It replaces the earlier one."
    assert after["resend"]["disabled"] is True and after["countdown"]["text"] == "1:00"


@needs_node
def test_use_a_different_email_goes_back_and_stops_the_countdown():
    view = run_js(
        "const p = page([{status: 200, body: {}}]); await p.typeEmail('asha@company.com');"
        "await p.sendCode(); await p.typeCode('12'); await p.el.back.fire('click'); out(p.view());"
    )
    assert view["emailStep"]["hidden"] is False and view["codeStep"]["hidden"] is True
    assert view["email"]["value"] == "asha@company.com"
    assert view["code"]["value"] == "" and view["timers"] == 0
    assert view["focused"] == "email"


@needs_node
def test_signed_out_message():
    view = run_js("const p = page([]); p.api.signedOut('You have been signed out.'); out(p.view());")
    assert view["message"]["text"] == "You have been signed out."
    assert view["emailStep"]["hidden"] is False


# ---------------------------------------------------------------- settings match the server

@needs_node
def test_cooldown_and_expiry_match_the_server():
    js = run_js("out([S.RESEND_COOLDOWN_SECONDS, S.CODE_TTL_SECONDS, S.RATE_WINDOW_SECONDS]);")
    assert js == [_setting("OTP_RESEND_COOLDOWN_SECONDS"), _setting("OTP_TTL_SECONDS"),
                  _setting("OTP_RATE_WINDOW_SECONDS")]


def test_page_text_matches_the_server_settings():
    html = _login_html()
    hours = _setting("SESSION_TTL_SECONDS") // 3600
    assert f"A session lasts {hours} hours." in html
    minutes = _setting("OTP_TTL_SECONDS") // 60
    assert f'<span id="codeExpiry">{minutes} minutes</span>' in html
    seconds = _setting("OTP_RESEND_COOLDOWN_SECONDS")
    assert f'id="resendCountdown">{seconds // 60}:{seconds % 60:02d}</span>' in html


# ---------------------------------------------------------------- markup

def _tag(html, element_id):
    return re.search(r'<\w+[^>]*id="' + element_id + r'"[^>]*>', html, re.S).group(0)


def test_inputs_have_labels_and_descriptions():
    html = _login_html()
    for input_id, label in (("loginEmail", "Work email"), ("loginOtp", "6-digit code")):
        assert f'<label for="{input_id}">{label}</label>' in html
        described = re.search(r'aria-describedby="([^"]+)"', _tag(html, input_id)).group(1).split()
        assert described
        for target in described:
            assert f'id="{target}"' in html
    email = _tag(html, "loginEmail")
    assert 'type="email"' in email and 'autocomplete="email"' in email
    code = _tag(html, "loginOtp")
    assert 'autocomplete="one-time-code"' in code and 'inputmode="numeric"' in code
    assert "maxlength" not in code  # a pasted "123 456" must not be cut before it is cleaned


def test_errors_sit_under_their_field_above_the_button():
    html = _login_html()
    for field, error, button in (("loginEmail", "emailError", "requestOtpButton"),
                                 ("loginOtp", "codeError", "verifyOtpButton")):
        positions = [html.index(f'id="{x}"') for x in (field, error, button)]
        assert positions == sorted(positions), field
        assert 'aria-live="polite"' in _tag(html, error)
        assert error in re.search(r'aria-describedby="([^"]+)"', _tag(html, field)).group(1)


def test_status_message_is_announced():
    assert 'role="status"' in _tag(_login_html(), "loginMessage")


def test_resend_and_different_email_controls():
    html = _login_html()
    assert 'type="button"' in _tag(html, "resendCodeButton")
    assert re.search(r'<button[^>]*id="backToEmailButton"[^>]*>\s*Use a different email\s*</button>', html)


def test_plain_heading_and_no_marketing_copy():
    html = _login_html()
    assert '<h1 class="brand-wordmark">OpenProfile</h1>' in html
    assert "SECURE WORKSPACE" not in html.upper()
    assert "Only approved addresses receive a code." in html


def test_signin_script_loads_before_app():
    html = _text(INDEX)
    assert html.index('src="/static/signin.js"') < html.index('src="/static/app.js"')


def test_app_js_hands_sign_in_to_signin_js():
    app = _text(APP)
    assert "loginElements" not in app and "authErrorMessage" not in app
    assert "OpenProfileSignIn.signedOut(" in app


def test_signin_js_is_ascii_without_ellipsis():
    data = SIGNIN.read_bytes()
    assert all(b < 128 for b in data)
    assert b"..." not in data and b"\\u2026" not in data


def test_no_ellipsis_on_the_sign_in_page():
    html = _login_html()
    assert "..." not in html and "…" not in html


# ---------------------------------------------------------------- styles

def _css_rule(selector):
    css = re.sub(r"/\*.*?\*/", "", _text(CSS), flags=re.S)
    match = re.search(r"(?:^|\n|\})\s*" + re.escape(selector) + r"\s*\{([^{}]*)\}", css)
    assert match, selector
    return match.group(1)


def _token(rule, prop):
    match = re.search(r"(?:^|;)\s*" + re.escape(prop) + r"\s*:\s*[^;]*?var\((--[\w-]+)\)", rule)
    assert match, prop
    return match.group(1)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_enabled_and_disabled_primary_buttons_differ(theme):
    t = tokens(theme)
    enabled = t[_token(_css_rule(".button-primary"), "background")]
    disabled_rule = _css_rule(".button-primary:disabled")
    disabled = t[_token(disabled_rule, "background")]
    assert contrast(enabled, disabled) >= 3
    assert contrast(t[_token(disabled_rule, "color")], disabled) >= 4.5
    assert contrast(t["--on-accent"], enabled) >= 4.5


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_sign_in_text_contrast(theme):
    t = tokens(theme)
    pairs = [
        (_token(_css_rule(".signin-error"), "color"), "--surface"),
        (_token(_css_rule(".signin-msg.ok"), "color"), "--surface"),
        (_token(_css_rule(".signin-tagline"), "color"), "--bg"),
        (_token(_css_rule(".signin-hint"), "color"), "--surface"),
        (_token(_css_rule(".signin-link"), "color"), "--surface"),
        (_token(_css_rule(".signin-link:disabled"), "color"), "--surface"),
        (_token(_css_rule(".signin-aside li"), "color"), "--sunken"),
    ]
    for fg, bg in pairs:
        assert contrast(t[fg], t[bg]) >= 4.5, (fg, bg)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_input_border_and_focus_ring_reach_3_to_1(theme):
    t = tokens(theme)
    assert contrast(t[_token(_css_rule(".signin-input"), "border")], t["--surface"]) >= 3
    invalid = _css_rule('.signin-input[aria-invalid="true"]')
    assert contrast(t[_token(invalid, "border-color")], t["--surface"]) >= 3
    for selector in (".signin-input:focus-visible",
                     ".signin-form .button:focus-visible, .signin-link:focus-visible"):
        ring = _css_rule(selector)
        assert "outline: 2px solid" in ring, selector
        assert contrast(t[_token(ring, "outline")], t["--surface"]) >= 3, selector


def test_busy_spinner_respects_reduced_motion():
    css = _text(CSS)
    assert '.button[aria-busy="true"]::before' in css
    assert re.search(r"@media \(prefers-reduced-motion: reduce\)\s*\{[^@]*aria-busy", css)


def test_sign_in_fits_a_360px_screen():
    css = re.sub(r"/\*.*?\*/", "", _text(CSS), flags=re.S)
    for body in re.findall(r"\.signin[^{]*\{([^{}]*)\}", css):
        for value in re.findall(r"(?<![-\w])(?:min-)?width\s*:\s*(\d+)px", body):
            assert int(value) <= 320, body
    small = re.search(r"@media \(max-width: 480px\)\s*\{(.*?)\n\}", css, re.S).group(1)
    assert re.search(r"\.signin-form-col\s*\{[^}]*padding", small)
    assert re.search(r"\.signin-form \.button\s*\{[^}]*justify-self: stretch", small)
    assert "max-width: 420px" in _css_rule(".signin-form-col")
