"""The browser profiler's rules (frontend/static/lab/profile-rules.js) must give
the same answers as the main app (backend/app/core/profiler.py).

Each test runs the JavaScript with Node.js on the same inputs as the Python
function and compares the results. Skipped if Node.js is not installed.
"""
import functools
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import polars as pl
import pytest

from backend.app.core import profiler

STATIC = Path(__file__).resolve().parents[1] / "frontend" / "static"
RULES = STATIC / "lab" / "profile-rules.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def run_js(body, payload):
    """Run `body` with `rules` and `input` defined; it must return a JSON-able value."""
    script = (
        "const rules = require(process.argv[1]);"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        f"const output = (() => {{ {body} }})();"
        "process.stdout.write(JSON.stringify(output));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(RULES)], input=json.dumps(payload),
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


COLUMN_NAMES = [
    "id", "ID", "customer_id", "CustomerID", "customerId", "customer-id", "Customer ID",
    "amount_paid", "is_paid", "valid", "paid", "uuid", "record_identifier", "AccountId",
    "memrecno", "Batch_Local_id", "srcrecno", "employeeID", "product_id_2", "Id_number",
    "value_date", "txn_dt", "DOB", "BirthDate", "createdDate", "ABCRUNDATE", "update",
    "dates", "candidate", "dt", "date_of_birth", "Data", "", "   ", "__", "ÉcoleID",
    "zipcode", "Zip_Code", "PIN-CODE", "postal code", "Mobile", "phone_no", "Telephone",
    "contact-number", "EmailAddress", "e_mail", "email", "PhoneNoValidated",
    # one name per identifier hint, each matching that hint only
    "ref_identifier", "row_uuid", "CustomerIDs", "account_id_no", "record_id_ref",
    "employeeid_2", "productid_x",
    # record numbers, joined "...id" names, and words that only end in "id"
    "latestrecno", "memrecno", "srcrecno", "rec_no", "Batchid", "orderid", "groupid",
    "TxnId", "valid", "paid", "rapid", "covid", "recnote", "record_count", "abcid",
    "memidnum", "MemIdNum", "memid", "cust_idno", "member_id_num", "partyIdNbr", "validno", "rapidnum",
    "finalmdmid", "FinalMDMID", "srcmdmid", "eid", "EID", "final_eid", "mdm-eid", "FinalEid",
    "weid", "finaleid", "eid_date", "mdmidx", "squid",
    # code / number names
    "localRegcode", "CollectionCode", "invoice_no", "AccountNumber", "policy_num",
    "member_nbr", "no_of_items", "unit_cost", "codename", "barcode",
    # flag names, and look-alikes that are not flags
    "Autoflag", "KYCFlag", "active_flag", "nri_ind", "MinorIndicator", "consent_yn", "is_active",
    "has_kyc", "is", "island", "kind", "flagship", "redflag_reason", "Has", "IS_NRI",
]


@needs_node
def test_column_name_rules_match_python():
    got = run_js(
        "return input.map((n) => [rules.isIdentifierName(n), rules.isDateName(n),"
        " rules.hasHint(n, rules.POSTAL_HINTS), rules.hasHint(n, rules.PHONE_HINTS),"
        " rules.hasHint(n, rules.EMAIL_HINTS), rules.isCodeName(n), rules.isFlagName(n)]);",
        COLUMN_NAMES,
    )

    def hint(name, hints):
        compact = name.lower().replace("_", "").replace(" ", "").replace("-", "")
        return any(h in compact for h in hints)

    expected = [
        [profiler.is_identifier_name(n), profiler.is_date_name(n),
         hint(n, ("zipcode", "postalcode", "postcode", "pincode")),
         hint(n, ("phone", "mobile", "phonenumber", "telephone", "contactnumber")),
         hint(n, ("email", "emailaddress")), profiler.is_code_name(n), profiler.is_flag_name(n)]
        for n in COLUMN_NAMES
    ]
    assert got == expected


@needs_node
def test_mdm_enterprise_id_names_are_identifiers_in_the_browser():
    names = ["finalmdmid", "srcmdmid", "eid", "final_eid", "FinalEid",
             "paid", "valid", "squid", "weid", "finaleid", "eid_date", "mdmidx"]
    got = run_js("return input.map((n) => rules.isIdentifierName(n));", names)
    assert got == [True] * 5 + [False] * 7


@needs_node
def test_date_format_lists_and_labels_match_python():
    got = run_js(
        "return { date: rules.DATE_FORMATS, datetime: rules.DATETIME_FORMATS,"
        " compact: rules.COMPACT_DATE_FORMAT,"
        " labels: [...rules.DATE_FORMATS, ...rules.DATETIME_FORMATS].map(rules.describeDateFormat) };",
        None,
    )
    assert got["date"] == list(profiler.DATE_FORMATS)
    assert got["datetime"] == list(profiler.DATETIME_FORMATS)
    assert got["compact"] == profiler.COMPACT_DATE_FORMAT
    assert got["labels"] == [
        profiler.describe_date_format(f) for f in (*profiler.DATE_FORMATS, *profiler.DATETIME_FORMATS)
    ]


SHAPE_SAMPLES = [
    "15-AUG-22", "15-aug-22", "1-JAN-85", "15-AUG-022", "01/02/03", "1/2/03", "01/02/3",
    "15-AUG-22 10:30:00", "1/2/03 9:05", "01.02.03",
    "2021-05-20", "2021-5-2", "21-05-20", "20-05-2021", "5/2/2021", "05/02/2021", "2021/05/20",
    "20.05.2021", "15-AUG-2022", "15-aug-2022", "15-Sept-2022", "2021-05-20 15:44:22",
    "2021-05-20T15:44:22", "2021-05-20 15:44:22.123", "2021-05-20 15:44:22.", "2021-05-20 9:05",
    "2021-05-20 09:5", "20/05/2021 9:05", "20-AUG-2021 10:00:00", "20210520", "2021-05-20x",
    " 2021-05-20", "2021-05-20 15:44:22.1234567891", "1-1-2021", "123-05-2021",
]


@needs_node
def test_format_shapes_accept_the_same_values_as_python():
    formats = [*profiler.DATE_FORMATS, *profiler.DATETIME_FORMATS, profiler.COMPACT_DATE_FORMAT]
    got = run_js(
        "return input.formats.map((f) => { const re = new RegExp(rules.formatShape(f).regex);"
        " return input.values.map((v) => re.test(v)); });",
        {"formats": formats, "values": SHAPE_SAMPLES},
    )
    expected = [
        [re.search(profiler.format_shape_regex(f), v) is not None for v in SHAPE_SAMPLES]
        for f in formats
    ]
    assert got == expected


NUMBER_SAMPLES = [
    "5", "+5", "-5", "05", "-0", "00", "1_000", "1,000", "0x10", "9223372036854775807",
    "9223372036854775808", "-9223372036854775808", "-9223372036854775809", "1e3", "1E5",
    "1e+5", "1.0", ".5", "5.", "+.5", "-1.5e-3", "1.", ".", "+", "-", "e5", "1e", "1e5.5",
    "inf", "-inf", "nan", "NaN", "Infinity", "1.5f", "1d", "١٢", "５", "1 000", "12abc",
]


@needs_node
def test_number_shapes_match_polars():
    """Integer = what Polars casts to Int64; decimal shape = what it casts to Float64
    (the browser then also requires a finite value, as the main app does)."""
    got = run_js(
        "const i = new RegExp(rules.INTEGER_SHAPE), d = new RegExp(rules.DECIMAL_SHAPE);"
        " return input.map((v) => [i.test(v) && BigInt(v.replace(/^\\+/, '')) >= rules.INT64_MIN"
        " && BigInt(v.replace(/^\\+/, '')) <= rules.INT64_MAX, d.test(v)]);",
        NUMBER_SAMPLES,
    )
    series = pl.Series(NUMBER_SAMPLES)
    as_int = series.cast(pl.Int64, strict=False).is_not_null().to_list()
    as_float = series.cast(pl.Float64, strict=False)
    finite_or_regular = [
        value is not None and text.lower().lstrip("+-") not in ("inf", "infinity", "nan")
        for text, value in zip(NUMBER_SAMPLES, as_float.to_list())
    ]
    assert got == [[a, b] for a, b in zip(as_int, finite_or_regular)]


@needs_node
def test_round_half_even_matches_python_round():
    rng = random.Random(11)
    values = [0.125, 0.375, 2.675, 1.005, -1.005, 0.5, 1.5, 2.5, -2.5, 1e-9, -0.00001,
              123456.78905, 5.12499999, 5.125, 33.335, 1e17 + 0.5, 0.0, 9.99995]
    values += [rng.uniform(-1e6, 1e6) for _ in range(2000)]
    values += [round(rng.uniform(-100, 100), rng.randint(1, 6)) for _ in range(2000)]
    values += [rng.randint(0, 10**6) / 2 ** rng.randint(1, 20) for _ in range(1000)]
    got = run_js(
        "return input.map((v) => [rules.roundHalfEven(v, 2), rules.roundHalfEven(v, 4)]);",
        values,
    )
    assert got == [[round(v, 2), round(v, 4)] for v in values]


@needs_node
def test_whitespace_list_is_what_polars_trims():
    every_char = [chr(c) for c in range(0x3001) if not 0xD800 <= c <= 0xDFFF]
    trimmed = pl.Series([f"{c}x{c}" for c in every_char]).str.strip_chars().to_list()
    polars_whitespace = [c for c, t in zip(every_char, trimmed) if t == "x"]
    got = run_js("return rules.WHITESPACE_CHARS;", None)
    assert sorted(got) == sorted(polars_whitespace)


def test_duckdb_page_loads_the_rules_and_the_shared_profiler():
    html = (STATIC / "lab" / "duckdb.html").read_text(encoding="utf-8")
    assert '<script src="/static/lab/profile-rules.js"></script>' in html
    assert html.index("/static/lab/profile-rules.js") < html.index('<script type="module">')
    assert 'from "/static/browser-profiler.js"' in html
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    assert "window.OpenProfileRules" in engine
    assert all(ord(ch) < 128 for ch in engine), "keep the module ASCII-only (use \\u escapes)"


def test_browser_profiler_uses_the_same_pattern_masks_as_the_main_app():
    """The browser builds masks with the same five regex replacements, in the same order."""
    import inspect

    source = inspect.getsource(profiler.mask_expr)
    python_steps = re.findall(r'replace_all\(r"([^"]+)", "([^"]*)"\)', source)
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    mask_sql = engine[engine.index("const MASK_SQL"):engine.index("`;", engine.index("const MASK_SQL"))]
    browser_steps = [
        (pattern.replace("\\\\", "\\"), replacement)
        for pattern, replacement in re.findall(r"'([^']+)', '([^']*)', 'g'", mask_sql)
    ]
    assert python_steps == [
        (r"\p{N}", "9"), (r"\p{M}", ""), (r"\p{Lu}", "A"), (r"\p{Ll}", "a"), (r"[^\P{L}Aa]", "A"),
    ]
    assert browser_steps == python_steps


@needs_node
def test_placeholder_values_and_character_check_types_match_python():
    got = run_js("return [rules.PLACEHOLDER_VALUES, rules.CHARACTER_CHECK_TYPES];", None)
    assert sorted(got[0]) == sorted(profiler.PLACEHOLDER_VALUES)
    assert sorted(got[1]) == sorted(profiler.CHARACTER_CHECK_TYPES)


@needs_node
def test_main_pattern_matches_python():
    rng = random.Random(11)
    cases = [[[], 0, 0], [[{"pattern": "9", "count": 5, "percentage": 100.0}], 5, 1]]
    for _ in range(3000):
        total = rng.randint(1, 400)
        top = rng.randint(1, total)
        distinct = 1 if top == total else rng.randint(2, 30)
        percentage = round(top / total * 100, 2)
        cases.append([[{"pattern": "A9", "count": top, "percentage": percentage}], total, distinct])
    got = run_js(
        "return [rules.MAIN_PATTERN_SHARE, input.map(([t, n, d]) => rules.mainPattern(t, n, d))];",
        cases,
    )
    assert got[0] == profiler.MAIN_PATTERN_SHARE
    assert got[1] == [profiler.main_pattern(*case) for case in cases]
    assert any(result is not None for result in got[1])
    assert any(result is None for result in got[1])


@needs_node
def test_calendar_helpers_match_python_dates():
    from datetime import date

    rng = random.Random(5)
    ordinals = [1, 2, 59, 60, 61, 365, 366, date(1900, 1, 1).toordinal(), date(1970, 1, 1).toordinal(),
                date(2000, 2, 29).toordinal(), date(9999, 12, 31).toordinal()]
    ordinals += [rng.randint(1, date(9999, 12, 31).toordinal()) for _ in range(3000)]
    dates = [date.fromordinal(o) for o in ordinals]
    epoch = date(1970, 1, 1).toordinal()
    got = run_js(
        "return input.map(([y, m, d]) => { const n = rules.daysFromCivil(y, m, d);"
        " return [n, rules.civilFromDays(n)]; });",
        [[d.year, d.month, d.day] for d in dates],
    )
    assert got == [[d.toordinal() - epoch, [d.year, d.month, d.day]] for d in dates]


@needs_node
def test_year_zero_leap_seconds_and_alternatives():
    got = run_js(
        "const s = (y, m, d, h, mi, sec) => rules.daysFromCivil(y, m, d) * 86400 + h * 3600 + mi * 60 + sec;"
        " return { year0: rules.daysFromCivil(0, 1, 1), feb29: rules.civilFromDays(rules.daysFromCivil(0, 2, 29)),"
        " leap: rules.formatMoment(s(2021, 12, 31, 23, 59, 60), true), plain: rules.formatMoment(s(0, 1, 1, 0, 0, 0), false),"
        " alternatives: rules.AMBIGUOUS_DATE_ALTERNATIVES, pivot: rules.TWO_DIGIT_YEAR_PIVOT };",
        None,
    )
    # Year 0 is a leap year, 366 days before 0001-01-01.
    assert got["year0"] == -719162 - 366
    assert got["feb29"] == [0, 2, 29]
    assert got["leap"] == "2022-01-01 00:00:00"   # the main app rolls 23:59:60 into the next day
    assert got["plain"] == "0000-01-01"
    assert got["alternatives"] == profiler.AMBIGUOUS_DATE_ALTERNATIVES
    assert got["pivot"] == profiler.TWO_DIGIT_YEAR_PIVOT


def test_browser_profiler_returns_every_field_the_main_app_returns():
    """If the main app gains a field, the browser profiler must add it too."""
    df = pl.DataFrame({"customer_id": ["1", "2"], "joined": ["2021-01-01", None], "amount": ["5", "x"]})
    result = profiler.profile_dataframe(df)
    fields = set().union(*(column.keys() for column in result["columns"]))
    fields |= set(result) - {"columns"}   # file-level fields such as duplicate_row_count
    engine = (STATIC / "browser-profiler.js").read_text(encoding="utf-8")
    # "field: value", or the shorthand "field," for a variable of the same name
    missing = sorted(field for field in fields if not re.search(rf"\b{field}\s*[:,]", engine))
    assert missing == []


@needs_node
def test_flag_constants_match_python():
    got = run_js("return [rules.FLAG_PAIRS, rules.FLAG_VALUE_SHARE, rules.FLAG_MAX_DISTINCT, rules.FLAG_OTHER_VALUE_LIMIT];", None)
    assert got == [[list(p) for p in profiler.FLAG_PAIRS], profiler.FLAG_VALUE_SHARE,
                   profiler.FLAG_MAX_DISTINCT, profiler.FLAG_OTHER_VALUE_LIMIT]


# --------------------------------------------------
# Key analysis: the browser's search (profile-rules.js findKeys) must give
# the same answer as profiler.calculate_key_analysis.
# --------------------------------------------------

KEY_FIELDS = ("name", "inferred_type", "null_count", "blank_count", "distinct_count", "avg_length")


def key_case(df, monkeypatch=None):
    result = profiler.profile_dataframe(df)
    analysis = result["key_analysis"]
    distinct = df.unique(maintain_order=True)
    rows = [
        {name: (value.strip() if isinstance(value, str) else value) for name, value in row.items()}
        for row in distinct.to_dicts()
    ]
    columns = [{field: column[field] for field in KEY_FIELDS} for column in result["columns"]]
    return analysis, {"columns": columns, "rows": rows}


FIND_KEYS_JS = """
const rows = input.rows, total = rows.length;
const sampleRows = Math.min(total, input.sampleRows ?? rules.KEY_SAMPLE_ROWS);
const secondSampleRows = Math.min(total, input.secondSampleRows ?? rules.KEY_SECOND_SAMPLE_ROWS);
const count = (scope, names) => new Set(rows.slice(0, { sample: sampleRows, sample2: secondSampleRows, all: total }[scope])
  .map((row) => JSON.stringify(names.map((n) => row[n])))).size;
const cardinality = {};
for (const column of input.columns) cardinality[column.name] = count("all", [column.name]);
return rules.findKeys({ columns: input.columns, total, sampleRows, secondSampleRows, cardinality,
  distinctIn: async (scope, names) => count(scope, names), limits: input.limits ?? {} });
"""


def run_find_keys_many(payloads):
    script = (
        "const rules = require(process.argv[1]);"
        "const inputs = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        f"const one = async (input) => {{ {FIND_KEYS_JS} }};"
        "(async () => { const out = []; for (const input of inputs) out.push(await one(input)); return out; })()"
        ".then((output) => process.stdout.write(JSON.stringify(output)));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(RULES)], input=json.dumps(payloads),
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def run_find_keys(payload):
    script = (
        "const rules = require(process.argv[1]);"
        "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        f"(async () => {{ {FIND_KEYS_JS} }})().then((output) => process.stdout.write(JSON.stringify(output)));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(RULES)], input=json.dumps(payload),
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


def assert_same_keys(analysis, browser):
    assert browser["eligible_columns"] == analysis["eligible_columns"]
    assert browser["keys"] == analysis["keys"]
    assert browser["key_size"] == analysis["key_size"]
    assert browser["search_complete"] == analysis["search_complete"]
    near = analysis["near_key"]
    expected = None if near is None else {k: near[k] for k in ("columns", "distinct_combinations", "uniqueness_percentage")}
    assert browser["nearCandidate"] == expected


@needs_node
def test_key_constants_match_python():
    got = run_js(
        "return [rules.KEY_MAX_SIZE, rules.KEY_RESULT_LIMIT, rules.KEY_SAMPLE_ROWS, rules.KEY_SECOND_SAMPLE_ROWS, rules.KEY_TRIPLE_COLUMN_LIMIT,"
        " rules.KEY_MAX_FULL_CHECKS, rules.KEY_NEAR_PERCENTAGE, rules.KEY_NEAR_PAIR_CHECKS, rules.KEY_NEAR_EXAMPLES,"
        " rules.KEY_TEXT_MAX_AVG_LENGTH, rules.KEY_EXCLUDED_TYPES];", None)
    assert got == [profiler.KEY_MAX_SIZE, profiler.KEY_RESULT_LIMIT, profiler.KEY_SAMPLE_ROWS, profiler.KEY_SECOND_SAMPLE_ROWS,
                   profiler.KEY_TRIPLE_COLUMN_LIMIT, profiler.KEY_MAX_FULL_CHECKS, profiler.KEY_NEAR_PERCENTAGE,
                   profiler.KEY_NEAR_PAIR_CHECKS, profiler.KEY_NEAR_EXAMPLES, profiler.KEY_TEXT_MAX_AVG_LENGTH,
                   sorted(profiler.KEY_EXCLUDED_TYPES, key=["Decimal", "Boolean", "Empty"].index)]


RANDOM_KEY_CASES = 80


def random_key_table(seed):
    import random
    rng = random.Random(seed)
    names = ["src_code", "member_id", "colour", "shape", "seq", "amount", "remarks", "region", "lot_no"]
    chosen = rng.sample(names, rng.randint(2, 7))
    rows = rng.randint(2, 40)
    data = {}
    for name in chosen:
        if name == "amount":
            data[name] = [f"{rng.randint(0, 9)}.5" for _ in range(rows)]
        elif name == "remarks":
            data[name] = ["note " * 10 + str(rng.randint(0, 3)) for _ in range(rows)]
        else:
            card = rng.choice([1, 2, 3, 5, 40])
            pad = rng.choice(["", " "])
            values = [str(rng.randrange(card)) + (pad if rng.random() < 0.2 else "") for _ in range(rows)]
            if rng.random() < 0.15:
                values[0] = " "
            data[name] = values
    return pl.DataFrame(data)


@functools.lru_cache(maxsize=1)
def random_key_results():
    """Profile every random table in Python, then run all of them through the
    browser's search in ONE Node process (starting Node per case is slow on
    Windows). Returns {seed: (python analysis, browser result)}."""
    cases = {seed: key_case(random_key_table(seed)) for seed in range(RANDOM_KEY_CASES)}
    checked = {seed: case for seed, case in cases.items() if case[0] is not None}
    browser = run_find_keys_many([payload for _, payload in checked.values()])
    return {seed: (case[0], result) for (seed, case), result in zip(checked.items(), browser)}


@needs_node
@pytest.mark.parametrize("seed", range(RANDOM_KEY_CASES))
def test_browser_key_search_matches_python_on_random_tables(seed):
    results = random_key_results()
    if seed not in results:
        return  # fewer than two distinct rows: no key analysis
    analysis, browser = results[seed]
    assert_same_keys(analysis, browser)


@needs_node
@pytest.mark.parametrize("sample_rows, second", [(1, 3), (3, 3), (2, 5), (3, 100_000)])
def test_browser_key_search_matches_python_with_a_small_sample(monkeypatch, sample_rows, second):
    monkeypatch.setattr(profiler, "KEY_SAMPLE_ROWS", sample_rows)
    monkeypatch.setattr(profiler, "KEY_SECOND_SAMPLE_ROWS", second)
    df = pl.DataFrame({
        "batch": ["1", "1", "2", "2", "3", "3"],
        "item": ["1", "2", "1", "2", "1", "1"],
        "lot": ["a", "b", "a", "b", "a", "b"],
    })
    analysis, payload = key_case(df)
    payload["sampleRows"] = sample_rows
    payload["secondSampleRows"] = second
    assert_same_keys(analysis, run_find_keys(payload))


@needs_node
@pytest.mark.parametrize("triple_limit, full_checks", [(3, 200), (30, 0), (30, 1)])
def test_browser_key_search_matches_python_when_limits_are_hit(monkeypatch, triple_limit, full_checks):
    rows = [(a, b, c) for a in "12" for b in "12" for c in "12"]
    df = pl.DataFrame({"plant": [r[0] for r in rows], "line": [r[1] for r in rows],
                       "shift": [r[2] for r in rows], "plant_copy": [r[0] for r in rows]})
    monkeypatch.setattr(profiler, "KEY_TRIPLE_COLUMN_LIMIT", triple_limit)
    monkeypatch.setattr(profiler, "KEY_MAX_FULL_CHECKS", full_checks)
    analysis, payload = key_case(df)
    payload["limits"] = {"tripleColumnLimit": triple_limit, "maxFullChecks": full_checks}
    assert analysis["search_complete"] is False
    assert_same_keys(analysis, run_find_keys(payload))


# --------------------------------------------------
# Column relationships: the browser's search (findRelationships) must give
# the same answer as profiler.calculate_relationships.
# --------------------------------------------------

REL_FIELDS = ("name", "inferred_type", "validation_type", "null_count", "blank_count", "trimmed_distinct_count",
              "avg_length")

FIND_RELATIONSHIPS_JS = """
const missing = (v) => v === null || v === undefined || rules.isRelationshipPlaceholder(v);
const rows = input.rows.map((row) => Object.fromEntries(Object.entries(row).map(([k, v]) => [k, missing(v) ? null : v])));
const total = rows.length;
const sizes = [input.sample ?? rules.REL_SAMPLE_ROWS, input.second ?? rules.REL_SECOND_SAMPLE_ROWS];
const frames = [Math.min(total, sizes[0])];
if (total > sizes[0]) frames.push(Math.min(total, sizes[1]));
if (total > sizes[1]) frames.push(total);
const filled = (v) => v !== null && v !== undefined;
const cmp = (x, y) => (x < y ? -1 : x > y ? 1 : 0);
return rules.findRelationships({
  columns: input.columns, rowCount: input.rowCount, rowsChecked: total, stages: frames.length, limits: input.limits ?? {},
  placeholderRows: async (names) => names.map((name) => input.rows
    .filter((row) => row[name] !== null && row[name] !== undefined && rules.isRelationshipPlaceholder(row[name])).length),
  stageCounts: async (stage, a, candidates) => candidates.map((b) => {
    const seen = new Map(), n = new Map(); let r = 0, f = 0;
    for (const row of rows.slice(0, frames[stage])) {
      if (!filled(row[a])) continue;
      f += 1;
      if (!seen.has(row[a])) { seen.set(row[a], new Set()); n.set(row[a], 0); }
      if (filled(row[b])) { seen.get(row[a]).add(row[b]); n.set(row[a], n.get(row[a]) + 1); r += 1; }
    }
    let v = 0, d = 0, t = 0;
    for (const [value, set] of seen) { if (set.size > 1) v += 1; if (set.size >= 1) d += 1; if (n.get(value) >= 2) t += 1; }
    return { v, d, t, r, f };
  }),
  copyCounts: async (stage, pairs) => pairs.map(([a, b]) => {
    let m = 0, r = 0; const k = new Set();
    for (const row of rows.slice(0, frames[stage])) {
      if (!filled(row[a]) || !filled(row[b])) continue;
      r += 1; k.add(String(row[a]));
      if (String(row[a]) !== String(row[b])) m += 1;
    }
    return { m, r, k: k.size };
  }),
  squares: async (a, b) => {
    const count = (key) => { const m = new Map(); for (const row of rows) { if (!filled(row[a]) || !filled(row[b])) continue;
      const k = key(row); m.set(k, (m.get(k) || 0) + 1); } let s = 0; for (const c of m.values()) s += c * c; return s; };
    return { a: count((row) => JSON.stringify([row[a]])), ab: count((row) => JSON.stringify([row[a], row[b]])),
      b: count((row) => JSON.stringify([row[b]])) };
  },
  examples: async (a, b) => {
    const pairs = new Map();
    for (const row of rows) {
      if (!filled(row[a]) || !filled(row[b])) continue;
      if (!pairs.has(row[a])) pairs.set(row[a], new Map());
      const m = pairs.get(row[a]); m.set(row[b], (m.get(row[b]) || 0) + 1);
    }
    return [...pairs.entries()].filter(([, m]) => m.size > 1)
      .map(([value, m]) => ({ value, m, rows: [...m.values()].reduce((s, n) => s + n, 0) }))
      .sort((x, y) => (y.rows - x.rows) || cmp(x.value, y.value)).slice(0, rules.REL_EXAMPLE_LIMIT)
      .map(({ value, m, rows }) => ({ value: String(value), rows, dependents: [...m.entries()]
        .sort((x, y) => (y[1] - x[1]) || cmp(x[0], y[0])).slice(0, rules.REL_EXAMPLE_LIMIT)
        .map(([dv, n]) => ({ value: String(dv), rows: n })) }));
  },
});
"""


def rel_payload(df, result):
    def clean(value):
        if isinstance(value, str):
            value = value.strip()
            return value if value else None
        return value
    rows = [{name: clean(value) for name, value in row.items()} for row in df.unique(maintain_order=True).to_dicts()]
    columns = [{field: column[field] for field in REL_FIELDS} for column in result["columns"]]
    return {"columns": columns, "rows": rows, "rowCount": df.height}


def run_find_relationships_many(payloads):
    script = (
        "const rules = require(process.argv[1]);"
        "const inputs = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        f"const one = async (input) => {{ {FIND_RELATIONSHIPS_JS} }};"
        "(async () => { const out = []; for (const input of inputs) out.push(await one(input)); return out; })()"
        ".then((output) => process.stdout.write(JSON.stringify(output)));"
    )
    result = subprocess.run(
        [NODE, "-e", script, str(RULES)], input=json.dumps(payloads),
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)


RANDOM_REL_CASES = 80


def random_rel_table(seed):
    rng = random.Random(seed)
    rows = rng.randint(2, 300)
    codes = [str(rng.randrange(rng.choice([2, 4, 8, 40, 40]))) for _ in range(rows)]
    data = {"branch_code": codes}
    data["branch_name"] = [f"B{c}" for c in codes]
    for _ in range(rng.randint(0, 2)):           # a few wrong names (another spelling)
        i = rng.randrange(rows)
        data["branch_name"][i] = rng.choice(["X", f"b{codes[i]}"])
    data["region"] = [str(int(c) % 3) for c in codes]
    data["channel"] = [rng.choice(["A", "B", "C"]) for _ in range(rows)]
    data["amount"] = [f"{rng.randint(0, 99)}.5" for _ in range(rows)]
    for name in rng.sample(list(data), rng.randint(0, 2)):   # some missing and padded values
        for i in range(rows):
            if rng.random() < 0.1:
                data[name][i] = rng.choice([None, "", " " + str(data[name][i] or "") + " "])
    chosen = rng.sample(list(data), rng.randint(2, len(data)))
    return pl.DataFrame({name: data[name] for name in chosen}, schema={name: pl.String for name in chosen})


@functools.lru_cache(maxsize=1)
def random_rel_results():
    cases = {}
    for seed in range(RANDOM_REL_CASES):
        df = random_rel_table(seed)
        result = profiler.profile_dataframe(df)
        if result["relationships"] is not None:
            cases[seed] = (result["relationships"], rel_payload(df, result))
    browser = run_find_relationships_many([payload for _, payload in cases.values()])
    return {seed: (case[0], out) for (seed, case), out in zip(cases.items(), browser)}


@needs_node
@pytest.mark.parametrize("seed", range(RANDOM_REL_CASES))
def test_browser_relationships_match_python_on_random_tables(seed):
    results = random_rel_results()
    if seed in results:
        python, browser = results[seed]
        assert browser == python


@needs_node
def test_random_relationship_tables_cover_rules_and_exceptions():
    found = [python for python, _ in random_rel_results().values()]
    assert sum(bool(r["rules"]) for r in found) >= 20
    assert sum(bool(r["exceptions"]) for r in found) >= 3


@needs_node
@pytest.mark.parametrize("sample, second", [(4, 8), (1, 2), (8, 100_000)])
def test_browser_relationships_match_python_with_small_samples(monkeypatch, sample, second):
    monkeypatch.setattr(profiler, "REL_SAMPLE_ROWS", sample)
    monkeypatch.setattr(profiler, "REL_SECOND_SAMPLE_ROWS", second)
    codes = [f"{i:02d}" for i in range(6) for _ in range(4)]
    names = [f"N{c}" for c in codes]
    names[-1] = "WRONG"
    df = pl.DataFrame({"code": codes, "label": names, "grp": [c[-1] for c in codes]})
    result = profiler.profile_dataframe(df)
    payload = rel_payload(df, result) | {"sample": sample, "second": second}
    assert run_find_relationships_many([payload])[0] == result["relationships"]


@needs_node
def test_browser_relationships_match_python_when_columns_are_limited(monkeypatch):
    monkeypatch.setattr(profiler, "REL_MAX_COLUMNS", 2)
    df = random_rel_table(3)
    result = profiler.profile_dataframe(df)
    payload = rel_payload(df, result) | {"limits": {"maxColumns": 2}}
    assert run_find_relationships_many([payload])[0] == result["relationships"]


@needs_node
def test_relationship_constants_match_python():
    got = run_js("return [rules.REL_MAX_COLUMNS, rules.REL_SAMPLE_ROWS, rules.REL_SECOND_SAMPLE_ROWS,"
                 " rules.REL_EXCEPTION_PERCENTAGE, rules.REL_RULE_LIMIT, rules.REL_EXCEPTION_LIMIT,"
                 " rules.REL_EXAMPLE_LIMIT, rules.REL_DETERMINANT_MAX_AVG_LENGTH, rules.REL_EVIDENCE_FACTOR,"
                 " rules.REL_MIN_TESTED_VALUES, rules.REL_MIN_GROUP_TESTED_VALUES, rules.REL_LOW_COVERAGE_PERCENTAGE,"
                 " rules.REL_COPY_MIN_ROWS, rules.REL_COPY_MIN_VALUES, rules.REL_DUMMY_WORDS,"
                 " rules.REL_REPEATED_DIGIT_MIN, rules.REL_DUMMY_PATTERN, rules.REL_REPEATED_DIGIT_PATTERN,"
                 " rules.REL_IDENTITY_WORDS, rules.REL_GEOGRAPHY_WORDS, rules.REL_NUMBER_SUFFIXES,"
                 " rules.REL_WORD_ENDINGS, rules.REL_GROUPS, rules.REL_LOCATION_WORDS, rules.REL_LOCATION_SUFFIXES];", None)
    assert got == [profiler.REL_MAX_COLUMNS, profiler.REL_SAMPLE_ROWS, profiler.REL_SECOND_SAMPLE_ROWS,
                   profiler.REL_EXCEPTION_PERCENTAGE, profiler.REL_RULE_LIMIT, profiler.REL_EXCEPTION_LIMIT,
                   profiler.REL_EXAMPLE_LIMIT, profiler.REL_DETERMINANT_MAX_AVG_LENGTH,
                   profiler.REL_EVIDENCE_FACTOR, profiler.REL_MIN_TESTED_VALUES,
                   profiler.REL_MIN_GROUP_TESTED_VALUES, profiler.REL_LOW_COVERAGE_PERCENTAGE,
                   profiler.REL_COPY_MIN_ROWS, profiler.REL_COPY_MIN_VALUES, list(profiler.REL_DUMMY_WORDS),
                   profiler.REL_REPEATED_DIGIT_MIN, profiler.REL_DUMMY_PATTERN, profiler.REL_REPEATED_DIGIT_PATTERN,
                   list(profiler.REL_IDENTITY_WORDS), list(profiler.REL_GEOGRAPHY_WORDS),
                   list(profiler.REL_NUMBER_SUFFIXES), list(profiler.REL_WORD_ENDINGS), list(profiler.REL_GROUPS),
                   list(profiler.REL_LOCATION_WORDS), list(profiler.REL_LOCATION_SUFFIXES)]


# Group names checked in both engines: separators, camelCase, number
# suffixes, contact words at the end, look-alikes ("Panel", "pinned").
GROUP_NAMES = [
    ("mdmid", "Identifier"), ("legacycode", "Code"), ("CityCode", "Code"), ("doctor_id", "String"),
    ("panno", "String"), ("PAN_No", "String"), ("pan", "String"), ("Panel", "String"), ("email", "Email"),
    ("altemail", "String"), ("e-mail", "String"), ("MobileNumber", "String"), ("altmob", "String"),
    ("altPhoneNbr", "String"), ("contact", "Phone Number"), ("aadhar", "String"), ("Aadhaar Num", "String"),
    ("state", "String"), ("City", "String"), ("zipcode", "Postal Code"), ("pinned", "String"),
    ("PinCode", "String"), ("district_name", "String"), ("Geography", "String"), ("zone", "String"),
    ("speciality", "String"), ("name", "String"), ("visit_no", "String"),
    ("branch_code", "Code"), ("sol_id", "String"), ("branchid", "String"), ("OutletNo", "String"),
    ("hospital_id", "String"), ("officer_id", "String"), ("consolidated_id", "String"), ("Store Code", "String"),
]


@needs_node
def test_relationship_groups_match_python():
    columns = [{"name": n, "inferred_type": t if t not in ("Email",) else "String",
                "validation_type": "Email" if t == "Email" else None} for n, t in GROUP_NAMES]
    got = run_js("return input.flatMap((a) => input.map((b) => [rules.relationshipGroup(a, b), rules.isTendency(a, b)]));",
                 columns)
    expected = [[profiler.relationship_group(a, b), profiler.is_tendency(a, b)] for a in columns for b in columns]
    assert got == expected
    assert {g for g, _ in expected} == {"duplicates", "id", "identity", "geography", "other"}
    tendency = {(a["name"], b["name"]) for a in columns for b in columns if profiler.is_tendency(a, b)}
    assert ("doctor_id", "state") in tendency and ("pan", "state") in tendency
    assert ("branch_code", "state") not in tendency and ("sol_id", "state") not in tendency


RELATIONSHIP_PLACEHOLDER_SAMPLES = [
    "NA", "n/a", "#N/A", "Dummy", "UNKNOWN", "not available", "dummy@x.com", "TEST@x.com", "test123@x.com",
    "a_test_b", "noemail@abc.com", "NoEmail", "dr.dummy1", "contest@x.com", "latest", "testing", "attest",
    "no email", "dummyvalue", "9999999999", "00000", "1111111", "0000", "11", "0", "99999a", "98989898",
    "ravi@x.com", "Chennai", "T\u0045ST", "te st", "x-TeSt-y", "\u00e9test\u00e9", "\u0131test", "1-11111",
]


@needs_node
def test_relationship_placeholders_match_python():
    got = run_js("return input.map((v) => rules.isRelationshipPlaceholder(v));", RELATIONSHIP_PLACEHOLDER_SAMPLES)
    assert got == [profiler.is_relationship_placeholder(v) for v in RELATIONSHIP_PLACEHOLDER_SAMPLES]
    assert True in got and False in got


@needs_node
@pytest.mark.parametrize("a, b", [
    ("Phone Number", "String"), ("Integer", "Identifier"), ("Email", "Email"), ("Integer", "Float64"),
    ("Decimal(10,2)", "Integer"), ("Date", "Datetime"), ("Integer", "Date"), ("Boolean", "Integer"),
    ("Datetime", "Boolean"), ("Boolean", "Boolean"), ("Empty", "Date"),
])
def test_copy_type_compatibility_matches_python(a, b):
    assert run_js("return rules.copyTypesCompatible(...input);", [a, b]) == profiler.copy_types_compatible(a, b)


@needs_node
@pytest.mark.parametrize("sample, second", [(4, 8), (50, 200)])
def test_browser_copies_match_python_with_small_samples(monkeypatch, sample, second):
    monkeypatch.setattr(profiler, "REL_SAMPLE_ROWS", sample)
    monkeypatch.setattr(profiler, "REL_SECOND_SAMPLE_ROWS", second)
    mobile = [f"98{i:08d}" if i % 10 < 6 else None for i in range(300)]
    for late in (False, True):
        altmob = [mobile[i] if i % 10 == 0 else None for i in range(300)]
        if late:
            altmob[290] = "9800000001"
        df = pl.DataFrame({"code": [str(i % 30) for i in range(300)], "mobile": mobile, "altmob": altmob})
        result = profiler.profile_dataframe(df)
        payload = rel_payload(df, result) | {"sample": sample, "second": second}
        assert run_find_relationships_many([payload])[0] == result["relationships"]
        assert bool(result["relationships"]["copies"]) is not late


@needs_node
@pytest.mark.parametrize("args", [
    (0, 0, 0, 0), (90, 270, 270, 1350), (24, 48, 48, 488), (120, 360, 356, 2372),
    (600000, 3_600_000_000, 3_599_000_000, 120_000_000_000), (5, 7, 5, 13),
])
def test_evidence_test_matches_python_with_big_numbers(args):
    assert run_js("return rules.hasEvidence(...input);", list(args)) == profiler.has_evidence(*args)


def edge_relationship_tables():
    """The hand-built cases from test_profiler.py: chance agreement, values
    tested 4 vs 5, a rule with exceptions, missing and padded values."""
    def branches(n_codes=30, rows_per_code=3):
        codes = [f"{i:03d}" for i in range(n_codes) for _ in range(rows_per_code)]
        return {"branch_code": codes, "branch_name": [f"Branch {c}" for c in codes],
                "region": [f"R{int(c) % 6}" for c in codes],
                "channel": [["A", "B", "C"][i % 3] for i in range(len(codes))],
                "txn_no": [str(i) for i in range(len(codes))]}
    tables = []
    for tested in (3, 4, 5):
        data = branches(rows_per_code=1)
        for i in range(tested):
            for _ in range(8):
                data["branch_code"].append(f"{i:03d}"); data["branch_name"].append(f"Branch {i:03d}")
                data["region"].append(f"R{i % 6}"); data["channel"].append("A")
                data["txn_no"].append(str(len(data["txn_no"])))
        tables.append(data)
    data = branches(n_codes=40); data["region"][1] = "r0"; tables.append(data)
    data = branches(); data["branch_code"][0] = " 000 "; data["region"][1] = None; data["region"][2] = "  "
    tables.append(data)
    tables.append({"city": [f"C{i}" for i in range(12) for _ in range(2)], "gender": ["F"] * 22 + ["M", "M"],
                   "txn_no": [str(i) for i in range(24)]})
    data = branches()
    data["customer_type_code"] = ["D" if int(c) % 2 else "H" for c in data["branch_code"]]
    data["customer_type"] = ["Doctor" if t == "D" else "Hospital" for t in data["customer_type_code"]]
    tables.append(data)
    data = branches(rows_per_code=1)
    data["addr"] = [f"A{i}" for i in range(30)]; data["loc"] = [f"L{i}" for i in range(30)]
    for _ in range(10):
        for name, value in (("branch_code", "000"), ("branch_name", "Branch 000"), ("region", "R0"),
                            ("channel", "A"), ("addr", "A0"), ("loc", "L0")):
            data[name].append(value)
        data["txn_no"].append(str(len(data["txn_no"])))
    tables.append(data)
    # 23 rules with exceptions: one between two identifiers at 3%, the rest 1-2%
    codes = [c for c in range(100) for _ in range(4)]
    data = {"member_id": [f"M{c:03d}" for c in codes],
            "finalmdmid": [str(5000 + c + (1000 if c in (10, 20, 30) and i % 4 == 0 else 0))
                           for i, c in enumerate(codes)]}
    for k, m in enumerate((7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43)):
        bad = {40 + 2 * k} if k % 2 else {40 + 2 * k, 41 + 2 * k}
        data[f"state{k}"] = [f"S{c % m}" + ("x" if c in bad and i % 4 == 0 else "") for i, c in enumerate(codes)]
    data["txn_no"] = [str(i) for i in range(len(codes))]
    tables.append(data)
    # copies: altmob equal to mobile where filled; altemail differs once in case;
    # padded copy; a copy of a copy; an integer column never compared to a date
    data = branches(n_codes=60, rows_per_code=10)
    data["mobile"] = [f"98{i:08d}" if i % 10 < 6 else None for i in range(600)]
    data["altmob"] = [m if i % 10 == 0 else None for i, m in enumerate(data["mobile"])]
    data["altmob"][10] = " " + data["altmob"][10] + "  "
    data["altmob2"] = [m if i % 20 == 0 else None for i, m in enumerate(data["altmob"])]
    data["email"] = [f"u{i}@x.com" for i in range(600)]
    data["altemail"] = [e if i % 3 == 0 else None for i, e in enumerate(data["email"])]
    data["altemail"][3] = "U3@x.com"
    data["count"] = [str(i % 9) for i in range(600)]
    data["day"] = [f"2024-01-0{1 + i % 9}" for i in range(600)]
    tables.append(data)
    # 1,000 emails on 5 rows each, 40 doctors sharing dummy@x.com with different PANs;
    # placeholders and repeated digits elsewhere, a dummy mobile in a copy
    data = {"email": [f"doc{d}@x.com" for d in range(1000) for _ in range(5)] + ["dummy@x.com"] * 40,
            "pan": [f"P{d:04d}" for d in range(1000) for _ in range(5)] + [f"Q{d:04d}" for d in range(40)],
            "doctor_no": [str(i) for i in range(5040)]}
    data["pan"][0], data["pan"][7] = " NA ", "9999999999"
    data["state"] = [f"S{i % 37}" if i % 13 else "TEST" for i in range(5040)]
    data["mobile"] = [f"98{i:08d}" if i % 10 < 6 else None for i in range(5040)]
    data["altmob"] = [m if i % 10 == 0 else None for i, m in enumerate(data["mobile"])]
    data["altmob"][20] = "0000000000"
    tables.append(data)
    # ID or identity -> geography: tendency; city -> state, ID -> speciality
    # and pan -> ID (possible duplicates) stay exceptions
    for a_name, b_name in (("doctor_id", "state"), ("panno", "state"), ("city", "state"), ("sol_id", "state"),
                           ("doctor_id", "speciality"), ("panno", "mdmid")):
        ids = [i for i in range(600) for _ in range(5)]
        b = [f"S{i % 10}" for i in ids]
        for row, i in enumerate(ids):
            if i % 50 == 0 and row % 5 == 1:
                b[row] = f"S{(i + 1) % 10}"
        tables.append({a_name: [f"A{i:05d}" for i in ids], b_name: b,
                       "visit_no": [str(r) for r in range(len(ids))]})
    for share in (2, 10):                      # district filled on 2 or 10 of 20 rows per code
        data = branches(rows_per_code=20)
        data["district"] = [f"D{int(c) % 10}" if i % 20 < share else None for i, c in enumerate(data["branch_code"])]
        tables.append(data)
    return [pl.DataFrame(t, schema={k: pl.String for k in t}) for t in tables]


@needs_node
def test_browser_relationships_match_python_on_edge_tables():
    payloads, expected = [], []
    for df in edge_relationship_tables():
        result = profiler.profile_dataframe(df)
        payloads.append(rel_payload(df, result))
        expected.append(result["relationships"])
    assert run_find_relationships_many(payloads) == expected
    assert any(r["rules"] for r in expected) and any(r["exceptions"] for r in expected)
    assert any(r["low_coverage"] for e in expected for r in e["rules"])
    assert any(e["exceptions_hidden"] for e in expected)
    assert [c["column"] for e in expected for c in e["copies"]] == ["altmob", "altmob2", "altmob"]
    assert any(e["placeholders_left_out"] for e in expected)
    assert [(t["determinant"], t["dependent"]) for e in expected for t in e["tendencies"]] \
        == [("doctor_id", "state"), ("panno", "state")]
    assert ("sol_id", "state") in [(x["determinant"], x["dependent"]) for e in expected for x in e["exceptions"]]


# ---------------------------------------------------------------------------
# CSV start: the browser skips the same empty lines before the header as the
# main app (Polars). DuckDB with header = true would take an empty first line
# as the header and read the real header as a data row.
# ---------------------------------------------------------------------------
@needs_node
@pytest.mark.parametrize("text, skipped", [
    ("id,city\n1,A\n", 0),
    ("\nid,city\n1,A\n", 1),
    ("\r\nid,city\r\n1,A\r\n", 1),
    ("\n\r\n\nid,city\n1,A\n", 3),
    ("   \nid,city\n1,A\n", 0),          # a line of spaces is not skipped
    ("\ncity\nChennai\n\"\"\n", 1),
])
def test_leading_empty_lines_are_skipped_like_the_main_app(text, skipped):
    assert run_js("return rules.leadingEmptyLines(input);", text) == skipped
    header = pl.read_csv(text.encode(), separator="\x1f", infer_schema=False).columns
    assert header == [text.splitlines()[skipped]]


# ---------------------------------------------------------------------------
# Large files in the browser (multi-pass): column groups and distinct counts
# are sized to a memory budget. Any plan gives the same counts; these check
# the plans stay inside the budget and cover every column once, in order.
# ---------------------------------------------------------------------------
@needs_node
@pytest.mark.parametrize("costs, budget, groups", [
    ([10, 20, 30], float("inf"), [[0, 1, 2]]),
    ([10, 20, 30], 30, [[0, 1], [2]]),
    ([10, 20, 30], 1000, [[0, 1, 2]]),
    ([50, 5, 5, 50], 40, [[0], [1, 2], [3]]),   # a column over budget goes alone
    ([], 100, []),
])
def test_column_groups_follow_the_memory_budget(costs, budget, groups):
    body = "return rules.planColumnGroups(input.costs, input.budget === null ? Infinity : input.budget);"
    assert run_js(body, {"costs": costs, "budget": None if budget == float("inf") else budget}) == groups


@needs_node
@pytest.mark.parametrize("rows, count, budget, plan", [
    (1000, 7, None, {"per": 7, "parts": 1}),          # no budget: all at once
    (0, 0, None, {"per": 1, "parts": 1}),
    (1000, 7, 48 * 1000 * 3, {"per": 3, "parts": 1}),  # three distinct counts fit at a time
    (1000, 2, 48 * 1000 * 10, {"per": 2, "parts": 1}),
    (1000, 5, 48 * 1000 // 4, {"per": 1, "parts": 4}),  # one count split in four by hash
    (1000, 5, 48 * 1000, {"per": 1, "parts": 1}),
])
def test_distinct_counts_follow_the_memory_budget(rows, count, budget, plan):
    body = "return rules.aggregatePlan(input.rows, input.count, 48, input.budget === null ? Infinity : input.budget);"
    assert run_js(body, {"rows": rows, "count": count, "budget": budget}) == plan


@needs_node
def test_drilldown_limits_match_python():
    from backend.app.core import drilldown

    got = run_js("return [rules.DRILL_VALUE_LIMIT, rules.DRILL_VALUE_MAX_CHARS, rules.DRILL_ROWS_LIMIT,"
                 " rules.DRILL_STORED_ITEMS];", None)
    assert got == [drilldown.DRILL_VALUE_LIMIT, drilldown.DRILL_VALUE_MAX_CHARS,
                   drilldown.ROWS_LIMIT, list(drilldown.STORED_ITEMS)]
    assert got[:3] == [20, 200, 1000]


def test_all_values_limits():
    got = run_js("return [rules.DRILL_VALUES_PAGE, rules.DRILL_VALUES_MAX, rules.DRILL_GROUP_TOP];", None)
    assert got == [100, 2_000_000, 5]
