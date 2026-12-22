"""Checks for values that contradict the rest of their own column.

Each check is a fixed rule on counts, worded so it can be explained in one
sentence, and has the same rule in the browser (frontend/static/lab/
profile-rules.js, "value checks"). The decisions work on counts only.
"""
from __future__ import annotations

from typing import Any

import polars as pl

from backend.app.core import profiler as P

# ---- negative numbers ------------------------------------------------------
# Reported in a column that is otherwise positive. Not reported when the name
# says a negative is normal, when negatives are common, or when the numbers run
# smoothly through zero (about as many just below it as just above it).
NEGATIVE_MIN_ROWS = 20
NEGATIVE_MAX_PERCENTAGE = 10
# "Just below" and "just above" zero: within this percentage of the middle
# value (median); any value when the middle value is zero (a column of mostly
# zeros). Smooth: at least NEGATIVE_SMOOTH_PERCENTAGE as many below.
NEGATIVE_NEAR_PERCENTAGE = 10
NEGATIVE_SMOOTH_PERCENTAGE = 25
# Codes used for "not known". One of them must repeat and be nearly all negatives.
NEGATIVE_CODES = (-1, -9, -99, -999, -9999, -99999, -999999)
NEGATIVE_CODE_MIN_ROWS = 3
NEGATIVE_CODE_PERCENTAGE = 90
NEGATIVE_USUAL_WORDS = (
    "balance", "bal", "change", "adjustment", "adjust", "adj", "net", "profit", "loss", "pnl", "pl",
    "margin", "variance", "var", "difference", "diff", "delta", "deviation", "growth", "return", "returns",
    "temperature", "temp", "latitude", "lat", "longitude", "lon", "lng", "long", "elevation", "altitude",
    "offset", "score", "movement", "drift", "correction", "gain", "surplus", "deficit", "position",
    "cashflow", "flow", "credit", "debit", "refund", "reversal", "discount", "rebate", "trend", "index",
)

# ---- values in another format ----------------------------------------------
# Reported when nearly all values share one format (letters and digits in the
# same places) and only a few do not. A different number of digits alone is
# reported only where the digit count means something: postal codes, codes
# with many digits, or codes padded with zeros. A counter that grew from 999
# to 1000 is not a mistake.
FORMAT_MIN_ROWS = 20
FORMAT_MAX_PERCENTAGE = 5
FORMAT_LONG_DIGITS = 8
FORMAT_ZERO_LED_PERCENTAGE = 5
FORMAT_ZERO_LED_PATTERN = "(^|[^0-9])0[0-9]"
FORMAT_POSTAL_WORDS = ("zip", "zipcode", "pin", "pincode", "postal", "postalcode", "postcode")
FORMAT_EXCLUDED_TYPES = ("Date", "Datetime", "Boolean", "Empty")

# ---- dummy numbers ----------------------------------------------------------
# One digit repeated ("9999999999") or digits counted up ("1234567890", from
# eight digits), in ID, code and contact columns. Of one digit, eight or
# more digits, or five or more zeros, always count. Five to seven of another
# digit (22222) can be a real code, so they count only when they repeat far
# more often than an average value of the column.
DUMMY_SHORT_MIN_ROWS = 3
DUMMY_SHORT_FACTOR = 3
DUMMY_LONG_DIGITS = 8
DUMMY_SHORT_DIGITS = 5


def _repeated(digit: str, times: str) -> str:
    return f"{digit}([ ().-]*{digit}){{{times}}}"


DUMMY_LONG_PATTERN = (
    r"^(\+[0-9]{1,3})?[ ().-]*("
    + "|".join(_repeated(d, f"{DUMMY_SHORT_DIGITS - 1 if d == '0' else DUMMY_LONG_DIGITS - 1},") for d in "0123456789")
    + "|(0[ ().-]*)?" + "[ ().-]*".join("12345678") + "([ ().-]*9([ ().-]*0)?)?"
    + r")[ ().-]*$"
)
DUMMY_SHORT_PATTERN = (
    r"^[ ().-]*("
    + "|".join(_repeated(d, f"{DUMMY_SHORT_DIGITS - 1},{DUMMY_LONG_DIGITS - 2}") for d in "123456789")
    + r")[ ().-]*$"
)


# ------------------------------------------------------------------ decisions

def negatives_are_usual(column_name: str) -> bool:
    """True when a word of the name says negative values are normal."""
    return any(token in NEGATIVE_USUAL_WORDS for token in P.name_tokens(column_name))


def negative_unusual(column_name: str, valid: int, negative: int, just_below: int, just_above: int, code_rows: int,
                     median: float) -> bool:
    """just_below, just_above: rows within NEGATIVE_NEAR_PERCENTAGE% of the
    median on each side of zero (all of them when the median is zero; zero
    itself in neither); code_rows: rows
    with the most common of NEGATIVE_CODES."""
    if not negative or valid < NEGATIVE_MIN_ROWS or median < 0 or (median == 0 and not just_above):
        return False
    if negative * 100 > valid * NEGATIVE_MAX_PERCENTAGE or negatives_are_usual(column_name):
        return False
    is_code = code_rows >= NEGATIVE_CODE_MIN_ROWS and code_rows * 100 >= negative * NEGATIVE_CODE_PERCENTAGE
    smooth = just_above > 0 and just_below * 100 >= just_above * NEGATIVE_SMOOTH_PERCENTAGE
    return is_code or not smooth


def collapse_digits(mask: str) -> str:
    """AA9999 -> AA9: the format without the number of digits."""
    out = []
    for ch in mask:
        if ch != "9" or not out or out[-1] != "9":
            out.append(ch)
    return "".join(out)


def usual_format(column: dict[str, Any]) -> str | None:
    """The format to compare with, from the profile's top formats: the most
    common one, when the formats like it (whatever the number of digits)
    cover MAIN_PATTERN_SHARE percent of the values. None: no check."""
    if (
        column["inferred_type"] in FORMAT_EXCLUDED_TYPES or column.get("validation_type")
        or column.get("numeric_invalid_count") is not None or column.get("date_format_mix")
    ):
        return None
    shares: dict[str, int] = {}
    for entry in column.get("top_patterns") or []:
        key = collapse_digits(entry["pattern"])
        shares[key] = shares.get(key, 0) + int(entry["count"])
    for entry in column.get("top_patterns") or []:
        key = collapse_digits(entry["pattern"])
        if shares[key] * 100 >= P.MAIN_PATTERN_SHARE * column["text_checked_count"]:
            return entry["pattern"] if "9" in key else None
    return None


def is_postal_column(column: dict[str, Any]) -> bool:
    """By type or by name: one bad value is enough to lose the type."""
    return column["inferred_type"] == "Postal Code" or any(
        token in FORMAT_POSTAL_WORDS for token in P.name_tokens(column["name"]))


def unusual_format(usual: str, postal: bool, usual_rows: int, zero_led: int, other: int,
                   other_shape: int) -> list[Any]:
    """[rows, whether the number of digits counts]. usual_rows: rows in the
    usual format; zero_led: those with a number starting with 0; other: rows
    in any other format; other_shape: those that differ in more than the
    number of digits. Placeholders are in none of them."""
    total = usual_rows + other
    if total < FORMAT_MIN_ROWS:
        return [0, None]
    digits = (
        postal or usual.count("9") >= FORMAT_LONG_DIGITS
        or zero_led * 100 >= usual_rows * FORMAT_ZERO_LED_PERCENTAGE
    )
    if digits and 0 < other and other * 100 <= total * FORMAT_MAX_PERCENTAGE:
        return [other, True]
    if 0 < other_shape and other_shape * 100 <= total * FORMAT_MAX_PERCENTAGE:
        return [other_shape, False]
    return [0, None]


def repeated_digits(long: int, short: int, short_values: int, distinct: int, total: int) -> list[int]:
    """[rows, fewest digits counted]. long and short: rows matching the two
    patterns; short_values: distinct short ones; distinct, total: the column's."""
    if (
        short_values and short >= DUMMY_SHORT_MIN_ROWS * short_values
        and short * distinct >= DUMMY_SHORT_FACTOR * total * short_values
    ):
        return [long + short, DUMMY_SHORT_DIGITS]
    return [long, DUMMY_LONG_DIGITS]


def can_have_dummy_numbers(column: dict[str, Any]) -> bool:
    return (
        column.get("numeric_invalid_count") is None and column["inferred_type"] not in FORMAT_EXCLUDED_TYPES
        and (
            P.is_identifier_like(column) or P.is_identity_column(column)
            or column["inferred_type"] in ("Phone Number", "Postal Code")
        )
    )


# ------------------------------------------------- the same tests on a value

def negative_expr(trimmed: pl.Expr) -> pl.Expr:
    number = trimmed.cast(pl.Float64, strict=False)
    return number.is_finite() & (number < 0)


def repeated_digit_expr(trimmed: pl.Expr, digits: int) -> pl.Expr:
    found = trimmed.str.contains(DUMMY_LONG_PATTERN)
    return found | trimmed.str.contains(DUMMY_SHORT_PATTERN) if digits == DUMMY_SHORT_DIGITS else found


def is_stand_in_expr(trimmed: pl.Expr) -> pl.Expr:
    """Placeholders and dummy numbers: they are missing values, not another format."""
    return P.relationship_placeholder_expr(trimmed) | trimmed.str.contains(DUMMY_LONG_PATTERN)


def other_format_expr(mask: pl.Expr, usual: str, digits: bool) -> pl.Expr:
    if digits:
        return mask != usual
    return mask.str.replace_all("9+", "9") != collapse_digits(usual)


# ------------------------------------------------------------------ one column

EMPTY_CHECKS = {
    "negative_count": None, "negative_unusual": None,
    "unusual_format_count": None, "unusual_format_usual": None, "unusual_format_digits": None,
    "repeated_digit_count": 0, "repeated_digit_min": None,
}


def column_checks(values: pl.Series, column: dict[str, Any]) -> dict[str, Any]:
    """The checks of one column; column is its profile entry so far."""
    result = dict(EMPTY_CHECKS)
    if values.dtype != pl.String or not column["text_checked_count"]:
        return result
    usual = usual_format(column)
    negative = column["numeric_invalid_count"] is not None and column["numeric_min"] < 0
    formats = usual is not None and column["distinct_pattern_count"] > 1
    dummies = can_have_dummy_numbers(column)
    v = pl.col("v")
    if negative or formats or dummies:  # only then: it reads every value
        stripped = values.drop_nulls().str.strip_chars().rename("v").to_frame().filter(v != "")

    if column["numeric_invalid_count"] is not None:
        result.update({"negative_count": 0, "negative_unusual": False})
        if negative:
            number = pl.col("d")
            numbers = stripped.select(v.cast(pl.Float64, strict=False).alias("d")).filter(number.is_finite())
            median = float(numbers["d"].median())
            near = number.abs() * 100 <= NEGATIVE_NEAR_PERCENTAGE * median if median else pl.lit(True)
            row = numbers.select(
                (number < 0).sum().alias("negative"),
                (near & (number < 0)).sum().alias("below"),
                (near & (number > 0)).sum().alias("above"),
                pl.max_horizontal([(number == code).sum() for code in NEGATIVE_CODES]).alias("code"),
            ).row(0, named=True)
            result["negative_count"] = int(row["negative"])
            result["negative_unusual"] = negative_unusual(
                column["name"], numbers.height, row["negative"], row["below"], row["above"], row["code"],
                median)

    if usual is not None:
        rows, digits = 0, None
        if formats:
            mask = pl.col("mask")
            masked = stripped.with_columns(P.mask_expr(v).alias("mask"))
            zero_led = masked.filter(mask == usual).select(v.str.contains(FORMAT_ZERO_LED_PATTERN).sum()).item()
            other = masked.filter(mask != usual).filter(~is_stand_in_expr(v))
            rows, digits = unusual_format(
                usual, is_postal_column(column), int((masked["mask"] == usual).sum()), int(zero_led), other.height,
                other.filter(other_format_expr(mask, usual, False)).height)
        result.update({"unusual_format_count": rows, "unusual_format_usual": usual if rows else None,
                       "unusual_format_digits": digits})

    if dummies:
        short = stripped.filter(v.str.contains(DUMMY_SHORT_PATTERN))["v"]
        rows, digits = repeated_digits(
            int(stripped["v"].str.contains(DUMMY_LONG_PATTERN).sum()), len(short), short.n_unique(),
            column["trimmed_distinct_count"], column["text_checked_count"])
        result.update({"repeated_digit_count": rows, "repeated_digit_min": digits})
    return result
