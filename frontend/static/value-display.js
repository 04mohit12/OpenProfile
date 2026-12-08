// Shows whitespace that a browser would otherwise hide.
//
// Browsers squeeze repeated spaces into one and drop leading/trailing ones,
// so "A  B" and "A B" look identical on screen even though they are different
// values. showSpaces() makes the difference visible:
//   leading, trailing and repeated spaces -> "·"
//   tab -> "⇥", line break -> "↵", any other space character (e.g. non-breaking) -> "⍽"
// A single ordinary space between words is left as it is.
(function (root) {
  "use strict";

  const SPACE_MARK = "·";
  const TAB_MARK = "⇥";
  const LINE_BREAK_MARK = "↵";
  const OTHER_SPACE_MARK = "⍽";
  const WHITESPACE = /\s/;

  function markFor(ch) {
    if (ch === " ") return SPACE_MARK;
    if (ch === "\t") return TAB_MARK;
    if (ch === "\n" || ch === "\r") return LINE_BREAK_MARK;
    return OTHER_SPACE_MARK;
  }

  function showSpaces(value) {
    const text = String(value);
    const chars = Array.from(text);
    let out = "";
    let flagged = false;

    for (let i = 0; i < chars.length; i += 1) {
      const ch = chars[i];
      if (!WHITESPACE.test(ch)) {
        out += ch;
        continue;
      }
      const singleInnerSpace =
        ch === " " &&
        i > 0 && i < chars.length - 1 &&
        !WHITESPACE.test(chars[i - 1]) &&
        !WHITESPACE.test(chars[i + 1]);
      if (singleInnerSpace) {
        out += ch;
      } else {
        out += markFor(ch);
        flagged = true;
      }
    }

    return {
      text: out,
      flagged,
      note: flagged ? "Contains extra spaces or hidden whitespace (shown as · ⇥ ↵ ⍽)" : "",
    };
  }

  const api = { showSpaces };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.OpenProfileDisplay = api;
  }
})(typeof window !== "undefined" ? window : this);
