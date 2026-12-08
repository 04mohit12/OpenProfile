"""The browser profiler's rules (frontend/static/lab/profile-rules.js) must give
the same answers as the main app (backend/app/core/profiler.py).

Each test runs the JavaScript with Node.js on the same inputs as the Python
function and compares the results. Skipped if Node.js is not installed.
"""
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
    "memrecno", "Vacci_Opti_id", "srcrecno", "employeeID", "product_id_2", "Id_number",
    "value_date", "txn_dt", "DOB", "BirthDate", "createdDate", "MDMRUNDATE", "update",
    "dates", "candidate", "dt", "date_of_birth", "Data", "", "   ", "__", "ÉcoleID",
    "zipcode", "Zip_Code", "PIN-CODE", "postal code", "Mobile", "phone_no", "Telephone",
    "contact-number", "EmailAddress", "e_mail", "email", "PhoneNoValidated",
    # one name per identifier hint, each matching that hint only
    "ref_identifier", "row_uuid", "CustomerIDs", "account_id_no", "record_id_ref",
    "employeeid_2", "productid_x",
    # record numbers, joined "...id" names, and words that only end in "id"
    "curentrecno", "memrecno", "srcrecno", "rec_no", "Batchid", "orderid", "groupid",
    "TxnId", "valid", "paid", "rapid", "covid", "recnote", "record_count", "hcpid",
    # code / number names
    "medicalRegcode", "AffiliationCode", "invoice_no", "AccountNumber", "policy_num",
    "member_nbr", "no_of_items", "unit_cost", "codename", "barcode",
    # flag names, and look-alikes that are not flags
    "Bpmflag", "KYCFlag", "active_flag", "nri_ind", "MinorIndicator", "consent_yn", "is_active",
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

    source = inspect.getsource(profiler.calculate_patterns)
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
