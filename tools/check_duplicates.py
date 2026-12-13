"""Run the browser duplicate check headless and check or report its counts.

Default: the curated synthetic file (tests/fixtures/duplicates_curated.csv)
must give the totals of docs/design-duplicate-candidates.md section 10, and
the SQL cleaners must give what the JS cleaners give on edge inputs.

    python tools/check_duplicates.py

A file you name: masked counts only (lists, reasons, over-merges, run time
and peak tab memory). No value from the file is printed or saved.

    python tools/check_duplicates.py --file PATH --id COLUMN [--address] [--weak] [--shared]

The browser (Chrome or Edge) loads DuckDB-WASM from its CDN, as the app does.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import importlib.util
import io
import json
import mimetypes
import subprocess
import sys
import tempfile
import threading
import time
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "frontend" / "static"
CURATED = REPO / "tests" / "fixtures" / "duplicates_curated.csv"
SAMPLE_ROWS = 200

_spec = importlib.util.spec_from_file_location("compare_engines", REPO / "tools" / "compare_engines.py")
_compare = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_compare)
find_browser = _compare.find_browser

# The page reduces the result to counts before sending it back: the full
# result of a large file is too big to send, and it holds values.
MASK_JS = r"""
function maskedCounts(result, detected) {
  const nums = (o) => {
    const out = {};
    for (const [k, v] of Object.entries(o || {})) {
      if (typeof v === "number") out[k] = v;
      else if (v && typeof v === "object" && !Array.isArray(v)) {
        const inner = nums(v);
        if (Object.keys(inner).length) out[k] = inner;
      }
    }
    return out;
  };
  const om = result.overmerge;
  const left = result.left_out || {};
  const overCap = left.over_cap || [];
  const skip = new Set(["message", "ready", "pin_india", "address_on"]);
  const omSummary = om ? nums(om.summary) : null;
  if (omSummary) delete omSummary.reasons;
  const tally = (keys) => Object.fromEntries(keys.map((k) => [k, 0]));
  // Different-ID groups by their strongest link, and by size.
  const EVIDENCE = ["same_pan", "same_mobile", "same_email", "initials_and_contact", "similar_name_and_contact", "other"];
  const linkRank = (l) => {
    const e = l.evidence || {}, contact = e.mobile || e.email;
    if (e.pan) return 0;
    if (!contact || l.grade === "shared_contact") return 5;
    if (Number(l.jw) >= 1) return e.mobile ? 1 : 2;
    return l.initials ? 3 : 4;
  };
  const SIZES = [["2", 2], ["3-5", 5], ["6-10", 10], ["11-20", 20], ["over_20", Infinity]];
  // Distinct filled IDs per group; under_2 = one ID plus rows without an ID.
  const IDS = [["under_2", 1], ["2", 2], ["3", 3], ["4-5", 5], ["6+", Infinity]];
  const different = { by_evidence: tally(EVIDENCE), by_size: tally(SIZES.map(([k]) => k)),
    by_distinct_ids: Object.fromEntries(IDS.map(([k]) => [k, tally(EVIDENCE)])) };
  for (const g of result.groups || []) {
    if (g.status !== "different") continue;
    const evidence = EVIDENCE[Math.min(5, ...(g.links || []).map(linkRank))];
    different.by_evidence[evidence] += 1;
    const ids = Number(g.ids || 0);
    different.by_distinct_ids[IDS.find(([, max]) => ids <= max)[0]][evidence] += 1;
    const size = (g.rows || []).length;
    different.by_size[SIZES.find(([, max]) => size <= max)[0]] += 1;
  }
  // Over-merges by their first reason in this order, and how many share no name word.
  const MAIN = [["diff_pan", "different_pan"], ["diff_mob", "different_mobile"], ["diff_email", "different_email"],
    ["diff_spec", "different_specialty"]];
  const byMain = tally(MAIN.map(([, k]) => k).concat(["no_name_word_in_common", "other"]));
  let noWord = 0;
  for (const f of (om && om.flagged) || []) {
    const keys = f.reasons || [];
    if (!keys.includes("shared_word")) noWord += 1;
    const main = MAIN.find(([k]) => keys.includes(k));
    byMain[main ? main[1] : (keys.includes("shared_word") ? "other" : "no_name_word_in_common")] += 1;
  }
  return {
    rows: Number(result.rows || 0),
    columns_found: Object.keys(detected || {}).filter((k) => detected[k] && !skip.has(k)).sort(),
    candidate_pairs: Number(result.candidate_pairs || 0),
    graded_pairs: Number(result.graded_pairs || 0),
    groups: nums(result.summary),
    group_sizes: (result.groups || []).map((g) => (g.rows || []).length).sort((a, b) => b - a).slice(0, 10),
    different_groups: different,
    links_by_reason: nums(result.links),
    lists: nums(result.counts),
    overmerge: om ? {
      ...omSummary,
      by_reason: nums(om.summary && om.summary.reasons),
      by_main_reason: byMain,
      no_name_word_in_common: noWord,
      over_limit_rows: (om.over_limit || []).map((x) => Number(x.rows || 0)).slice(0, 20),
    } : null,
    left_out: {
      values_over_cap: overCap.length,
      rows_on_values_over_cap: overCap.reduce((n, x) => n + Number(x.rows || 0), 0),
      invalid: nums(left.invalid),
      name_blocks_over_cap: Number(left.name_blocks_over_cap || 0),
      name_block_rows_over_cap: Number(left.name_block_rows_over_cap || 0),
    },
    engine_seconds: result.seconds == null ? null : Number(result.seconds),
  };
}
"""

HARNESS_PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>OpenProfile duplicate harness</title>
<script src="/static/lab/profile-rules.js"></script>
<script src="/static/duplicate-rules.js"></script></head>
<body><script>""" + MASK_JS + """</script>
<script type="module">
const post = (body) => fetch("/result", { method: "POST", body: JSON.stringify(body) });
try {
  const job = await (await fetch("/job")).json();
  const D = window.OpenProfileDuplicates;
  const profiler = await import("/static/browser-profiler.js");
  const dup = await import("/static/browser-duplicates.js");
  await profiler.startEngine();
  const out = {};
  if (job.check) {
    const blob = await (await fetch("/data")).blob();
    const detected = D.detectColumns(job.columns);
    const settings = { roles: detected.roles, id: job.check.id, address_on: job.check.address_on,
      weak: job.check.weak, shared: job.check.shared };
    const result = await dup.findDuplicates(new File([blob], "data.csv"), "auto", settings);
    out.counts = maskedCounts(result, detected);
  }
  if (job.clean) {
    const blob = new Blob([job.clean.csv]);
    const rows = await dup.cleanFile(new File([blob], "edge.csv"), "auto", job.clean.settings);
    const js = {
      c_mobile: (r) => D.normMobile(r.mobile), c_email: (r) => D.normEmail(r.email),
      c_pan: (r) => D.normPan(r.pan), c_pin: (r) => D.normPin(r.pin), c_spec: (r) => D.normSpec(r.specialty),
      c_address: (r) => D.normAddress(r.address), c_id: (r) => D.normId(r.id), nm: (r) => D.normName(r.name),
    };
    out.clean = { rows: rows.length, mismatches: [] };
    for (const r of rows) {
      for (const [field, f] of Object.entries(js)) {
        const want = f(r) ?? null, got = r[field] ?? null;
        if (want !== got) out.clean.mismatches.push({ rid: r.rid, field, raw: r, js: want, sql: got });
      }
    }
  }
  await post({ ok: true, counts: out.counts, clean: out.clean });
} catch (error) {
  await post({ ok: false, error: String((error && error.stack) || error) });
}
</script></body></html>
"""

# ------------------------------------------------------------------
# Expected totals on the curated file (design section 10)
# ------------------------------------------------------------------
CURATED_SETTINGS = {"id": "finalmdmid", "address_on": False, "weak": False, "shared": False}
EXPECTED = {
    "summary.groups": 9, "summary.rows": 19, "summary.strong": 6, "summary.possible": 3,
    "summary.different": 6, "summary.different_rows": 13, "summary.merged": 3, "summary.merged_rows": 6,
    "overmerge.checked": 6, "overmerge.flagged": 3, "overmerge.strong": 3, "overmerge.possible": 0,
    "overmerge.rows": 7, "overmerge.over_limit": 0, "overmerge.not_confirmed": 1,
    "counts.pan_conflict_pans": 1, "counts.pan_conflict_rows": 2, "counts.pan_conflict_pairs": 1,
    "counts.shared_contact": 2, "counts.weak_outside": 1,
    "counts.lowered_by_specialty": 2, "counts.lowered_still_grouped": 1,
}

# Edge inputs for the cleaners: one row each, every column read.
EDGE_HEADER = ["id", "name", "mobile", "email", "pan", "pincode", "speciality", "address"]
EDGE_ROWS = [
    ["F1001", "Dr. Rajesh Kumar Sharma", "+91 98765 01234", "RK.Sharma@ClinicMail.in", "abcps1234k", "400053", "Cardiology", "12, Linking Rd."],
    [" NA ", "DR R.K. SHARMA", "+91-9876501234", "noemail@example.com", "ABCPS1234", "040005", "Obstetrics and Gynaecology", "flat 4-B   MG road"],
    ["null", "Sharma Rajesh Kumar", "919876501234", "a@b", "ABCPS 1234K", "4000531", "ENT", "---"],
    ["-", "Smt. Neha Singh", "09876501234", "x.y@z.co.in", "", "1234567", "", ""],
    ["F 1002", "Jos\u00e9 D'Souza", "9999999999", "  Some.One@Mail.IN ", "AB1PS1234K", " 560038 ", "  cardio-logy ", "No. 5, 2nd Cross"],
    ["F1003", "Prof. Dr. Ay\u0131e Khan", "98765 0123", "dummy@hospital.com", "\u00a0abcps1234k\t", "400 053", "\u0131ENT", "Road\u00a0No 3"],
    ["F1004", "", "5876501234", "test.doctor@mail.com", "ABCPS1234K", "", "Cardiologist", "x"],
    ["F1005", "Mohd. Irfan O'Brien-Shaikh", "+91 98200 98200 ", "na@na.com", "ZZZZZ9999Z", "110024", "Gen. Medicine", "A-12/3"],
    ["", "Dr Dr Dr", "98765012345", "info@clinic", "abcde1234f", "000000", "MD (Medicine)", "  "],
    ["0", "R K", "+919876501234", "UPPER@CASE.COM", "pqrsx0000y", "700019", "Dermatology & Venereology", "12 Linking Road"],
]


def edge_csv() -> str:
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(EDGE_HEADER)
    writer.writerows(EDGE_ROWS)
    return out.getvalue()


EDGE_SETTINGS = {
    "roles": {"name": "name", "name_parts": None, "mobile": "mobile", "email": "email", "pan": "pan",
              "pin": "pincode", "specialty": "speciality", "city": None, "address": "address"},
    "id": "id", "address_on": True,
}


def get(result: dict, dotted: str):
    value = result
    for part in dotted.split("."):
        value = None if value is None else value.get(part)
    return value


def check_totals(counts: dict) -> list[str]:
    flat = {"summary": counts.get("groups"), "counts": counts.get("lists"), "overmerge": counts.get("overmerge")}
    return [f"{key}: expected {want}, got {get(flat, key)}" for key, want in EXPECTED.items() if get(flat, key) != want]


# ------------------------------------------------------------------
# Masked report: counts only, never a value or a row number
# ------------------------------------------------------------------
def masked_report(counts: dict, seconds: float, memory: dict | None) -> dict:
    """The page's counts (maskedCounts) plus run time and peak memory."""
    return {**counts, "wall_seconds": round(seconds, 1), "peak_memory": memory}


# ------------------------------------------------------------------
# Peak memory of the browser processes (Windows)
# ------------------------------------------------------------------
class _Counters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t)]


def _peaks(pid: int):
    k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(0x1000 | 0x0400, False, pid)
    if not handle:
        return None
    try:
        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        if not psapi.GetProcessMemoryInfo(ctypes.c_void_p(handle), ctypes.byref(counters), counters.cb):
            return None
        return counters.PeakPagefileUsage, counters.PeakWorkingSetSize
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))


def _processes(exe: str, tag: str) -> list[tuple[int, str]]:
    script = (f"Get-CimInstance Win32_Process -Filter \"Name='{exe}'\" | Where-Object {{ $_.CommandLine -like '*{tag}*' }} | "
              "ForEach-Object { \"$($_.ProcessId)`t$(if ($_.CommandLine -match '--type=([\\w-]+)') { $matches[1] } else { 'browser' })\" }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True).stdout
    return [(int(a), b) for a, b in (line.split("\t") for line in out.splitlines() if "\t" in line)]


# ------------------------------------------------------------------
# Headless run
# ------------------------------------------------------------------
def make_handler(job: dict, data: Path | None, outcome: dict, done: threading.Event):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_body(self, body: bytes, content_type: str):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/harness.html":
                return self.send_body(HARNESS_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/job":
                return self.send_body(json.dumps(job).encode("utf-8"), "application/json")
            if path == "/data" and data:
                return self.send_body(data.read_bytes(), "application/octet-stream")
            if path.startswith("/static/"):
                target = (STATIC / path[len("/static/"):]).resolve()
                if target.is_file() and STATIC.resolve() in target.parents:
                    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                    if target.suffix in {".js", ".mjs"}:
                        content_type = "text/javascript; charset=utf-8"
                    return self.send_body(target.read_bytes(), content_type)
            self.send_error(404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            outcome.update(json.loads(self.rfile.read(length).decode("utf-8")))
            self.send_body(b"ok", "text/plain")
            done.set()

    return Handler


def run_headless(job: dict, data: Path | None, browser: str, timeout: float, measure: bool):
    outcome: dict = {}
    done = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(job, data, outcome, done))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile_dir = tempfile.mkdtemp(prefix="openprofile-dups-")
    url = f"http://127.0.0.1:{server.server_address[1]}/harness.html"
    started = time.time()
    process = subprocess.Popen([browser, "--headless=new", "--disable-gpu", "--no-first-run",
                                "--no-default-browser-check", "--disable-extensions",
                                f"--user-data-dir={profile_dir}", url],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    best, kinds, last_scan = {}, {}, 0.0
    measure = measure and sys.platform == "win32"
    try:
        while not done.wait(1.0 if measure else timeout):
            if not measure or time.time() - started > timeout:
                raise RuntimeError(f"no result within {timeout:.0f} s")
            if time.time() - last_scan > 8:
                kinds.update(dict(_processes(Path(browser).name, Path(profile_dir).name)))
                last_scan = time.time()
            for pid in kinds:
                p = _peaks(pid)
                if p:
                    old = best.get(pid, (0, 0))
                    best[pid] = (max(old[0], p[0]), max(old[1], p[1]))
    finally:
        for pid in kinds:
            p = _peaks(pid)
            if p:
                old = best.get(pid, (0, 0))
                best[pid] = (max(old[0], p[0]), max(old[1], p[1]))
        process.kill()
        process.wait()
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile_dir, ignore_errors=True)
    seconds = time.time() - started
    if not outcome.get("ok"):
        raise RuntimeError(f"browser check failed: {outcome.get('error')}")
    memory = None
    if measure:
        gb = lambda b: round(b / 2**30, 2)
        renderers = [best[p] for p in best if kinds.get(p) == "renderer"]
        memory = {"renderer_private_gb": gb(max((r[0] for r in renderers), default=0)),
                  "renderer_working_set_gb": gb(max((r[1] for r in renderers), default=0))}
    return outcome, seconds, memory


def column_samples(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
        sample = handle.read(1 << 20)
    dialect = csv.Sniffer().sniff(sample.splitlines()[0]) if sample else csv.excel
    reader = csv.reader(io.StringIO(sample), dialect)
    header = next(reader)
    rows = [row for _, row in zip(range(SAMPLE_ROWS), reader)]
    return [{"name": name, "values": [r[i] for r in rows if i < len(r)]} for i, name in enumerate(header)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, help="a CSV file: masked counts only")
    parser.add_argument("--id", help="ID column to compare against (with --file)")
    parser.add_argument("--address", action="store_true", help="use the address (with --file)")
    parser.add_argument("--weak", action="store_true", help="group weak pairs too (with --file)")
    parser.add_argument("--shared", action="store_true", help="group shared-contact pairs too (with --file)")
    parser.add_argument("--browser", help="path to Chrome or Edge")
    parser.add_argument("--timeout", type=float, default=3600)
    args = parser.parse_args()
    browser = find_browser(args.browser)

    if args.file:
        columns = column_samples(args.file)
        if args.id and args.id not in {c["name"] for c in columns}:
            raise SystemExit("--id is not a column of the file")
        job = {"columns": columns, "check": {"id": args.id, "address_on": args.address, "weak": args.weak,
                                             "shared": args.shared}}
        outcome, seconds, memory = run_headless(job, args.file, browser, args.timeout, measure=True)
        print(json.dumps(masked_report(outcome["counts"], seconds, memory), indent=2))
        return 0

    job = {"columns": column_samples(CURATED), "check": CURATED_SETTINGS,
           "clean": {"csv": edge_csv(), "settings": EDGE_SETTINGS}}
    outcome, seconds, _ = run_headless(job, CURATED, browser, args.timeout, measure=False)
    problems = check_totals(outcome["counts"])
    for m in outcome["clean"]["mismatches"]:
        problems.append(f"cleaner {m['field']} row {m['rid']}: JS {m['js']!r}, SQL {m['sql']!r} (raw {m['raw']!r})")
    print(f"curated file: {outcome['counts']['rows']} rows, {len(EXPECTED)} totals checked; "
          f"cleaners: {outcome['clean']['rows']} edge rows x 8 fields; {seconds:.1f} s")
    for line in problems:
        print("MISMATCH", line)
    print("OK" if not problems else f"{len(problems)} mismatch(es)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
