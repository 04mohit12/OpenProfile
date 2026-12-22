"""Checks that compare two columns row by row: dates in the wrong order, and
codes with an unusual name.

Fixed rules on counts, with the same rules in the browser (frontend/static/
lab/profile-rules.js, "row checks"). Every count is a number of rows of the
file, so Show rows lists exactly the rows that were counted.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl

from backend.app.core import profiler as P

# ---- dates in the wrong order ----------------------------------------------
# "earlier" and "later" are what most rows say. The few rows the other way
# round are reported when two unconnected columns would show many more of them
# (ORDER_CHANCE_FACTOR times), or when they are very rare. Not reported when
# the two dates only overlap (dates_overlap).
ORDER_MAX_COLUMNS = 12
ORDER_MIN_ROWS = 20
ORDER_MAX_PERCENTAGE = 8
ORDER_CHANCE_FACTOR = 4
ORDER_RARE_PER_1000 = 5
# Overlap: the rows shortly before are part of the same spread as the rows
# shortly after, so there are more than ORDER_OVERLAP_PERCENTAGE as many, and
# fewer than ORDER_OVERLAP_FACTOR times as many. One or two rows
# say little about a spread: they need ORDER_OVERLAP_FEW_PERCENTAGE.
ORDER_OVERLAP_MIN_ROWS = 3
ORDER_OVERLAP_FEW_PERCENTAGE = 15
ORDER_OVERLAP_PERCENTAGE = 5
ORDER_OVERLAP_FACTOR = 4
# A plan is not a fact: things can happen before or after the planned date.
ORDER_PLAN_WORDS = ("planned", "plan", "expected", "exp", "due", "estimated", "est", "eta", "target", "scheduled",
                    "schedule", "promised", "promise", "forecast", "committed", "requested", "required")
ORDER_OUTCOME_WORDS = ("actual", "delivered", "delivery", "paid", "payment", "received", "receipt", "completed",
                       "completion", "closed", "closing", "finished", "end", "returned", "shipped", "settled", "resolved")

# ---- a code with an unusual name -------------------------------------------
# Only codes with one clear usual name are used: ODD_MIN_CODE_ROWS rows, and
# ODD_USUAL_PERCENTAGE of them with that name.
ODD_MIN_ROWS = 30
ODD_MAX_CODES = 2_000
ODD_MIN_CODE_ROWS = 5
ODD_USUAL_PERCENTAGE = 80
# The rows with another name: few of all rows, and few beside the rows that
# would be wrong if the most common name were expected everywhere.
ODD_MAX_PERCENTAGE = 5
ODD_EVIDENCE_FACTOR = 10
# A first look at the first REL_SAMPLE_ROWS distinct rows; twice as many
# exceptions are allowed there.
ODD_SAMPLE_SLACK = 2
# Words that say what kind of column it is, not what it is about: region_cd
# and region_nm are the code and the name of the same thing.
PAIR_KIND_WORDS = ("code", "cd", "id", "no", "num", "number", "key", "ref", "name", "nm", "desc", "description",
                   "type", "of", "the")
PAIR_NAME_WORDS = ("name", "nm", "desc", "description")

ROW_CHECK_LIMIT = 20

BEFORE = "before:"     # Show rows items: before:<earlier column>
ODD_FOR = "odd_for:"   # odd_for:<code column>

TEMPORAL_FORMATS = {P.describe_date_format(f): f
                    for f in (*P.DATE_FORMATS, *P.DATETIME_FORMATS, P.COMPACT_DATE_FORMAT)}


# ------------------------------------------------------------------ decisions

def may_come_early(earlier: str, later: str) -> bool:
    """True when the names say that either order is normal: a planned date
    beside the date it really happened."""
    first, second = P.name_tokens(earlier), P.name_tokens(later)

    def has(tokens: list[str], words: tuple[str, ...]) -> bool:
        return any(token in words for token in tokens)

    if has(first, ORDER_PLAN_WORDS):
        return not has(second, ORDER_PLAN_WORDS)
    return has(second, ORDER_PLAN_WORDS) and has(first, ORDER_OUTCOME_WORDS)


def chance_reversed(earlier: dict[int, int], later: dict[int, int]) -> int:
    """Rows per day of each column -> how many of all (earlier, later) row
    pairs have the later column's day first."""
    if not earlier or not later:
        return 0
    days = np.array(sorted(later), dtype=np.int64)
    before = np.concatenate(([0], np.cumsum([later[int(day)] for day in days], dtype=np.int64)))
    first = np.fromiter(earlier.keys(), np.int64, len(earlier))
    rows = np.fromiter(earlier.values(), np.int64, len(earlier))
    return int((rows * before[np.searchsorted(days, first)]).sum())


def date_order_unusual(rows: int, reverse: int, chance: int, earlier_rows: int, later_rows: int) -> bool:
    if rows < ORDER_MIN_ROWS or not reverse or reverse * 100 > rows * ORDER_MAX_PERCENTAGE:
        return False
    return (reverse * 1000 <= rows * ORDER_RARE_PER_1000
            or chance * rows >= ORDER_CHANCE_FACTOR * reverse * earlier_rows * later_rows)


def dates_overlap(just_before: int, just_after: int) -> bool:
    """just_before: rows the wrong way round by no more than the middle such
    gap; just_after: rows the usual way round by no more than that."""
    least = ORDER_OVERLAP_PERCENTAGE if just_before >= ORDER_OVERLAP_MIN_ROWS else ORDER_OVERLAP_FEW_PERCENTAGE
    return (just_before * 100 > just_after * least
            and just_before < just_after * ORDER_OVERLAP_FACTOR)


def same_thing(code: str, name: str) -> bool:
    """True when the names share a word that is not a kind of column."""
    return bool(set(P.name_tokens(code)) & set(P.name_tokens(name)) - set(PAIR_KIND_WORDS))


def checks_its_code(code: str, name: str) -> bool:
    """True when "code" is really the name (region_nm) and "name" its code
    (region_cd): a wrong name would be reported as a wrong code."""
    def is_name(column: str) -> bool:
        return any(token in PAIR_NAME_WORDS for token in P.name_tokens(column))
    return is_name(code) and not is_name(name) and same_thing(code, name)


def odd_unusual(c: dict[str, int]) -> bool:
    return (c["rows"] >= ODD_MIN_ROWS and c["odd"] > 0
            and c["other"] * 100 <= c["rows"] * ODD_MAX_PERCENTAGE
            and c["other"] * ODD_EVIDENCE_FACTOR <= c["rows"] - c["top"])


def odd_possible(c: dict[str, int]) -> bool:
    """On the first rows: worth counting on every row."""
    return (c["rows"] >= ODD_MIN_ROWS
            and c["other"] * 100 <= c["rows"] * ODD_MAX_PERCENTAGE * ODD_SAMPLE_SLACK
            and c["other"] * ODD_EVIDENCE_FACTOR <= (c["rows"] - c["top"]) * ODD_SAMPLE_SLACK)


def can_be_paired(column: dict[str, Any], row_count: int) -> bool:
    return P.can_be_determinant(column, row_count) and column["inferred_type"] not in ("Date", "Datetime")


def can_be_code(column: dict[str, Any], row_count: int) -> bool:
    filled = row_count - column["null_count"] - column["blank_count"]
    values = column["trimmed_distinct_count"] or 0
    return (can_be_paired(column, row_count) and values <= ODD_MAX_CODES
            and values * ODD_MIN_CODE_ROWS <= filled)


# --------------------------------------------------------------------- counts

def pair_counts(a: pl.Series, b: pl.Series, weights: np.ndarray | None = None) -> dict[str, int]:
    """weights: rows of the file each entry stands for (default 1).
    Rows with both values; rows whose b is not the most common one for
    their a (other), of these the rows of an a with one clear usual b (odd);
    rows with the most common b (top)."""
    both = (a.is_not_null() & b.is_not_null()).to_numpy()
    x = np.unique(a.to_numpy()[both], return_inverse=True)[1].astype(np.int64)
    y = np.unique(b.to_numpy()[both], return_inverse=True)[1].astype(np.int64)
    if not len(x):
        return {"rows": 0, "other": 0, "odd": 0, "top": 0}
    width = int(y.max()) + 1
    pairs, at = np.unique(x * width + y, return_inverse=True)
    weight = np.ones(len(x), dtype=np.int64) if weights is None else weights[both]
    # float sums of whole numbers: exact far beyond any row count
    counts = np.bincount(at, weights=weight).astype(np.int64)
    starts = np.flatnonzero(np.diff(pairs // width, prepend=-1))
    totals = np.add.reduceat(counts, starts)
    usual = np.maximum.reduceat(counts, starts)
    clear = (totals >= ODD_MIN_CODE_ROWS) & (usual * 100 >= totals * ODD_USUAL_PERCENTAGE)
    return {"rows": int(totals.sum()), "other": int((totals - usual).sum()), "odd": int((totals - usual)[clear].sum()),
            "top": int(np.bincount(y, weights=weight).max())}


def rows_each(df: pl.DataFrame, distinct: pl.DataFrame) -> np.ndarray:
    """How many rows of df each row of distinct stands for."""
    counts = df.hash_rows().alias("h").to_frame().group_by("h").len()
    kept = distinct.hash_rows().alias("h").to_frame().join(counts, on="h", how="left", maintain_order="left")
    return kept["len"].fill_null(1).to_numpy().astype(np.int64)


def odd_rows(a: pl.Series, b: pl.Series) -> pl.Series:
    """The rows counted as odd, as true/false per row."""
    pairs = pl.DataFrame({"a": a, "b": b}).with_row_index("r")
    counts = pairs.drop_nulls().group_by("a", "b").agg(pl.len().alias("n"))
    codes = counts.group_by("a").agg(pl.col("n").sum().alias("total"), pl.col("n").max().alias("usual")).filter(
        (pl.col("total") >= ODD_MIN_CODE_ROWS)
        & (pl.col("usual").cast(pl.Int64) * 100 >= pl.col("total").cast(pl.Int64) * ODD_USUAL_PERCENTAGE))
    odd = counts.join(codes, on="a").filter(pl.col("n") < pl.col("usual"))
    rows = pairs.join(odd, on=["a", "b"], how="semi")["r"]
    return pairs["r"].is_in(rows.implode())


def trimmed_text(series: pl.Series) -> pl.Series:
    return series.cast(pl.String).str.strip_chars()


def pair_text(series: pl.Series) -> pl.Series:
    """The values compared for codes and names: trimmed; blank, placeholder
    and dummy values are missing (as in the relationships)."""
    x = pl.col("x")
    return pl.DataFrame({"x": trimmed_text(series)}).select(
        pl.when((x != "") & ~P.relationship_placeholder_expr(x).fill_null(False)).then(x).alias("x"))["x"]


def is_dated(column: dict[str, Any]) -> bool:
    return column["inferred_type"] in ("Date", "Datetime") and column.get("date_format") in TEMPORAL_FORMATS


def parsed_dates(series: pl.Series, column: dict[str, Any]) -> pl.Series:
    """The dates of the column; missing and dummy dates are null."""
    with_time = column["inferred_type"] == "Datetime"
    parsed = P.parse_temporal(trimmed_text(series), TEMPORAL_FORMATS[column["date_format"]], with_time).alias("d")
    d = pl.col("d")
    day = d.dt.date() if with_time else d
    return parsed.to_frame().select(
        pl.when((day.dt.year() >= 1900) & ~day.is_in(list(P.DUMMY_DATES))).then(d).alias("d"))["d"]


def comparable_dates(a: pl.Series, b: pl.Series) -> tuple[pl.Series, pl.Series]:
    """With the time only when both columns have one."""
    if a.dtype == b.dtype:
        return a, b
    return (a.dt.date() if a.dtype != pl.Date else a), (b.dt.date() if b.dtype != pl.Date else b)


def gaps_around_zero(earlier: pl.Series, later: pl.Series) -> tuple[int, int]:
    """The rows just before and just after each other (dates_overlap)."""
    gap = (later - earlier).drop_nulls().to_physical()
    before = (-gap.filter(gap < 0)).sort()
    middle = before[(len(before) - 1) // 2]
    return int((before <= middle).sum()), int(((gap > 0) & (gap <= middle)).sum())


def rows_per_day(dates: pl.Series) -> dict[int, int]:
    days = dates.drop_nulls()
    if days.dtype != pl.Date:
        days = days.dt.date()
    counts = days.to_physical().alias("day").to_frame().group_by("day").len()
    return dict(counts.iter_rows())


# --------------------------------------------------------------------- checks

def date_order(df: pl.DataFrame, columns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    dated = [c for c in columns if is_dated(c)][:ORDER_MAX_COLUMNS]
    if len(dated) < 2:
        return []
    dates = {c["name"]: parsed_dates(df[c["name"]], c) for c in dated}
    per_day: dict[str, dict[int, int]] = {}
    names = list(dates)
    found = []
    for j, second in enumerate(names):
        for first in names[:j]:
            a, b = comparable_dates(dates[first], dates[second])
            rows = int((a.is_not_null() & b.is_not_null()).sum())
            less, more = int((a < b).sum()), int((b < a).sum())
            earlier, later, reverse = (first, second, more) if less >= more else (second, first, less)
            if not reverse or reverse * 100 > rows * ORDER_MAX_PERCENTAGE or may_come_early(earlier, later):
                continue
            for name in (earlier, later):
                if name not in per_day:
                    per_day[name] = rows_per_day(dates[name])
            x, y = per_day[earlier], per_day[later]
            if not date_order_unusual(rows, reverse, chance_reversed(x, y), sum(x.values()), sum(y.values())):
                continue
            if not dates_overlap(*gaps_around_zero(*((a, b) if earlier == first else (b, a)))):
                found.append({"earlier": earlier, "later": later, "rows": reverse, "checked_rows": rows})
    return found[:ROW_CHECK_LIMIT]


def one_value_per(df: pl.DataFrame, columns: list[dict[str, Any]], distinct: pl.DataFrame, values: pl.DataFrame,
                  searched: list[str]) -> list[dict[str, Any]]:
    """distinct: the distinct rows of df; values: the considered columns of the distinct rows, missing values
    as null; searched: these columns without copies of another column."""
    by_name = {c["name"]: c for c in columns}
    paired = [n for n in searched if can_be_paired(by_name[n], df.height)]
    # codes first: a wrong name is then found by its code, not by another name
    codes = sorted((n for n in paired if can_be_code(by_name[n], df.height)),
                   key=lambda n: not P.is_identifier_like(by_name[n]))
    if not codes or len(paired) < 2:
        return []
    first = values.head(P.REL_SAMPLE_ROWS)
    first = first.select(pl.col(n).cast(pl.String).rank("dense") for n in paired)
    weights = rows_each(df, distinct.head(P.REL_SAMPLE_ROWS)) if distinct.height < df.height else None
    everything = values.height <= P.REL_SAMPLE_ROWS
    texts: dict[str, pl.Series] = {}
    found: list[dict[str, Any]] = []
    named: set[str] = set()
    # the code and the name of the same thing first
    for same in (True, False):
        for code, name in ((c, n) for c in codes for n in paired if n != c and same_thing(c, n) == same):
            if code in named or name in named or checks_its_code(code, name) or not may_be_name(by_name[code], by_name[name], df.height):
                continue
            counts = pair_counts(first[code], first[name], weights)
            if not everything:
                if not odd_possible(counts):
                    continue
                for n in (code, name):
                    if n not in texts:
                        texts[n] = pair_text(df[n]).rank("dense")
                counts = pair_counts(texts[code], texts[name])
            if odd_unusual(counts):
                found.append({"code": code, "name": name, "rows": counts["odd"], "checked_rows": counts["rows"]})
                named.add(name)
    return found[:ROW_CHECK_LIMIT]


def may_be_name(code: dict[str, Any], name: dict[str, Any], row_count: int) -> bool:
    """Not more values than one per code and one per allowed exception, and
    not something that changes for a person or an account (their city)."""
    return ((name["trimmed_distinct_count"] - code["trimmed_distinct_count"]) * 100 <= row_count * ODD_MAX_PERCENTAGE
            and not P.is_tendency(code, name) and not P.is_tendency(name, code))


def row_checks(df: pl.DataFrame, columns: list[dict[str, Any]],
               searched: tuple[pl.DataFrame, pl.DataFrame, list[str]] | None) -> dict[str, Any]:
    """searched: the distinct rows, and the values and columns the relationships were searched on."""
    return {
        "date_order": date_order(df, columns),
        "one_value_per": one_value_per(df, columns, *searched) if searched else [],
    }


def partner_column(item: str | None) -> str | None:
    """The other column named by a Show rows item, if it is a check on two."""
    return next((item[len(kind):] for kind in (BEFORE, ODD_FOR) if item and item.startswith(kind)), None)


def flagged_rows(df: pl.DataFrame, column: dict[str, Any], item: str, partner: dict[str, Any] | None) -> pl.Series:
    """Show rows: true for the rows of one check. partner: the profile of the
    other column named by the item."""
    kind = BEFORE if item.startswith(BEFORE) else ODD_FOR
    other = partner_column(item)
    if partner is None or partner.get("name") != other or other not in df.columns:
        raise ValueError(f"Column '{other}' was not found.")
    if kind == ODD_FOR:
        return odd_rows(pair_text(df[other]), pair_text(df[column["name"]]))
    if not is_dated(column) or not is_dated(partner):
        raise ValueError("Both columns must be dates.")
    first, second = comparable_dates(parsed_dates(df[other], partner), parsed_dates(df[column["name"]], column))
    return (second < first).fill_null(False)
