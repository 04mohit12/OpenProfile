// Sign-in page: email, then a 6-digit code sent by email.
// Look and behaviour of the page only; the server decides everything else
// (who is approved, codes, limits, sessions).
//
// In the browser: window.OpenProfileSignIn.signedOut(message) shows the page again.
// In Node (tests): module.exports has the helpers and create(elements, deps).
(function (root) {
  "use strict";

  // Must match backend/app/services/auth_service.py (a test checks this).
  const RESEND_COOLDOWN_SECONDS = 60; // OTP_RESEND_COOLDOWN_SECONDS
  const CODE_TTL_SECONDS = 300; // OTP_TTL_SECONDS
  const RATE_WINDOW_SECONDS = 3600; // OTP_RATE_WINDOW_SECONDS

  const API = "/api/v1/auth/";
  const DOT = "\u2022";

  const TEXT = {
    fullEmail: "Enter a full email address, like name@company.com.",
    sixDigits: "Enter the 6-digit code from the email.",
    wrongCode: "That code is wrong or has expired. Check the latest email, or send a new code.",
    offline: "Can't reach OpenProfile. Check your connection, then try again.",
    offlineCode: " Your code still works until it expires.",
    failed: "Sign-in failed. Try again in a moment.",
    cooldownHint: `You can ask for a new code ${RESEND_COOLDOWN_SECONDS} seconds after the last one.`,
    hourlyHint: `The limit resets within ${RATE_WINDOW_SECONDS / 3600 === 1 ? "an hour" : RATE_WINDOW_SECONDS / 3600 + " hours"}.`,
    newCode: "New code sent. It replaces the earlier one.",
    sending: "Sending code",
    send: "Send code",
    checking: "Checking code",
    signIn: "Sign in",
    resend: "Send a new code",
    resending: "Sending a new code",
  };

  // The message for a failed request. The server sends a text detail, or (for a
  // body it cannot read, such as a malformed email) a list of errors.
  function errorMessage(data) {
    const detail = data && data.detail;
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail)) {
      const fields = detail.map((item) => (item && Array.isArray(item.loc) ? item.loc.join(".") : ""));
      if (fields.some((field) => /(^|\.)otp$/.test(field))) return TEXT.sixDigits;
      return TEXT.fullEmail;
    }
    return TEXT.failed;
  }

  // A rate-limit message from the server, plus what to do next.
  function withNextStep(status, message) {
    if (status !== 429) return message;
    if (/wait/i.test(message)) return `${message} ${TEXT.cooldownHint}`;
    if (/too many/i.test(message)) return `${message} ${TEXT.hourlyHint}`;
    return message;
  }

  function isEmail(text) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(text || ""));
  }

  // "asha@company.com" -> "a****@company.com" (with bullets).
  function maskEmail(email) {
    const text = String(email || "").trim();
    const at = text.lastIndexOf("@");
    if (at < 1) return text;
    return text[0] + DOT.repeat(4) + text.slice(at);
  }

  // Digits of a typed or pasted code: spaces, dashes and other separators go.
  function codeDigits(text) {
    return String(text || "").replace(/\D/g, "");
  }

  function formatCountdown(seconds) {
    const s = Math.max(0, Math.ceil(seconds));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }

  function minutesText(seconds) {
    const m = Math.round(seconds / 60);
    return `${m} minute${m === 1 ? "" : "s"}`;
  }

  // Wires the page. elements: the nodes below (by key); deps: fetch, now,
  // setInterval, clearInterval, onSignedIn.
  function create(el, deps) {
    let email = "";
    let resendAt = 0;
    let timer = null;
    let busy = false;

    async function request(path, body) {
      let response;
      try {
        response = await deps.fetch(API + path, {
          method: body ? "POST" : "GET",
          credentials: "same-origin",
          headers: body ? { "Content-Type": "application/json" } : undefined,
          body: body ? JSON.stringify(body) : undefined,
        });
      } catch {
        const error = new Error(TEXT.offline);
        error.offline = true;
        throw error;
      }
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const error = new Error(errorMessage(data));
        error.status = response.status;
        throw error;
      }
      return data;
    }

    function setStatus(message, kind) {
      el.message.textContent = message || "";
      el.message.className = "signin-msg" + (kind ? " " + kind : "");
    }

    function setFieldError(input, slot, message, invalid) {
      slot.textContent = message || "";
      if (message && invalid) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
    }

    function setBusy(button, on, label) {
      busy = on;
      button.disabled = on;
      if (on) button.setAttribute("aria-busy", "true");
      else button.removeAttribute("aria-busy");
      button.textContent = label;
    }

    function showStep(step) {
      el.emailStep.hidden = step !== "email";
      el.codeStep.hidden = step !== "code";
    }

    function updateResend() {
      const left = (resendAt - deps.now()) / 1000;
      const waiting = left > 0;
      el.resend.disabled = waiting || busy;
      el.resendWait.hidden = !waiting;
      el.countdown.textContent = formatCountdown(left);
      if (!waiting && timer !== null) {
        deps.clearInterval(timer);
        timer = null;
      }
    }

    function startCooldown() {
      resendAt = deps.now() + RESEND_COOLDOWN_SECONDS * 1000;
      if (timer === null) timer = deps.setInterval(updateResend, 1000);
      updateResend();
    }

    function stopCooldown() {
      if (timer !== null) deps.clearInterval(timer);
      timer = null;
    }

    function showEmailStep(message, kind) {
      showStep("email");
      el.code.value = "";
      setFieldError(el.code, el.codeError, "");
      setFieldError(el.email, el.emailError, "");
      setStatus(message, kind);
      el.email.focus();
    }

    function showCodeStep() {
      showStep("code");
      el.address.textContent = maskEmail(email);
      el.code.value = "";
      setFieldError(el.code, el.codeError, "");
      setStatus("");
      el.code.focus();
    }

    function requestFailed(error, input, slot) {
      const message = error.offline ? TEXT.offline : withNextStep(error.status, error.message);
      setFieldError(input, slot, message, false);
    }

    async function sendCode(event) {
      if (event) event.preventDefault();
      if (busy) return;
      const typed = el.email.value.trim();
      setStatus("");
      if (!isEmail(typed)) {
        setFieldError(el.email, el.emailError, TEXT.fullEmail, true);
        el.email.focus();
        return;
      }
      setFieldError(el.email, el.emailError, "");
      setBusy(el.requestButton, true, TEXT.sending);
      el.email.readOnly = true;
      try {
        await request("request-otp", { email: typed });
        email = typed;
        startCooldown();
        showCodeStep();
      } catch (error) {
        requestFailed(error, el.email, el.emailError);
        if (error.status === 422) el.email.setAttribute("aria-invalid", "true");
        el.email.focus();
      } finally {
        el.email.readOnly = false;
        setBusy(el.requestButton, false, TEXT.send);
      }
    }

    async function verifyCode(event) {
      if (event) event.preventDefault();
      if (busy) return;
      const code = codeDigits(el.code.value);
      el.code.value = code;
      setStatus("");
      if (code.length !== 6) {
        setFieldError(el.code, el.codeError, TEXT.sixDigits, true);
        el.code.focus();
        return;
      }
      setFieldError(el.code, el.codeError, "");
      setBusy(el.verifyButton, true, TEXT.checking);
      el.code.readOnly = true;
      updateResend();
      try {
        await request("verify-otp", { email, otp: code });
        stopCooldown();
        el.code.value = "";
        deps.onSignedIn();
      } catch (error) {
        if (error.status === 401) {
          setFieldError(el.code, el.codeError, TEXT.wrongCode, true);
        } else {
          requestFailed(error, el.code, el.codeError);
          if (error.offline) el.codeError.textContent += TEXT.offlineCode;
        }
        el.code.focus();
        el.code.select();
      } finally {
        el.code.readOnly = false;
        setBusy(el.verifyButton, false, TEXT.signIn);
        updateResend();
      }
    }

    async function resendCode() {
      if (busy || resendAt > deps.now()) return;
      setStatus("");
      setFieldError(el.code, el.codeError, "");
      busy = true;
      el.resend.disabled = true;
      el.resendLabel.textContent = TEXT.resending;
      try {
        await request("request-otp", { email });
        el.code.value = "";
        busy = false;
        startCooldown();
        setStatus(TEXT.newCode, "ok");
      } catch (error) {
        requestFailed(error, el.code, el.codeError);
      } finally {
        busy = false;
        el.resendLabel.textContent = TEXT.resend;
        updateResend();
        el.code.focus();
      }
    }

    // Paste: take the digits of the whole clipboard text, so "123 456" and
    // "123-456" both fill the code. Typing: keep digits only.
    function onPaste(event) {
      const text = event.clipboardData ? event.clipboardData.getData("text") : "";
      event.preventDefault();
      const value = el.code.value;
      const start = el.code.selectionStart == null ? value.length : el.code.selectionStart;
      const end = el.code.selectionEnd == null ? value.length : el.code.selectionEnd;
      const next = codeDigits(value.slice(0, start) + codeDigits(text) + value.slice(end)).slice(0, 6);
      el.code.value = next;
      if (el.code.setSelectionRange) el.code.setSelectionRange(next.length, next.length);
      setFieldError(el.code, el.codeError, "");
    }

    function onCodeInput() {
      const digits = codeDigits(el.code.value).slice(0, 6);
      if (digits !== el.code.value) el.code.value = digits;
      setFieldError(el.code, el.codeError, "");
    }

    function onEmailInput() {
      setFieldError(el.email, el.emailError, "");
    }

    el.expiry.textContent = minutesText(CODE_TTL_SECONDS);
    el.emailForm.addEventListener("submit", sendCode);
    el.codeForm.addEventListener("submit", verifyCode);
    el.code.addEventListener("paste", onPaste);
    el.code.addEventListener("input", onCodeInput);
    el.email.addEventListener("input", onEmailInput);
    el.resend.addEventListener("click", resendCode);
    el.back.addEventListener("click", () => {
      stopCooldown();
      resendAt = 0;
      showEmailStep("");
    });

    return {
      async checkSession() {
        try {
          await request("me");
          return true;
        } catch {
          return false;
        }
      },
      signedOut(message) {
        stopCooldown();
        resendAt = 0;
        showEmailStep(message, "ok");
      },
    };
  }

  const api = {
    RESEND_COOLDOWN_SECONDS, CODE_TTL_SECONDS, RATE_WINDOW_SECONDS, TEXT,
    errorMessage, withNextStep, isEmail, maskEmail, codeDigits, formatCountdown, minutesText, create,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
    return;
  }

  function start() {
    const byId = (id) => document.getElementById(id);
    const screen = byId("loginScreen");
    const shell = document.querySelector(".app-shell");
    const show = (signedIn) => {
      screen.classList.toggle("hidden", signedIn);
      shell.classList.toggle("hidden", !signedIn);
    };
    const page = create({
      emailStep: byId("emailStep"), codeStep: byId("codeStep"),
      emailForm: byId("requestOtpForm"), email: byId("loginEmail"), emailError: byId("emailError"),
      requestButton: byId("requestOtpButton"),
      codeForm: byId("verifyOtpForm"), code: byId("loginOtp"), codeError: byId("codeError"),
      verifyButton: byId("verifyOtpButton"),
      address: byId("codeAddress"), expiry: byId("codeExpiry"),
      resend: byId("resendCodeButton"), resendLabel: byId("resendLabel"),
      resendWait: byId("resendWait"), countdown: byId("resendCountdown"),
      back: byId("backToEmailButton"), message: byId("loginMessage"),
    }, {
      fetch: (url, options) => root.fetch(url, options),
      now: () => Date.now(),
      setInterval: (fn, ms) => root.setInterval(fn, ms),
      clearInterval: (id) => root.clearInterval(id),
      onSignedIn: () => show(true),
    });
    root.OpenProfileSignIn = {
      signedOut(message) {
        show(false);
        page.signedOut(message);
      },
    };
    page.checkSession().then((signedIn) => {
      show(signedIn);
      if (!signedIn) byId("loginEmail").focus();
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})(typeof window !== "undefined" ? window : this);
