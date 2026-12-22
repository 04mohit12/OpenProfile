from __future__ import annotations

from datetime import date
from typing import Any

import itertools
from fractions import Fraction
import re

import polars as pl

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NAME_SEPARATORS = re.compile(r"[^A-Za-z0-9]+")
IDENTIFIER_NAME_HINTS = (
    "identifier",
    "uuid",
    "customerid",
    "accountid",
    "recordid",
    "employeeid",
    "productid",
)


# Words that, written together with "id" (batchid, orderid), name an
# identifier. A list rather than "anything ending in id", because valid,
# paid, rapid and covid also end in "id".
JOINED_ID_PREFIXES = frozenset({
    "batch", "order", "txn", "transaction", "session", "request", "client",
    "vendor", "item", "party", "cif", "member", "branch", "scheme", "loan",
    "card", "ref", "doc", "file", "job", "run", "event", "msg", "message",
    "row", "tenant", "org", "dept", "emp", "cust", "acct", "acc", "prod",
    "src", "source", "entity", "person", "contact", "address", "case",
    "ticket", "invoice", "payment", "policy", "claim", "lot", "store", "site",
    "device", "asset", "project", "task", "team", "role", "group", "user",
    "patient", "hcp", "student", "supplier", "partner", "lead", "campaign",
    "sku", "plan", "contract", "mdm", "golden", "master", "parent", "child",
    "mem",
})
# Record numbers (MDM style: memrecno, srcrecno) are identifiers too.
RECORD_NUMBER_SUFFIXES = ("recno", "recid")
# "ID number" written together (memidnum, cust_idno, Id_number): an ID when
# nothing comes before it, or one of the words above (so validno is not).
ID_NUMBER_SUFFIXES = ("idnumber", "idnum", "idnbr", "idno")


def name_tokens(column_name: str) -> list[str]:
    """Split a column name into lower-case words (snake, kebab, CamelCase)."""
    spaced = _CAMEL_BOUNDARY.sub(" ", column_name)
    return [t for t in _NAME_SEPARATORS.split(spaced.lower()) if t]


def is_identifier_name(column_name: str) -> bool:
    """Return True when a column name looks like an identifier.

    Names are split into words (snake_case, kebab-case, CamelCase), so a
    trailing word "id" matches, while words that merely end in "id"
    (for example amount_paid, is_paid, valid) do not.
    """
    tokens = name_tokens(column_name)

    if not tokens:
        return False

    if tokens[-1] == "id":
        return True

    last = tokens[-1]
    if last.endswith("id") and last[:-2] in JOINED_ID_PREFIXES:
        return True
    # MDM enterprise IDs: "finalmdmid", "srcmdmid", or "eid" as its own word.
    if last.endswith("mdmid") or last == "eid":
        return True

    compact = "".join(tokens)
    if compact.endswith(RECORD_NUMBER_SUFFIXES):
        return True

    for suffix in ID_NUMBER_SUFFIXES:
        if compact.endswith(suffix):
            prefix = compact[: -len(suffix)]
            if not prefix or prefix in JOINED_ID_PREFIXES:
                return True

    return any(hint in compact for hint in IDENTIFIER_NAME_HINTS)


# Columns named as codes or numbers (branch_code, invoice_no, AccountNumber)
# hold labels written with digits: a mean or outliers of them mean nothing.
CODE_NAME_WORDS = frozenset({"code", "no", "num", "number", "nbr"})


def is_code_name(column_name: str) -> bool:
    """True when the last word of the name says the values are codes/numbers."""
    tokens = name_tokens(column_name)
    return bool(tokens) and (tokens[-1] in CODE_NAME_WORDS or tokens[-1].endswith("code"))




# Registration, licence and other personal ID numbers, matched on whole words.
# The same list decides which values a saved profile leaves out
# (frontend/static/profile-store.js).
# Words that are the number by themselves: mrn, patient_mrn, mrn_no, mcino,
# driving_licence. Not when another word follows (mrn_flag, licence_expiry).
ID_NUMBER_WORDS = ("mrn", "mci", "nmc", "passport", "epic", "licence", "license",
                   "aadhaar", "aadhar", "adhaar", "adhar")
# Words that need a number word after them: reg_no, regno, registration_number,
# dl_no, voter_id; so region, reg_date and registration_date do not match.
ID_QUALIFIED_WORDS = ("reg", "regn", "registration", "dl", "lic", "voter")
ID_NUMBER_WORD_SUFFIXES = ("no", "num", "number", "nbr", "id")
ID_FLAG_PREFIXES = ("has", "is")   # has_mrn, is_licence: yes/no flags


def is_id_number_name(column_name: str) -> bool:
    """True for names of registration, licence and personal ID numbers."""
    tokens = name_tokens(column_name)
    if not tokens or tokens[0] in ID_FLAG_PREFIXES:
        return False
    joined = {w + s for w in ID_NUMBER_WORDS + ID_QUALIFIED_WORDS for s in ID_NUMBER_WORD_SUFFIXES}
    for i, token in enumerate(tokens):
        following = tokens[i + 1] if i + 1 < len(tokens) else None
        if token in joined:
            return True
        if token in ID_QUALIFIED_WORDS and following in ID_NUMBER_WORD_SUFFIXES:
            return True
        if token in ID_NUMBER_WORDS and (following is None or following in ID_NUMBER_WORD_SUFFIXES):
            return True
    return False


# Compared with the name in lower case, without spaces, "_" and "-".
PHONE_HINTS = ("phone", "mobile", "phonenumber", "telephone", "contactnumber")


def is_phone_name(column_name: str) -> bool:
    """True for names of phone-number columns, not for a date about a phone
    (phone_verified_date: 2024-01-05 would read as 8 digits)."""
    compact = column_name.lower().replace("_", "").replace(" ", "").replace("-", "")
    return any(hint in compact for hint in PHONE_HINTS) and not is_date_name(column_name)


# A text column is judged as numbers ("not a number", outliers, mean) only when
# at least this share of its real values (placeholders such as NA left out) are
# numbers. Half is not enough: registration numbers in mixed formats are often
# half digits only.
CLEAR_MAJORITY_SHARE = 0.8
# Enough to say what a column's values look like, not to call the rest wrong.
HALF_SHARE = 0.5


# Values commonly used to mean "no real value". Compared after trimming,
# case-insensitively. "0" is deliberately excluded: it is a valid number.
PLACEHOLDER_VALUES = frozenset({
    "NA", "N/A", "N.A.", "N.A", "#N/A", "NULL", "NONE", "NIL", "NAN",
    "-", "--", ".", "?", "XXX", "XXXX", "TBD", "TBA", "UNKNOWN",
    "NOT AVAILABLE", "NOT APPLICABLE", "DUMMY",
    # An empty date as some databases write it: no such day exists.
    "0000-00-00", "00-00-0000", "0000/00/00", "00/00/0000", "0000-00-00 00:00:00",
})


def without_placeholders(usable: pl.Series) -> pl.Series:
    """The real values among trimmed, non-blank ones."""
    return usable.filter(~usable.str.to_uppercase().is_in(sorted(PLACEHOLDER_VALUES)))


# Character-content checks (case, digits, special characters) are only
# meaningful for text-like columns. Signs, decimal points and date
# separators would otherwise be reported as special characters.
CHARACTER_CHECK_TYPES = frozenset({
    "String", "Identifier", "Postal Code", "Phone Number", "Code",
})


# Formats tried in order. Day-first is tried before month-first.
# Two-digit years (%y) follow Oracle's RR rule (see expand_two_digit_years) and
# come after every four-digit form. DD.MM.YY is left out on purpose: it looks
# exactly like a version number (1.10.12).
DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%m-%d-%Y",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%Y/%m/%d",
    "%d.%m.%Y",
    "%d-%b-%Y",      # 15-AUG-2022 (Oracle / Finacle style)
    "%d-%b-%y",      # 15-AUG-22 (Oracle DD-MON-RR)
    "%d-%m-%y",
    "%d/%m/%y",
    "%m/%d/%y",
)

DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S%.f",
    "%Y-%m-%dT%H:%M:%S%.f",
    "%Y-%m-%d %H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%m/%d/%Y %H:%M",    # 3/30/2022 18:28 (Excel's default export)
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%y %H:%M:%S",
    "%d/%m/%y %H:%M",
    "%m/%d/%y %H:%M",
)

# Compact dates (20211225) look exactly like numbers, so they are only
# considered when the column name says it holds dates.
COMPACT_DATE_FORMAT = "%Y%m%d"
DATE_NAME_TOKENS = frozenset({"date", "dt", "dob"})

# When every value parses both ways, day and month cannot be told apart.
AMBIGUOUS_DATE_ALTERNATIVES = {
    "%d-%m-%Y": "%m-%d-%Y",
    "%d/%m/%Y": "%m/%d/%Y",
    "%d.%m.%Y": "%m.%d.%Y",
    "%d-%m-%Y %H:%M:%S": "%m-%d-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S": "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M": "%m/%d/%Y %H:%M",
    "%d-%m-%y": "%m-%d-%y",
    "%d/%m/%y": "%m/%d/%y",
    "%d/%m/%y %H:%M": "%m/%d/%y %H:%M",
}

# Oracle's RR rule for two-digit years: 00-49 -> 2000-2049, 50-99 -> 1950-1999.
# It is the rule the source systems (Oracle, Finacle DD-MON-RR) apply
# themselves. Polars' own %y differs (50-69 -> 2050-2069), so years are
# expanded to four digits here and then parsed with %Y.
TWO_DIGIT_YEAR_PIVOT = 50

# Order matters: "%.f" must be replaced before "%S" and friends.
FORMAT_LABELS = {
    "%.f": ".FFF",
    "%Y": "YYYY", "%y": "YY", "%m": "MM", "%d": "DD", "%b": "MON",
    "%H": "HH", "%M": "MI", "%S": "SS",
}

# Dates commonly used as "unknown" or "no end date" markers.
DUMMY_DATES = (date(1900, 1, 1), date(9999, 12, 31))


def describe_date_format(date_format: str) -> str:
    """Turn a strftime format into a readable mask such as DD/MM/YYYY."""
    label = date_format
    for token, text in FORMAT_LABELS.items():
        label = label.replace(token, text)
    return label


# Regex pieces describing what each format token must look like. Parsing
# alone is too lenient: "%Y" happily reads "22" as the year 22.
_FORMAT_SHAPES = {
    "%.f": r"(\.[0-9]+)?",
    "%Y": r"[0-9]{4}",
    "%y": r"[0-9]{2}",
    "%m": r"[0-9]{1,2}",
    "%d": r"[0-9]{1,2}",
    "%b": r"[A-Za-z]{3}",
    "%H": r"[0-9]{1,2}",
    "%M": r"[0-9]{2}",
    "%S": r"[0-9]{2}",
}


def format_shape_regex(temporal_format: str) -> str:
    """Regex a value must match before it is parsed with temporal_format."""
    pattern, index = "", 0
    while index < len(temporal_format):
        for token, shape in _FORMAT_SHAPES.items():
            if temporal_format.startswith(token, index):
                pattern += shape
                index += len(token)
                break
        else:
            pattern += re.escape(temporal_format[index])
            index += 1
    return f"^{pattern}$"


def expand_two_digit_years(values: pl.Series, temporal_format: str) -> tuple[pl.Series, str]:
    """Rewrite two-digit years as four digits (RR rule); return values and a %Y format."""
    if "%y" not in temporal_format:
        return values, temporal_format
    before, after = temporal_format.split("%y", 1)
    pre, post = format_shape_regex(before)[1:-1], format_shape_regex(after)[1:-1]
    expanded = values
    for first_digit, century in (("[0-4]", "20"), ("[5-9]", "19")):
        expanded = expanded.str.replace(
            rf"^(?P<pre>{pre})(?P<yy>{first_digit}[0-9])(?P<post>{post})$",
            f"${{pre}}{century}${{yy}}${{post}}",
        )
    return expanded, temporal_format.replace("%y", "%Y")


def parse_temporal(values: pl.Series, temporal_format: str, as_datetime: bool) -> pl.Series:
    """Parse with the format (two-digit years by the RR rule); null where it does not fit."""
    expanded, full_format = expand_two_digit_years(values, temporal_format)
    parser = expanded.str.to_datetime if as_datetime else expanded.str.to_date
    return parser(format=full_format, strict=False)


def _parses_all(usable: pl.Series, temporal_format: str, as_datetime: bool) -> bool:
    if not usable.str.contains(format_shape_regex(temporal_format)).all():
        return False
    return bool(parse_temporal(usable, temporal_format, as_datetime).is_not_null().all())


def is_date_name(column_name: str) -> bool:
    """True when a column name says it holds dates (value_date, txn_dt, DOB)."""
    spaced = _CAMEL_BOUNDARY.sub(" ", column_name)
    tokens = [t for t in _NAME_SEPARATORS.split(spaced.lower()) if t]
    return bool(tokens) and (
        any(token in DATE_NAME_TOKENS for token in tokens)
        or "".join(tokens).endswith("date")
    )


def detect_temporal_format(
    usable: pl.Series,
    column_name: str = "",
) -> tuple[str, str] | None:
    """Return ("Date" | "Datetime", format) when every value parses."""

    if (
        is_date_name(column_name)
        and usable.str.contains(r"^[0-9]{8}$").all()
        and _parses_all(usable, COMPACT_DATE_FORMAT, False)
    ):
        return "Date", COMPACT_DATE_FORMAT

    for date_format in DATE_FORMATS:
        if _parses_all(usable, date_format, False):
            return "Date", date_format

    for datetime_format in DATETIME_FORMATS:
        if _parses_all(usable, datetime_format, True):
            return "Datetime", datetime_format

    return None


def _parse_mask(usable: pl.Series, temporal_format: str, as_datetime: bool) -> pl.Series:
    """True for each value that has the format's shape and is a real date/time."""
    shaped = usable.str.contains(format_shape_regex(temporal_format))
    return shaped & parse_temporal(usable, temporal_format, as_datetime).is_not_null()


def date_min_share(column_name: str) -> float:
    """The share of dates from which the other values are "not a date": half when
    the name says dates too, else a clear majority (remarks often hold a date)."""
    return HALF_SHARE if is_date_name(column_name) else CLEAR_MAJORITY_SHARE


def calculate_date_format_mix(usable: pl.Series, column_name: str = "") -> tuple[list[dict[str, Any]], int | None] | None:
    """Per-format counts for a text column whose values are mostly dates.

    Each value takes the first format it fits, in the order used for type
    detection (so day-first wins over month-first). Returns None when fewer
    than half the values read as a date. The second result is the number of
    other values, None when the column is not clearly dates (date_min_share).
    Placeholders are neither: they are left out of the shares and the counts.
    Each distinct value is checked once and weighted by how often it occurs.
    """
    usable = without_placeholders(usable)
    total = len(usable)
    if total == 0:
        return None
    # Every date format starts with a digit: if fewer than half the values
    # do, the column cannot be mostly dates (and names/addresses skip the work).
    if int(usable.str.contains(r"^[0-9]").sum() or 0) / total < HALF_SHARE:
        return None

    distinct = usable.rename("value").value_counts()
    values, weights = distinct["value"], distinct["count"]

    candidates: list[tuple[str, bool]] = []
    if is_date_name(column_name):
        candidates.append((COMPACT_DATE_FORMAT, False))
    candidates += [(f, False) for f in DATE_FORMATS] + [(f, True) for f in DATETIME_FORMATS]

    remaining = pl.Series([True] * len(values))
    counts: list[dict[str, Any]] = []
    for temporal_format, as_datetime in candidates:
        mask = _parse_mask(values, temporal_format, as_datetime)
        if temporal_format == COMPACT_DATE_FORMAT:
            mask = mask & values.str.contains(r"^[0-9]{8}$")
        taken = mask & remaining
        count = int(weights.filter(taken).sum() or 0)
        if count:
            counts.append({"format": describe_date_format(temporal_format), "count": count})
            remaining = remaining & ~taken

    unparsed = int(weights.filter(remaining).sum() or 0)
    share = (total - unparsed) / total
    if share < HALF_SHARE:
        return None
    counts.sort(key=lambda item: (-item["count"], item["format"]))
    return counts, unparsed if share >= date_min_share(column_name) else None


def calculate_date_statistics(
    values: pl.Series | None,
    inferred_type: str,
    today: date | None = None,
    column_name: str = "",
) -> dict[str, Any]:
    """Range, future dates and dummy dates for date-like columns."""

    result: dict[str, Any] = {
        "date_format": None,
        "date_format_ambiguous": None,
        "date_min": None,
        "date_max": None,
        "future_date_count": None,
        "dummy_date_count": None,
        "date_format_mix": [],
        "unparsed_date_count": None,
        "century_assumed": None,
        "year_distribution": [],
    }

    if values is not None and inferred_type == "String":
        # A text column can still be mostly dates written several ways.
        non_null = values.drop_nulls().str.strip_chars()
        mix = calculate_date_format_mix(non_null.filter(non_null != ""), column_name)
        if mix is not None:
            result["date_format_mix"], result["unparsed_date_count"] = mix
        return result

    if values is None or inferred_type not in ("Date", "Datetime"):
        return result

    non_null = values.drop_nulls().str.strip_chars()
    usable = non_null.filter(non_null != "")
    detected = detect_temporal_format(usable, column_name)

    if detected is None:
        return result

    kind, temporal_format = detected
    today = today or date.today()

    parsed = parse_temporal(usable, temporal_format, kind == "Datetime")
    days = parsed if kind == "Date" else parsed.dt.date()

    alternative = AMBIGUOUS_DATE_ALTERNATIVES.get(temporal_format)
    ambiguous = False
    if alternative:
        ambiguous = _parses_all(usable, alternative, kind == "Datetime")

    dummy_mask = (days.dt.year() < 1900) | days.is_in(list(DUMMY_DATES))

    # Formatted by Polars, not Python: Python dates cannot hold year 0, and a
    # value such as 0000-01-01 would otherwise crash the whole profile.
    # Fixed-width text sorts in date order, so min/max of the text is exact.
    text_format = "%Y-%m-%d" if kind == "Date" else "%Y-%m-%d %H:%M:%S"
    as_text = parsed.dt.strftime(text_format)

    result.update({
        "date_format": describe_date_format(temporal_format),
        "century_assumed": "%y" in temporal_format,
        # Rows per year, oldest first, from the parsed dates (so a leap second
        # at 31 Dec 23:59:60 counts in the next year, as the date itself does).
        "year_distribution": [
            {"year": int(row["year"]), "count": int(row["count"])}
            for row in days.dt.year().rename("year").value_counts().sort("year").to_dicts()
        ],
        "date_format_ambiguous": ambiguous,
        "date_min": as_text.min(),
        "date_max": as_text.max(),
        "future_date_count": int((days > today).sum() or 0),
        "dummy_date_count": int(dummy_mask.sum() or 0),
    })

    return result


# Columns with at most this many distinct values list every value;
# others list their most frequent values only.
LOW_CARDINALITY_LIMIT = 20
TOP_VALUE_LIMIT = 10


PUNCTUATION_VARIANT_GROUP_LIMIT = 5
PUNCTUATION_VARIANT_VALUE_LIMIT = 5


def calculate_distinct_variants(
    values: pl.Series | None,
    check_punctuation: bool = True,
) -> dict[str, Any]:
    """Distinct counts of non-blank text after trimming and ignoring case.

    Punctuation variants are values that become the same once case,
    punctuation, symbols and spaces are ignored (DR. / DR, S/O / SO).
    Values with nothing left (-, ., --) are left to the placeholder check.
    check_punctuation=False for numbers and dates, where 1.25 and 12.5 would
    otherwise look like variants of each other.
    """

    if values is None or values.dtype != pl.String:
        return {
            "trimmed_distinct_count": 0,
            "case_insensitive_distinct_count": 0,
            "whitespace_variant_count": 0,
            "case_variant_count": 0,
            "punctuation_variant_count": 0,
            "punctuation_variant_groups": [],
        }

    non_null = values.drop_nulls()
    usable = non_null.filter(non_null.str.strip_chars() != "")
    stripped = usable.str.strip_chars()

    raw_distinct = usable.n_unique()
    trimmed_distinct = stripped.n_unique()
    lowered = stripped.str.to_lowercase()
    case_insensitive_distinct = lowered.n_unique()

    keyed = pl.DataFrame({
        "value": stripped,
        "lowered": lowered,
        "key": lowered.str.replace_all(r"[^\p{L}\p{M}\p{N}]", ""),
    }).filter(pl.col("key") != "")
    punctuation_variant_count = (
        keyed["lowered"].n_unique() - keyed["key"].n_unique() if check_punctuation else 0
    )

    groups: list[dict[str, Any]] = []
    if punctuation_variant_count:
        per_key = (
            keyed.group_by("key")
            .agg(pl.len().alias("count"), pl.col("lowered").n_unique().alias("forms"))
            .filter(pl.col("forms") > 1)
            .sort(["count", "key"], descending=[True, False])
            .head(PUNCTUATION_VARIANT_GROUP_LIMIT)
        )
        for group in per_key.to_dicts():
            counts = (
                keyed.filter(pl.col("key") == group["key"])["value"].value_counts()
                .sort(["count", "value"], descending=[True, False])
                .head(PUNCTUATION_VARIANT_VALUE_LIMIT)
            )
            groups.append({
                "count": int(group["count"]),
                "values": [{"value": row["value"], "count": int(row["count"])} for row in counts.to_dicts()],
            })

    return {
        "trimmed_distinct_count": trimmed_distinct,
        "case_insensitive_distinct_count": case_insensitive_distinct,
        # Distinct values that become identical once spaces are trimmed.
        "whitespace_variant_count": raw_distinct - trimmed_distinct,
        # Distinct trimmed values that become identical ignoring case.
        "case_variant_count": trimmed_distinct - case_insensitive_distinct,
        # Distinct values (ignoring case) that become identical ignoring
        # punctuation, symbols and spaces too.
        "punctuation_variant_count": punctuation_variant_count,
        "punctuation_variant_groups": groups,
    }


TOP_PATTERN_LIMIT = 10
# A column has a main format when its most common mask covers at least this
# share (percent) of the non-blank values, but not all of them.
MAIN_PATTERN_SHARE = 80


def _ranked_counts(series: pl.Series, key: str, total: int, limit: int) -> list[dict[str, Any]]:
    """Most frequent values first; ties broken by value for stable output."""
    counts = (
        series.rename(key)
        .value_counts()
        .sort(["count", key], descending=[True, False])
        .head(limit)
    )
    return [
        {
            key: row[key],
            "count": int(row["count"]),
            "percentage": round(int(row["count"]) / total * 100, 2),
        }
        for row in counts.to_dicts()
    ]


def main_pattern(
    top_patterns: list[dict[str, Any]], total: int, distinct_pattern_count: int
) -> dict[str, Any] | None:
    """The main format and how many values do not match it, or None.

    Derived from fields calculate_patterns already has: the most common mask,
    the number of non-blank values and the number of distinct masks.
    """

    if not top_patterns or not total:
        return None
    top = top_patterns[0]
    count = int(top["count"])
    if count >= total or count * 100 < MAIN_PATTERN_SHARE * total:
        return None
    return {
        "pattern": top["pattern"],
        "percentage": top["percentage"],
        "other_count": total - count,
        "other_patterns": distinct_pattern_count - 1,
    }


def mask_expr(trimmed: pl.Expr) -> pl.Expr:
    """The format of a value: upper-case A, lower-case a, digits 9."""
    return (
        trimmed.str.replace_all(r"\p{N}", "9")
        .str.replace_all(r"\p{M}", "")
        .str.replace_all(r"\p{Lu}", "A")
        .str.replace_all(r"\p{Ll}", "a")
        # Letters from scripts without case (e.g. Devanagari, Tamil).
        .str.replace_all(r"[^\P{L}Aa]", "A")
    )


def calculate_patterns(values: pl.Series | None) -> dict[str, Any]:
    """Character types, length distribution and format masks.

    Masks replace upper-case letters with A, lower-case letters with a and
    digits with 9, so a PAN such as AAZCS5796D becomes AAAAA9999A.
    """

    result: dict[str, Any] = {
        "character_class_counts": None,
        "length_distribution": [],
        "distinct_length_count": 0,
        "top_patterns": [],
        "distinct_pattern_count": 0,
        "main_pattern": None,
    }

    if values is None or values.dtype != pl.String:
        return result

    non_null = values.drop_nulls()
    usable = non_null.filter(non_null.str.strip_chars() != "")

    if len(usable) == 0:
        return result

    stripped = usable.str.strip_chars()
    total = len(usable)

    numeric = stripped.str.contains(r"^[0-9]+$")
    # \p{M} covers combining marks such as Devanagari and Tamil vowel signs.
    alphabetic = stripped.str.contains(r"^[\p{L}\p{M} ]+$")
    alphanumeric = (
        stripped.str.contains(r"^[\p{L}\p{M}\p{N} ]+$")
        & stripped.str.contains(r"\p{L}")
        & stripped.str.contains(r"\p{N}")
    )

    def count(mask: pl.Series) -> int:
        return int(mask.sum() or 0)

    classified = count(numeric) + count(alphabetic) + count(alphanumeric)

    masks = stripped.to_frame("v").select(mask_expr(pl.col("v")))["v"]
    lengths = usable.str.len_chars()

    result.update({
        "character_class_counts": {
            "numeric": count(numeric),
            "alphabetic": count(alphabetic),
            "alphanumeric": count(alphanumeric),
            "other": total - classified,
        },
        "length_distribution": _ranked_counts(lengths, "length", total, TOP_PATTERN_LIMIT),
        "distinct_length_count": lengths.n_unique(),
        "top_patterns": _ranked_counts(masks, "pattern", total, TOP_PATTERN_LIMIT),
        "distinct_pattern_count": masks.n_unique(),
    })
    result["main_pattern"] = main_pattern(
        result["top_patterns"], total, result["distinct_pattern_count"]
    )

    return result


def calculate_text_quality(
    values: pl.Series | None,
    inferred_type: str,
    skip_special_characters: bool = False,
    skip_character_checks: bool = False,
) -> dict[str, Any]:
    """Count formatting issues in non-null, non-blank text values.

    skip_special_characters: the column's format legitimately uses symbols
    (email "@" and ".", phone "+" and "-").
    skip_character_checks: the column is mostly numeric, so signs and
    decimal points are expected and letter case is meaningless.
    """

    result: dict[str, Any] = {
        "text_checked_count": 0,
        "leading_trailing_space_count": 0,
        "double_space_count": 0,
        "non_ascii_count": 0,
        "placeholder_count": 0,
        "placeholder_values": [],
        "special_character_count": None,
        "contains_digit_count": None,
        "uppercase_count": None,
        "lowercase_count": None,
        "mixed_case_count": None,
    }

    if values is None or values.dtype != pl.String:
        return result

    non_null = values.drop_nulls()
    usable = non_null.filter(non_null.str.strip_chars() != "")

    if len(usable) == 0:
        return result

    def count(mask: pl.Series) -> int:
        return int(mask.sum() or 0)

    stripped = usable.str.strip_chars()
    upper_stripped = stripped.str.to_uppercase()
    placeholder_mask = upper_stripped.is_in(sorted(PLACEHOLDER_VALUES))

    placeholder_values: list[dict[str, Any]] = []
    if placeholder_mask.any():
        counts = (
            stripped.filter(placeholder_mask).rename("value").value_counts()
            .sort(["count", "value"], descending=[True, False])
        )
        placeholder_values = [
            {"value": str(row["value"]), "count": int(row["count"])}
            for row in counts.to_dicts()
        ]

    result.update({
        "text_checked_count": len(usable),
        "leading_trailing_space_count": count(usable != stripped),
        "double_space_count": count(stripped.str.contains(r"\s{2,}")),
        "non_ascii_count": count(usable.str.contains(r"[^\x00-\x7F]")),
        "placeholder_count": count(placeholder_mask),
        "placeholder_values": placeholder_values,
    })

    if inferred_type in CHARACTER_CHECK_TYPES and not skip_character_checks:
        has_upper = stripped.str.contains(r"\p{Lu}")
        has_lower = stripped.str.contains(r"\p{Ll}")

        result.update({
            "special_character_count": None if skip_special_characters else count(
                stripped.str.contains(r"[^\p{L}\p{M}\p{N}\s]")
            ),
            "contains_digit_count": count(stripped.str.contains(r"[0-9]")),
            "uppercase_count": count(has_upper & ~has_lower),
            "lowercase_count": count(has_lower & ~has_upper),
            "mixed_case_count": count(has_upper & has_lower),
        })

    return result


def calculate_numeric_statistics(
    values: pl.Series,
    inferred_type: str,
    column_name: str = "",
) -> dict[str, Any]:
    """Calculate numeric statistics only for numeric-like columns."""

    result = {
        "numeric_min": None,
        "numeric_max": None,
        "numeric_mean": None,
        "numeric_median": None,
        "numeric_stddev": None,
        "numeric_invalid_count": None,
        "numeric_q1": None,
        "numeric_q3": None,
        "numeric_iqr": None,
        "numeric_outlier_count": None,
        # Not part of the profile: at least half the values are numbers, so
        # signs and decimal points are not special characters.
        "half_numbers": False,
    }

    excluded_types = {
        "Code",
        "Identifier",
        "Postal Code",
        "Phone Number",
        "Date",
        "Datetime",
        "Boolean",
        "Empty",
    }

    if inferred_type in excluded_types or is_code_name(column_name):
        return result

    non_null = values.drop_nulls().str.strip_chars()
    usable = non_null.filter(non_null != "")

    # A placeholder is a missing value: it says nothing about the type, and is
    # reported as a placeholder, not also as "not a number".
    usable = without_placeholders(usable)

    if len(usable) == 0:
        return result

    numeric = usable.cast(pl.Float64, strict=False)
    # "inf", "-inf" and "nan" parse as floats but are not usable numbers;
    # count them as invalid so statistics stay finite and JSON-safe.
    valid_numeric = numeric.filter(numeric.is_finite())

    valid_count = len(valid_numeric)
    invalid_count = len(usable) - valid_count

    # Only a column that is clearly numbers has "not a number" values: an
    # amount with a few text values, not text that is often digits.
    share = valid_count / len(usable)
    result["half_numbers"] = share >= HALF_SHARE
    if share < CLEAR_MAJORITY_SHARE:
        return result

    result["numeric_invalid_count"] = invalid_count

    q1 = float(valid_numeric.quantile(0.25, interpolation="linear"))
    q3 = float(valid_numeric.quantile(0.75, interpolation="linear"))
    iqr = q3 - q1

    lower_bound = q1 - (1.5 * iqr)
    upper_bound = q3 + (1.5 * iqr)

    outlier_count = int(
        (
            (valid_numeric < lower_bound)
            | (valid_numeric > upper_bound)
        ).sum()
    )

    result.update({
        "numeric_min": float(valid_numeric.min()),
        "numeric_max": float(valid_numeric.max()),
        "numeric_mean": round(float(valid_numeric.mean()), 4),
        "numeric_median": round(float(valid_numeric.median()), 4),
        "numeric_stddev": (
            round(float(valid_numeric.std()), 4)
            if valid_count > 1
            else 0.0
        ),
        "numeric_q1": round(q1, 4),
        "numeric_q3": round(q3, 4),
        "numeric_iqr": round(iqr, 4),
        "numeric_outlier_count": outlier_count,
    })

    return result






def infer_string_type(
    values: pl.Series,
    column_name: str = "",
) -> str:
    """Infer a likely type using column names and value patterns."""

    cleaned = values.str.strip_chars()
    usable = cleaned.filter(cleaned != "")

    if len(usable) == 0:
        return "Empty"

    name = (
        column_name.lower()
        .replace("_", "")
        .replace(" ", "")
        .replace("-", "")
    )

    # Postal-code detection
    postal_hints = (
        "zipcode",
        "postalcode",
        "postcode",
        "pincode",
    )

    if any(hint in name for hint in postal_hints):
        if usable.str.contains(r"^[0-9]{3,12}$").all():
            return "Postal Code"

    # Phone-number detection
    if is_phone_name(column_name):
        normalized = usable.str.replace_all(r"[\s().-]", "")
        valid_phone_mask = normalized.str.contains(
            r"^\+?[0-9]{7,15}$"
        )
        valid_phone_count = int(valid_phone_mask.sum() or 0)

        # Recognize phone columns even when some values are invalid.
        # Invalid values are reported separately by format validation.
        if valid_phone_count / len(usable) >= HALF_SHARE:
            return "Phone Number"

    # Identifier detection
    if is_identifier_name(column_name):
        return "Identifier"

    # Boolean detection
    lowered = usable.str.to_lowercase()

    if lowered.is_in(["true", "false", "yes", "no"]).all():
        return "Boolean"

    # Compact dates (20211225) in a date-named column, before numbers.
    detected_compact = detect_temporal_format(usable, column_name)
    if detected_compact is not None and detected_compact[1] == COMPACT_DATE_FORMAT:
        return "Date"

    # Registration and licence numbers are text that identifies, whatever
    # their format. The values can overrule the name: words ("Commercial" in a
    # licence column) and dates (passport_no_expiry) are not numbers.
    if (
        is_id_number_name(column_name)
        and int(usable.str.contains("[0-9]").sum() or 0) / len(usable) >= HALF_SHARE
    ):
        detected = detect_temporal_format(usable)
        return detected[0] if detected is not None else "Identifier"

    # Code detection: numbers never start with a zero followed by another
    # digit, so values such as 00123 or 002901591 are codes (account
    # numbers, branch codes), not quantities. "0" and "0.5" are numbers.
    stripped_usable = usable.str.strip_chars()
    if (
        stripped_usable.str.contains(r"^-?[0-9]+$").all()
        and stripped_usable.str.contains(r"^-?0[0-9]").any()
    ):
        return "Code"

    # Integer detection
    integers = usable.cast(pl.Int64, strict=False)

    if integers.is_not_null().all():
        return "Integer"

    # Decimal detection ("inf" and "nan" are not decimals)
    decimals = usable.cast(pl.Float64, strict=False)

    if decimals.is_finite().fill_null(False).all():
        return "Decimal"

    # Date and datetime detection
    detected = detect_temporal_format(usable)
    if detected is not None:
        return detected[0]

    return "String"



def validate_column(
    values: pl.Series,
    column_name: str,
) -> dict[str, Any]:
    """Validate email or phone formats for recognized columns."""
    name = (
        column_name.lower()
        .replace("_", "")
        .replace(" ", "")
        .replace("-", "")
    )

    email_hints = ("email", "emailaddress")

    if any(hint in name for hint in email_hints):
        validation_type = "Email"
    elif is_phone_name(column_name):
        validation_type = "Phone Number"
    else:
        return {
            "validation_type": None,
            "valid_count": None,
            "invalid_count": None,
            "validity_percentage": None,
        }

    # Exclude null and blank values from format validation.
    non_null = values.drop_nulls().str.strip_chars()
    usable = non_null.filter(non_null != "")

    # The name alone is not enough: MobileValidated or EconsentEmail hold
    # Yes/No or status words. Validate only when at least half the values
    # look like what the name says (an "@", or at least 7 digits). In an
    # identifier (mobile_device_id) digits are not enough: half must be phone
    # numbers.
    if validation_type == "Email":
        looks_right = usable.str.contains("@", literal=True)
    elif is_identifier_name(column_name):
        looks_right = usable.str.replace_all(r"[\s().-]", "").str.contains(r"^\+?[0-9]{7,15}$")
    else:
        looks_right = usable.str.count_matches(r"[0-9]") >= 7
    if len(usable) == 0 or int(looks_right.sum() or 0) / len(usable) < HALF_SHARE:
        return {
            "validation_type": None,
            "valid_count": None,
            "invalid_count": None,
            "validity_percentage": None,
        }

    if validation_type == "Email":
        pattern = (
            r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
            r"@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$"
        )
        valid_mask = usable.str.contains(pattern)
    else:
        # Allow common formatting characters in phone numbers.
        normalized = usable.str.replace_all(r"[\s().-]", "")
        valid_mask = normalized.str.contains(r"^\+?[0-9]{7,15}$")

    valid_count = int(valid_mask.sum() or 0)
    checked_count = len(usable)
    invalid_count = checked_count - valid_count

    return {
        "validation_type": validation_type,
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "validity_percentage": round(
            valid_count / checked_count * 100, 2
        ) if checked_count else 0.0,
    }




# Two-value flag columns: the pairs recognised (compared trimmed, upper-cased),
# in order of preference when two pairs cover the same number of rows.
FLAG_PAIRS = (("Y", "N"), ("YES", "NO"), ("TRUE", "FALSE"), ("T", "F"), ("1", "0"))
FLAG_NAME_LAST_WORDS = frozenset({"ind", "indicator", "yn"})
FLAG_NAME_FIRST_WORDS = frozenset({"is", "has"})
FLAG_VALUE_SHARE = 0.9          # without a flag-like name, this share must be one pair
FLAG_MAX_DISTINCT = 10          # ... and there must be at most this many distinct values
FLAG_OTHER_VALUE_LIMIT = 10


def is_flag_name(column_name: str) -> bool:
    """Bpmflag, KYCFlag, nri_ind, MinorIndicator, consent_yn, is_active, has_kyc."""
    tokens = name_tokens(column_name)
    return bool(tokens) and (
        tokens[-1].endswith("flag")
        or tokens[-1] in FLAG_NAME_LAST_WORDS
        or (len(tokens) > 1 and tokens[0] in FLAG_NAME_FIRST_WORDS)
    )


def calculate_flag_check(values: pl.Series | None, column_name: str = "") -> dict[str, Any]:
    """For flag columns, the expected pair and the values outside it."""
    result: dict[str, Any] = {"flag_pair": None, "flag_other_count": None, "flag_other_values": []}
    if values is None or values.dtype != pl.String:
        return result
    trimmed = values.drop_nulls().str.strip_chars()
    usable = trimmed.filter(trimmed != "")
    if len(usable) == 0:
        return result

    upper = usable.str.to_uppercase()
    coverage = [int(upper.is_in(list(pair)).sum() or 0) for pair in FLAG_PAIRS]
    best = max(range(len(FLAG_PAIRS)), key=lambda i: (coverage[i], -i))
    if coverage[best] == 0:
        return result
    pair = FLAG_PAIRS[best]
    by_values = (
        coverage[best] / len(usable) >= FLAG_VALUE_SHARE
        and upper.n_unique() <= FLAG_MAX_DISTINCT
        # A column of only "1" is a constant code: digits need both 1 and 0.
        and (not pair[0].isdigit() or bool(upper.is_in([pair[0]]).any() and upper.is_in([pair[1]]).any()))
        # 0, 1, 2, 3 is a count (children), not a flag with odd values.
        and not (pair[0].isdigit() and upper.filter(~upper.is_in(list(pair))).str.contains(r"^[+-]?[0-9]+(\.[0-9]+)?$").any())
    )
    # A flag-like name still needs half its values to be the pair: risk_flag
    # may hold High / Medium / Low.
    by_name = is_flag_name(column_name) and coverage[best] / len(usable) >= HALF_SHARE
    if not (by_name or by_values):
        return result

    others = usable.filter(~upper.is_in(list(FLAG_PAIRS[best])))
    counts = (
        others.rename("value").value_counts()
        .sort(["count", "value"], descending=[True, False])
        .head(FLAG_OTHER_VALUE_LIMIT)
    )
    result.update({
        "flag_pair": "/".join(FLAG_PAIRS[best]),
        "flag_other_count": len(others),
        "flag_other_values": [{"value": r["value"], "count": int(r["count"])} for r in counts.to_dicts()],
    })
    return result


# Cleaned lengths are for sizing text fields in the target system, so dates
# and numbers (fixed-size types there) get none.
NON_TEXT_TYPES = frozenset({"Date", "Datetime", "Integer", "Decimal"})

# Hidden characters reported on their own: Excel's TRIM (and the cleaned
# lengths) leave them in place, and they look like spaces on screen.
LINE_BREAK_PATTERN = "[\n\r\u2028\u2029]"
NON_BREAKING_SPACE_PATTERN = "[\u00a0\u2007\u202f]"
ZERO_WIDTH_PATTERN = "[\u200b\u200c\u200d\u2060\ufeff]"


def round_half_away_from_zero(numerator: int, denominator: int, digits: int = 2) -> float:
    """numerator / denominator rounded like Excel's ROUND, computed exactly."""
    scale = 10 ** digits
    scaled = abs(numerator) * scale * 2 + denominator
    quotient = scaled // (2 * denominator)
    sign = -1 if (numerator < 0) != (denominator < 0) else 1
    return sign * quotient / scale


def calculate_cleaned_lengths(values: pl.Series | None, inferred_type: str) -> dict[str, Any]:
    """Min/max/average length after Excel's TRIM, for text-stored columns.

    TRIM removes leading/trailing ordinary spaces and collapses runs of them
    to one; tabs, line breaks and non-breaking spaces are left in place.
    Values empty after cleaning are not counted.
    """
    result: dict[str, Any] = {
        "cleaned_min_length": None,
        "cleaned_max_length": None,
        "cleaned_avg_length": None,
        "line_break_count": 0,
        "non_breaking_space_count": 0,
        "zero_width_count": 0,
    }
    if values is None or values.dtype != pl.String:
        return result

    non_null = values.drop_nulls()
    result.update({
        "line_break_count": int(non_null.str.contains(LINE_BREAK_PATTERN).sum() or 0),
        "non_breaking_space_count": int(non_null.str.contains(NON_BREAKING_SPACE_PATTERN).sum() or 0),
        "zero_width_count": int(non_null.str.contains(ZERO_WIDTH_PATTERN).sum() or 0),
    })
    if inferred_type in NON_TEXT_TYPES:
        return result

    cleaned = non_null.str.strip_chars(" ").str.replace_all(" {2,}", " ")
    lengths = cleaned.filter(cleaned != "").str.len_chars()
    if len(lengths):
        result.update({
            "cleaned_min_length": int(lengths.min()),
            "cleaned_max_length": int(lengths.max()),
            "cleaned_avg_length": round_half_away_from_zero(int(lengths.sum()), len(lengths)),
        })
    return result


# --------------------------------------------------
# Key analysis: the smallest sets of columns that identify every row.
# --------------------------------------------------
KEY_MAX_SIZE = 3
KEY_RESULT_LIMIT = 5
# Candidates are first checked on the first distinct rows: a repeat there
# is a repeat in the whole file, so most candidates are ruled out cheaply.
KEY_SAMPLE_ROWS = 10_000
# Candidates that pass are checked again on the first 100,000 distinct rows
# before every row is checked.
KEY_SECOND_SAMPLE_ROWS = 100_000
# Three-column keys are looked for among this many columns at most (the
# ones with the most distinct values), to keep the search fast.
KEY_TRIPLE_COLUMN_LIMIT = 30
# At most this many candidates are checked on every row; past it the search
# stops and says it is incomplete.
KEY_MAX_FULL_CHECKS = 200
KEY_NEAR_PERCENTAGE = 90.0
KEY_NEAR_PAIR_CHECKS = 3
KEY_NEAR_EXAMPLES = 5
# Longer text (descriptions, addresses, remarks) is unique by chance.
KEY_TEXT_MAX_AVG_LENGTH = 40
KEY_EXCLUDED_TYPES = frozenset({"Decimal", "Boolean", "Empty"})


def is_key_candidate(column: dict[str, Any]) -> bool:
    """A column can be part of a key: always filled, not constant, not a
    measure (decimals), a yes/no value or long free text."""
    inferred = column["inferred_type"]
    if column["null_count"] or column["blank_count"] or column["distinct_count"] < 2:
        return False
    if inferred in KEY_EXCLUDED_TYPES or inferred.startswith(("Float", "Decimal")):
        return False
    if (
        inferred == "String"
        and column["avg_length"] is not None
        and column["avg_length"] > KEY_TEXT_MAX_AVG_LENGTH
    ):
        return False
    return True


def is_identifier_like(column: dict[str, Any]) -> bool:
    name = column["name"]
    return (
        column["inferred_type"] in ("Identifier", "Code")
        or is_identifier_name(name)
        or is_code_name(name)
    )


def calculate_key_analysis(
    df: pl.DataFrame, columns: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Find the smallest column sets (1 to 3 columns) whose values, after
    trimming surrounding spaces, differ on every row.

    Exact duplicate rows are set aside first (they are reported as
    duplicate rows); otherwise no set of columns could ever be a key.
    """
    if df.height == 0 or df.width == 0:
        return None
    distinct = df.unique(maintain_order=True)
    total = distinct.height
    if total < 2:
        return None

    by_name = {column["name"]: column for column in columns}
    eligible = [column["name"] for column in columns if is_key_candidate(column)]
    position = {name: index for index, name in enumerate(df.columns)}

    def trimmed(name: str) -> pl.Expr:
        expr = pl.col(name)
        return expr.str.strip_chars() if df.schema[name] == pl.String else expr

    values = distinct.select([trimmed(name) for name in eligible])
    # Each column's values as numbers 0, 1, 2, ... so that a combination
    # of columns becomes one number (a * count_b + b), quick to compare.
    codes = {
        name: (values.get_column(name).rank("dense").cast(pl.UInt64) - 1)
        for name in eligible
    }
    samples = {name: series.head(KEY_SAMPLE_ROWS) for name, series in codes.items()}
    sample_rows = min(total, KEY_SAMPLE_ROWS)
    second_samples = {name: series.head(KEY_SECOND_SAMPLE_ROWS) for name, series in codes.items()}
    second_sample_rows = min(total, KEY_SECOND_SAMPLE_ROWS)
    cardinality = {name: codes[name].n_unique() for name in eligible}
    full_checks = 0
    search_complete = True

    def combinations_upper_bound(names: tuple[str, ...]) -> int:
        bound = 1
        for name in names:
            bound *= cardinality[name]
        return bound

    def distinct_in(source: dict[str, pl.Series], names: tuple[str, ...]) -> int:
        if combinations_upper_bound(names) >= 2**63:
            return pl.DataFrame([source[name] for name in names]).n_unique()
        combined = source[names[0]]
        for name in names[1:]:
            combined = combined * cardinality[name] + source[name]
        return combined.n_unique()

    def is_key(names: tuple[str, ...]) -> bool:
        nonlocal full_checks, search_complete
        if combinations_upper_bound(names) < total:
            return False
        if distinct_in(samples, names) < sample_rows:
            return False
        if second_sample_rows > sample_rows and distinct_in(second_samples, names) < second_sample_rows:
            return False
        if full_checks >= KEY_MAX_FULL_CHECKS:
            search_complete = False
            return False
        full_checks += 1
        return distinct_in(codes, names) == total

    def rank(names: tuple[str, ...]) -> tuple:
        named = sum(is_identifier_like(by_name[name]) for name in names)
        return (-named, [position[name] for name in names])

    def first_keys(candidates: list[tuple[str, ...]]) -> list[tuple[str, ...]]:
        """Check candidates best-first and stop once enough keys are found,
        so the keys listed are the best-ranked ones."""
        found = []
        for names in sorted(candidates, key=rank):
            if is_key(names):
                found.append(names)
                if len(found) == KEY_RESULT_LIMIT:
                    break
        return found

    keys = first_keys([(name,) for name in eligible])
    pair_samples: list[tuple[float, tuple[str, ...]]] = []

    if not keys:
        pairs = list(itertools.combinations(eligible, 2))
        keys = first_keys(pairs)
        if not keys:
            for pair in pairs:
                # Could the pair reach 90%? (in whole numbers: bound * 100 >= total * 90)
                if combinations_upper_bound(pair) * 100 >= total * int(KEY_NEAR_PERCENTAGE):
                    pair_samples.append((distinct_in(samples, pair) / sample_rows, pair))

    if not keys:
        triple_columns = eligible
        if len(eligible) > KEY_TRIPLE_COLUMN_LIMIT:
            search_complete = False
            busiest = sorted(eligible, key=lambda name: (-cardinality[name], position[name]))
            chosen = set(busiest[:KEY_TRIPLE_COLUMN_LIMIT])
            triple_columns = [name for name in eligible if name in chosen]
        keys = first_keys(list(itertools.combinations(triple_columns, 3)))

    near_key = None
    if not keys:
        near_key = _near_key(
            values, lambda names: distinct_in(codes, names),
            eligible, cardinality, pair_samples, total, position,
        )

    return {
        "rows_checked": total,
        "duplicate_rows_excluded": df.height - total,
        "eligible_columns": eligible,
        "key_size": len(keys[0]) if keys else None,
        "keys": [
            {
                "columns": list(names),
                "identifier_like": any(is_identifier_like(by_name[name]) for name in names),
            }
            for names in keys[:KEY_RESULT_LIMIT]
        ],
        "search_complete": search_complete,
        "near_key": near_key,
    }


def _near_key(
    values: pl.DataFrame,
    distinct_in,
    eligible: list[str],
    cardinality: dict[str, int],
    pair_samples: list[tuple[float, tuple[str, ...]]],
    total: int,
    position: dict[str, int],
) -> dict[str, Any] | None:
    """The single column or pair closest to a key (at least 90% unique),
    with the value combinations that repeat."""
    candidates = [(cardinality[name], (name,)) for name in eligible]
    best_pairs = sorted(
        pair_samples, key=lambda item: (-item[0], [position[n] for n in item[1]])
    )[:KEY_NEAR_PAIR_CHECKS]
    candidates += [(distinct_in(pair), pair) for _, pair in best_pairs]
    if not candidates:
        return None
    distinct_count, names = min(
        candidates,
        key=lambda item: (-item[0], len(item[1]), [position[n] for n in item[1]]),
    )
    percentage = round(distinct_count / total * 100, 2)
    if percentage < KEY_NEAR_PERCENTAGE:
        return None

    repeated = (
        values.group_by(list(names)).agg(pl.len().alias("rows"))
        .filter(pl.col("rows") > 1)
        .sort(["rows", *names], descending=[True] + [False] * len(names))
    )
    return {
        "columns": list(names),
        "distinct_combinations": distinct_count,
        "uniqueness_percentage": percentage,
        "repeated_combination_count": repeated.height,
        "repeated_combinations": [
            {"values": [str(row[name]) for name in names], "rows": int(row["rows"])}
            for row in repeated.head(KEY_NEAR_EXAMPLES).to_dicts()
        ],
    }


# --------------------------------------------------
# Column relationships: one column decides another (A -> B): every value of
# A appears with only one value of B. Rules with a few exceptions (at most
# 5% of A's values with more than one B) are the data-quality findings.
# --------------------------------------------------
REL_MAX_COLUMNS = 60
# Candidates are checked on the first rows, then on more rows, then on all
# rows. A value of A already seen with two values of B stays inconsistent,
# so a candidate ruled out early is ruled out for the whole file.
REL_SAMPLE_ROWS = 10_000
REL_SECOND_SAMPLE_ROWS = 100_000
REL_EXCEPTION_PERCENTAGE = 5
# Evidence: take every pair of rows with the same value of A. If A and B were
# unrelated, a pair would disagree about B with probability 1 - sum of
# squared shares of B's values. A rule needs that expected number of
# disagreeing pairs to be at least REL_EVIDENCE_FACTOR times the number
# actually seen (and at least REL_EVIDENCE_FACTOR).
REL_EVIDENCE_FACTOR = 10
# ...and at least this many values of A, each seen on two or more rows: one
# value repeated on many rows agrees with itself often but is one observation.
REL_MIN_TESTED_VALUES = 5
# Two columns that match value for value both ways need only two values seen
# on several rows to be grouped as the same information.
REL_MIN_GROUP_TESTED_VALUES = 2
REL_RULE_LIMIT = 20
REL_EXCEPTION_LIMIT = 20
# Relationship groups (panel headings), checked in this order: an identity
# column A with an ID-like B (possible duplicates: one identity, several
# IDs), both ID-like (ID / merge consistency), then what B holds: identity
# attributes, geography, other. An exception from an ID-like or identity A to
# a geography B is a tendency (mostly consistent): a doctor's state can
# change. Tendencies are listed apart, limited like the exceptions.
REL_GROUPS = ("duplicates", "id", "identity", "geography", "other")
REL_IDENTITY_WORDS = ("pan", "email", "mail", "mobile", "mob", "phone", "aadhaar", "aadhar")
REL_GEOGRAPHY_WORDS = ("state", "city", "zip", "zipcode", "pin", "pincode", "postal", "postcode",
                       "district", "country", "town", "region", "geography", "zone")
REL_NUMBER_SUFFIXES = ("", "no", "num", "number", "nbr")
REL_WORD_ENDINGS = ("mobile", "mob", "phone", "email", "mail")
# Fixed-location entities: their ID to geography is never a tendency (a
# branch does not move). A name word is one of these, alone or joined with an
# ID suffix ("branchid", "storeno"); "consolidated" is not "sol".
REL_LOCATION_WORDS = ("branch", "outlet", "sol", "store", "shop", "site", "plant", "office", "warehouse",
                      "depot", "hospital", "clinic", "pharmacy", "location", "premise")
REL_LOCATION_SUFFIXES = ("", "id", "code", "no", "num", "number", "nbr")
REL_EXAMPLE_LIMIT = 5
REL_DETERMINANT_MAX_AVG_LENGTH = 40
# A rule found where B is filled on under this share of the rows with A says
# little about the other rows: it is flagged as low coverage.
REL_LOW_COVERAGE_PERCENTAGE = 50
# A copy: a later column equal to an earlier one (trimmed, case counts) on
# every row where both are filled, on at least this many rows with at least
# two different values. Copies are listed apart and left out of the rules.
REL_COPY_MIN_ROWS = 5
REL_COPY_MIN_VALUES = 2
# Values treated as missing in relationship and copy checks: placeholders
# (PLACEHOLDER_VALUES), a dummy word between non-letters ("dummy@x.com",
# "test123@x.com", "noemail") and one digit repeated 5 or more times
# ("9999999999"). Letters are matched by explicit classes, not a
# case-insensitive flag, so Polars, DuckDB and JavaScript match alike.
REL_DUMMY_WORDS = ("dummy", "test", "noemail")
REL_REPEATED_DIGIT_MIN = 5
REL_DUMMY_PATTERN = "(^|[^A-Za-z])(" + "|".join(
    "".join(f"[{ch.upper()}{ch}]" for ch in word) for word in REL_DUMMY_WORDS
) + ")([^A-Za-z]|$)"
REL_REPEATED_DIGIT_PATTERN = "^(" + "|".join(
    f"{digit}{{{REL_REPEATED_DIGIT_MIN},}}" for digit in "0123456789"
) + ")$"


def relationship_placeholder_expr(trimmed: pl.Expr) -> pl.Expr:
    """True for a trimmed, non-blank value treated as missing in relationships."""
    return (
        trimmed.str.to_uppercase().is_in(sorted(PLACEHOLDER_VALUES))
        | trimmed.str.contains(REL_DUMMY_PATTERN)
        | trimmed.str.contains(REL_REPEATED_DIGIT_PATTERN)
    )


def is_relationship_placeholder(text: str) -> bool:
    """Same test on one trimmed value (used by the tests and cross-checks)."""
    return bool(pl.select(relationship_placeholder_expr(pl.lit(text, dtype=pl.String))).item())


def copy_type_family(inferred: str) -> str:
    if inferred == "Integer" or inferred.startswith(("Float", "Decimal")):
        return "number"
    if inferred in ("Date", "Datetime"):
        return "date"
    if inferred == "Boolean":
        return "boolean"
    return "text"


def copy_types_compatible(a: str, b: str) -> bool:
    """Columns are compared for copies only when their types could hold the
    same values: same family (number, date, boolean, text), or one is text."""
    fa, fb = copy_type_family(a), copy_type_family(b)
    return fa == fb or "text" in (fa, fb)


def find_copies(
    pairs: list[tuple[str, str]], stages: int,
    copy_counts: Any, order: list[str],
) -> list[dict[str, Any]]:
    """pairs: (earlier, later) columns; copy_counts(stage, pairs) gives per
    pair the rows where both are filled and differ (m), rows with both
    filled (r) and distinct values there (k). A pair is dropped at the first
    difference; a later column is a copy of the first earlier column that
    is not itself a copy."""
    survived: dict[tuple[str, str], int] = {}
    for stage in range(stages):
        if not pairs:
            break
        counts = copy_counts(stage, pairs)
        last = stage == stages - 1
        kept = []
        for pair, (m, r, k) in zip(pairs, counts):
            if m:
                continue
            if not last:
                kept.append(pair)
            elif r >= REL_COPY_MIN_ROWS and k >= REL_COPY_MIN_VALUES:
                survived[pair] = r
        pairs = kept
    copies: list[dict[str, Any]] = []
    copied: set[str] = set()
    for j, b in enumerate(order):
        for a in order[:j]:
            if a not in copied and (a, b) in survived:
                copies.append({"column": b, "copy_of": a, "rows": survived[(a, b)]})
                copied.add(b)
                break
    return copies



def can_be_dependent(column: dict[str, Any]) -> bool:
    return column["inferred_type"] != "Empty" and (column["trimmed_distinct_count"] or 0) >= 2


def can_be_determinant(column: dict[str, Any], row_count: int) -> bool:
    """Short codes and names that repeat: not measures, yes/no values, long
    text, or columns where most values occur once."""
    if not can_be_dependent(column):
        return False
    inferred = column["inferred_type"]
    if inferred in KEY_EXCLUDED_TYPES or inferred.startswith(("Float", "Decimal")):
        return False
    if (
        inferred == "String"
        and column["avg_length"] is not None
        and column["avg_length"] > REL_DETERMINANT_MAX_AVG_LENGTH
    ):
        return False
    filled = row_count - column["null_count"] - column["blank_count"]
    return column["trimmed_distinct_count"] * 2 <= filled


def has_evidence(rows: int, a_squares: int, ab_squares: int, b_squares: int) -> bool:
    """On rows where A and B are filled (N rows), with squared counts per A
    value (a_squares), per (A, B) pair (ab_squares) and per B value
    (b_squares): pairs of rows sharing A = (a_squares - N) / 2, of which
    (a_squares - ab_squares) / 2 disagree about B. Chance would give
    pairs * (1 - b_squares / N^2). In whole numbers (both sides times 2 N^2)
    so both engines decide exactly alike."""
    pairs2 = a_squares - rows
    if pairs2 <= 0:
        return False
    disagreeing2 = a_squares - ab_squares
    return pairs2 * (rows * rows - b_squares) >= (
        REL_EVIDENCE_FACTOR * max(disagreeing2, 2) * rows * rows
    )


def _has_relationship_word(column_name: str, words: tuple[str, ...]) -> bool:
    """A word as itself or with a number suffix ("panno"); contact words also
    at the end of a word ("vcmob"). "panel" is not "pan"."""
    return any(
        any(t == w + suffix for suffix in REL_NUMBER_SUFFIXES) or (w in REL_WORD_ENDINGS and t.endswith(w))
        for t in name_tokens(column_name) for w in words
    )


def is_identity_column(column: dict[str, Any]) -> bool:
    return (column.get("validation_type") in ("Email", "Phone Number")
            or column["inferred_type"] == "Phone Number"
            or _has_relationship_word(column["name"], REL_IDENTITY_WORDS))


def is_geography_column(column: dict[str, Any]) -> bool:
    return column["inferred_type"] == "Postal Code" or _has_relationship_word(column["name"], REL_GEOGRAPHY_WORDS)


def relationship_group(a: dict[str, Any], b: dict[str, Any]) -> str:
    if is_identity_column(a) and is_identifier_like(b):
        return "duplicates"
    if is_identifier_like(a) and is_identifier_like(b):
        return "id"
    if is_identity_column(b):
        return "identity"
    if is_geography_column(b):
        return "geography"
    return "other"


def is_location_entity(column: dict[str, Any]) -> bool:
    return any(t == w + suffix for t in name_tokens(column["name"])
               for w in REL_LOCATION_WORDS for suffix in REL_LOCATION_SUFFIXES)


def is_tendency(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return ((is_identifier_like(a) or is_identity_column(a)) and not is_location_entity(a)
            and relationship_group(a, b) == "geography")


def calculate_relationships(
    df: pl.DataFrame, columns: list[dict[str, Any]], searched_on: list[Any] | None = None
) -> dict[str, Any] | None:
    """Rules are checked on distinct rows: exact duplicate rows add no
    evidence (they are reported as duplicate rows). searched_on: a list that
    gets the distinct rows, their values and the columns searched."""
    if df.height < 2 or df.width < 2:
        return None
    row_count = df.height
    distinct = df.unique(maintain_order=True)
    if distinct.height < 2:
        return None
    dependents_all = [c["name"] for c in columns if can_be_dependent(c)]
    considered = dependents_all[:REL_MAX_COLUMNS]
    search_complete = len(dependents_all) <= REL_MAX_COLUMNS
    by_name = {c["name"]: c for c in columns}
    position = {name: index for index, name in enumerate(df.columns)}

    def trimmed(name: str) -> pl.Expr:
        """Trimmed text, null when blank."""
        expr = pl.col(name)
        if df.schema[name] == pl.String:
            expr = expr.str.strip_chars()
            return pl.when(expr != "").then(expr)
        return expr.cast(pl.String)

    def placeholder(name: str) -> pl.Expr:
        return relationship_placeholder_expr(trimmed(name)).fill_null(False)

    def text(name: str) -> pl.Expr:
        # blanks, placeholders and dummy values are missing
        expr = pl.col(name).str.strip_chars() if df.schema[name] == pl.String else pl.col(name)
        if df.schema[name] == pl.String:
            expr = pl.when(expr != "").then(expr)
        return pl.when(placeholder(name)).then(None).otherwise(expr).alias(name)

    left_out = (
        distinct.select([placeholder(name).sum().alias(name) for name in considered]).row(0, named=True)
        if considered else {}
    )
    values = distinct.select([text(name) for name in considered])
    sizes = [REL_SAMPLE_ROWS]
    if distinct.height > REL_SAMPLE_ROWS:
        sizes.append(REL_SECOND_SAMPLE_ROWS)
    if distinct.height > REL_SECOND_SAMPLE_ROWS:
        sizes.append(distinct.height)

    texts = values.select([pl.col(n).cast(pl.String) for n in considered])

    def copy_counts(stage: int, pairs: list[tuple[str, str]]) -> list[tuple[int, int, int]]:
        frame = texts.head(sizes[stage])
        out = frame.select(
            [expr for i, (a, b) in enumerate(pairs) for expr in (
                (pl.col(a) != pl.col(b)).sum().alias(f"m{i}"),
                (pl.col(a).is_not_null() & pl.col(b).is_not_null()).sum().alias(f"r{i}"),
                pl.when(pl.col(b).is_not_null()).then(pl.col(a)).drop_nulls().n_unique().alias(f"k{i}"),
            )]
        ).row(0, named=True)
        return [(out[f"m{i}"], out[f"r{i}"], out[f"k{i}"]) for i in range(len(pairs))]

    copy_pairs = [
        (a, b) for j, b in enumerate(considered) for a in considered[:j]
        if copy_types_compatible(by_name[a]["inferred_type"], by_name[b]["inferred_type"])
    ]
    copies = find_copies(copy_pairs, len(sizes), copy_counts, considered)
    copied = {c["column"] for c in copies}
    searched = [n for n in considered if n not in copied]
    determinants = [n for n in searched if can_be_determinant(by_name[n], row_count)]
    if searched_on is not None:
        searched_on.append((distinct, values, searched))

    codes = values.select([pl.col(n).rank("dense").alias(n) for n in considered])
    frames = [codes.head(size) for size in sizes]

    found: dict[tuple[str, str], dict[str, Any]] = {}
    for a in determinants:
        limit = by_name[a]["trimmed_distinct_count"] * REL_EXCEPTION_PERCENTAGE
        candidates = [b for b in searched if b != a]
        for stage, frame in enumerate(frames):
            if not candidates:
                break
            groups = (
                frame.filter(pl.col(a).is_not_null()).group_by(a)
                .agg([pl.col(b).drop_nulls().n_unique().alias(f"k{i}") for i, b in enumerate(candidates)]
                     + [pl.col(b).is_not_null().sum().alias(f"n{i}") for i, b in enumerate(candidates)]
                     + [pl.len().alias("g")])
            )
            filled_a = groups["g"].sum()
            counts = groups.select(
                [(pl.col(f"k{i}") > 1).sum().alias(f"v{i}") for i in range(len(candidates))]
                + [(pl.col(f"k{i}") >= 1).sum().alias(f"d{i}") for i in range(len(candidates))]
                + [(pl.col(f"n{i}") >= 2).sum().alias(f"t{i}") for i in range(len(candidates))]
                + [pl.col(f"n{i}").sum().alias(f"r{i}") for i in range(len(candidates))]
            ).row(0, named=True)
            last = stage == len(frames) - 1
            kept = []
            for i, b in enumerate(candidates):
                inconsistent = counts[f"v{i}"]
                if inconsistent * 100 > limit:
                    continue  # too many inconsistent values, however many values A has
                if not last:
                    kept.append(b)
                    continue
                tested, rows = counts[f"t{i}"], counts[f"r{i}"]
                if inconsistent * 100 > tested * REL_EXCEPTION_PERCENTAGE:
                    continue
                both = frame.filter(pl.col(a).is_not_null() & pl.col(b).is_not_null())

                def squares(keys: list[str]) -> int:
                    return both.group_by(keys).agg(pl.len().cast(pl.Int64).alias("c")).select(
                        (pl.col("c") * pl.col("c")).sum()).item()

                if tested < REL_MIN_GROUP_TESTED_VALUES or not has_evidence(rows, squares([a]), squares([a, b]), squares([b])):
                    continue
                found[(a, b)] = {
                    "determinant": a, "dependent": b, "values": counts[f"d{i}"],
                    "tested_values": tested, "rows": rows, "inconsistent_values": inconsistent,
                    # rows with both filled, out of rows with A filled
                    "coverage_percentage": round(rows / filled_a * 100, 2),
                    "low_coverage": rows * 100 < filled_a * REL_LOW_COVERAGE_PERCENTAGE,
                }
            candidates = kept

    groups = _same_information_groups(found, position)
    representative = {name: group[0] for group in groups for name in group}
    kept_found = [
        f for (a, b), f in found.items()
        if representative.get(a, a) == a and representative.get(b, b) == b
        and f["tested_values"] >= REL_MIN_TESTED_VALUES
    ]
    rules = [f for f in kept_found if f["inconsistent_values"] == 0]
    exceptions = [f for f in kept_found if f["inconsistent_values"] > 0]
    rules.sort(key=lambda r: (
        not is_identifier_like(by_name[r["determinant"]]), -r["rows"],
        position[r["determinant"]], position[r["dependent"]],
    ))
    # Exceptions between two identifier-like columns (one ID with two master
    # IDs) come first, then the least inconsistent.
    exceptions.sort(key=lambda e: (
        not (is_identifier_like(by_name[e["determinant"]]) and is_identifier_like(by_name[e["dependent"]])),
        Fraction(e["inconsistent_values"], e["tested_values"]), -e["rows"],
        position[e["determinant"]], position[e["dependent"]],
    ))
    def tendency(e: dict[str, Any]) -> bool:
        return is_tendency(by_name[e["determinant"]], by_name[e["dependent"]])

    tendencies = [e for e in exceptions if tendency(e)]
    exceptions = [e for e in exceptions if not tendency(e)]
    exceptions_hidden = max(0, len(exceptions) - REL_EXCEPTION_LIMIT)
    tendencies_hidden = max(0, len(tendencies) - REL_EXCEPTION_LIMIT)
    exceptions = exceptions[:REL_EXCEPTION_LIMIT]
    tendencies = tendencies[:REL_EXCEPTION_LIMIT]
    for e in exceptions + tendencies:
        e["consistency_percentage"] = round(
            (e["tested_values"] - e["inconsistent_values"]) / e["tested_values"] * 100, 2
        )
        e["examples"] = _relationship_examples(values, e["determinant"], e["dependent"])
    fields = ("determinant", "dependent", "values", "tested_values", "rows", "coverage_percentage", "low_coverage")
    return {
        "rows_checked": distinct.height,
        "columns_considered": considered,
        "search_complete": search_complete,
        "copies": copies,
        "placeholders_left_out": [
            {"column": name, "rows": int(left_out[name])} for name in considered if left_out[name]
        ],
        "same_information": groups,
        "rules": [{k: r[k] for k in fields} for r in rules[:REL_RULE_LIMIT]],
        "exceptions": [
            {k: e[k] for k in fields + ("inconsistent_values", "consistency_percentage", "examples")}
            for e in exceptions
        ],
        "exceptions_hidden": exceptions_hidden,
        "tendencies": [
            {k: e[k] for k in fields + ("inconsistent_values", "consistency_percentage", "examples")}
            for e in tendencies
        ],
        "tendencies_hidden": tendencies_hidden,
    }


def _same_information_groups(
    found: dict[tuple[str, str], dict[str, Any]], position: dict[str, int]
) -> list[list[str]]:
    """Columns that decide each other with no exception (A -> B and B -> A)
    carry the same information. Groups in file order; the first column of a
    group stands for the group in the rules."""
    parent: dict[str, str] = {}

    def root(name: str) -> str:
        while parent.get(name, name) != name:
            name = parent[name]
        return name

    for (a, b), f in found.items():
        reverse = found.get((b, a))
        if f["inconsistent_values"] == 0 and reverse and reverse["inconsistent_values"] == 0:
            ra, rb = root(a), root(b)
            if ra != rb:
                first, second = sorted((ra, rb), key=position.__getitem__)
                parent[second] = first
    members: dict[str, list[str]] = {}
    for name in parent:
        members.setdefault(root(name), []).append(name)
    groups = []
    for head, names in members.items():
        group = sorted(set(names) | {head}, key=position.__getitem__)
        groups.append(group)
    return sorted(groups, key=lambda g: position[g[0]])


def _relationship_examples(values: pl.DataFrame, a: str, b: str) -> list[dict[str, Any]]:
    """The inconsistent values of A with the most rows, each with its B values."""
    pairs = (
        values.select([a, b]).drop_nulls()
        .group_by([a, b]).agg(pl.len().alias("rows"))
    )
    per_value = (
        pairs.group_by(a).agg(pl.len().alias("kinds"), pl.col("rows").sum().alias("total"))
        .filter(pl.col("kinds") > 1)
        .sort(["total", a], descending=[True, False])
        .head(REL_EXAMPLE_LIMIT)
    )
    examples = []
    for row in per_value.to_dicts():
        dependents = (
            pairs.filter(pl.col(a) == row[a])
            .sort(["rows", b], descending=[True, False])
            .head(REL_EXAMPLE_LIMIT)
        )
        examples.append({
            "value": str(row[a]),
            "rows": int(row["total"]),
            "dependents": [{"value": str(d[b]), "rows": int(d["rows"])} for d in dependents.to_dicts()],
        })
    return examples


def profile_dataframe(df: pl.DataFrame) -> dict[str, Any]:
    """Generate statistics and data-quality indicators per column."""
    from backend.app.core.checks import column_checks  # they use this module
    from backend.app.core.row_checks import row_checks
    row_count = df.height
    column_count = df.width
    columns: list[dict[str, Any]] = []

    for name, dtype in df.schema.items():
        series = df.get_column(name)
        non_null = series.drop_nulls()

        null_count = series.null_count()
        blank_count = 0

        if dtype == pl.String:
            stripped = non_null.str.strip_chars()
            blank_count = int((stripped == "").sum() or 0)

        filled_count = len(non_null)
        distinct_count = non_null.n_unique()
        numeric_statistics = {
            "numeric_min": None,
            "numeric_max": None,
            "numeric_mean": None,
            "numeric_median": None,
            "numeric_stddev": None,
            "numeric_invalid_count": None,
            "numeric_q1": None,
            "numeric_q3": None,
            "numeric_iqr": None,
            "numeric_outlier_count": None,
        }
        min_length = None
        max_length = None
        avg_length = None
        top_values: list[dict[str, Any]] = []

        if dtype == pl.String:
            stripped = non_null.str.strip_chars()
            blank_mask = stripped == ""
            blank_count = int(blank_mask.sum() or 0)

            if filled_count:
                lengths = non_null.str.len_chars()
                min_length = int(lengths.min())
                max_length = int(lengths.max())
                avg_length = round(float(lengths.mean()), 2)

            inferred_type = infer_string_type(non_null, name)
            usable_values = non_null.filter(~blank_mask)
            distinct_usable_count = usable_values.n_unique()
            validation = validate_column(series, name)
            numeric_statistics = calculate_numeric_statistics(
                non_null,
                inferred_type,
                name,
            )
            half_numbers = numeric_statistics.pop("half_numbers")
            text_quality = calculate_text_quality(
                non_null,
                inferred_type,
                skip_special_characters=validation["validation_type"] is not None,
                skip_character_checks=half_numbers,
            )
            distinct_variants = calculate_distinct_variants(
                non_null,
                check_punctuation=(
                    inferred_type in CHARACTER_CHECK_TYPES
                    and not half_numbers
                ),
            )
            date_statistics = calculate_date_statistics(
                non_null, inferred_type, column_name=name
            )
            patterns = calculate_patterns(non_null)
            cleaned_lengths = calculate_cleaned_lengths(non_null, inferred_type)
            flag_check = calculate_flag_check(non_null, name)
        else:
            inferred_type = str(dtype)
            distinct_usable_count = distinct_count
            text_quality = calculate_text_quality(None, inferred_type)
            distinct_variants = calculate_distinct_variants(None)
            date_statistics = calculate_date_statistics(None, inferred_type)
            patterns = calculate_patterns(None)
            cleaned_lengths = calculate_cleaned_lengths(None, inferred_type)
            flag_check = calculate_flag_check(None)
            distinct_variants["trimmed_distinct_count"] = distinct_count
            distinct_variants["case_insensitive_distinct_count"] = distinct_count

            validation = {
                "validation_type": None,
                "valid_count": None,
                "invalid_count": None,
                "validity_percentage": None,
            }

        # Calculate top values using non-null values only.
        # This prevents actual nulls from appearing as "None"
        # and ensures top-value counts exclude missing records.
        all_values_listed = 0 < distinct_count <= LOW_CARDINALITY_LIMIT

        if filled_count:
            # Ties are ordered by value so the list is the same on every run.
            counts_df = (
                non_null.rename("value").value_counts()
                .sort(["count", "value"], descending=[True, False])
                .head(LOW_CARDINALITY_LIMIT if all_values_listed else TOP_VALUE_LIMIT)
            )

            top_values = [
                {
                    "value": str(row["value"]),
                    "count": int(row["count"]),
                    "percentage": round(int(row["count"]) / row_count * 100, 2),
                }
                for row in counts_df.to_dicts()
            ]

        # Number of repeated non-null values beyond the first occurrence.
        duplicate_value_count = filled_count - distinct_count

        # Exclude nulls and whitespace-only strings when determining
        # whether a column contains usable data.
        usable_count = filled_count - blank_count

        # Every row has a usable value and no value repeats,
        # even after trimming surrounding spaces.
        is_unique = (
            row_count > 0
            and null_count == 0
            and blank_count == 0
            and distinct_variants["trimmed_distinct_count"] == row_count
        )

        columns.append(
            {
                "name": name,
                "data_type": str(dtype),
                "inferred_type": inferred_type,
                "total_rows": row_count,
                "null_count": null_count,
                "null_percentage": round(
                    null_count / row_count * 100, 2
                ) if row_count else 0.0,
                "filled_count": filled_count,
                "blank_count": blank_count,
                "blank_percentage": round(
                    blank_count / row_count * 100, 2
                ) if row_count else 0.0,
                "completeness_percentage": round(
                    usable_count / row_count * 100, 2
                ) if row_count else 0.0,
                "distinct_count": distinct_count,
                "distinct_percentage": round(
                    distinct_usable_count / row_count * 100, 2
                ) if row_count else 0.0,
                "duplicate_value_count": duplicate_value_count,
                "is_constant": distinct_count == 1,
                "is_empty": usable_count == 0,
                "is_unique": is_unique,
                # Only identifier-like columns are suggested as keys: in a
                # small file a city or a price can be unique by chance.
                "is_candidate_key": is_unique and inferred_type == "Identifier",
                "all_values_listed": all_values_listed,
                "min_length": min_length,
                "max_length": max_length,
                "avg_length": avg_length,
                "top_values": top_values,
                **validation,
                **numeric_statistics,
                **text_quality,
                **distinct_variants,
                **date_statistics,
                **patterns,
                **cleaned_lengths,
                **flag_check,
            }
        )
        columns[-1].update(column_checks(series, columns[-1]))

    # Whole rows repeated exactly (every column, as stored; missing values
    # count as equal). Counted beyond the first copy of each row.
    distinct_row_count = df.n_unique() if row_count and column_count else 0
    duplicate_row_count = row_count - distinct_row_count
    searched_on: list[Any] = []
    relationships = calculate_relationships(df, columns, searched_on)

    return {
        "total_rows": row_count,
        "total_columns": column_count,
        "distinct_row_count": distinct_row_count,
        "duplicate_row_count": duplicate_row_count,
        "duplicate_row_percentage": round(
            duplicate_row_count / row_count * 100, 2
        ) if row_count else 0.0,
        "key_analysis": calculate_key_analysis(df, columns),
        "relationships": relationships,
        "row_checks": row_checks(df, columns, searched_on[0] if searched_on else None),
        "columns": columns,
    }