"""Drill-down: the values behind each count of one column.

Computed on request for one column (the Excel route; the browser engine has
the same rules in browser-drilldown.js). Each item uses exactly the condition
of the profile count it explains, so its count equals that count. The
column's decisions (inferred type, validation type, date format, skipped
checks) come from its profile; exact values such as quartiles are recomputed
from the data.

Result: {"column", "rows", "limit", "items": {item_id: {"count", "distinct",
"values": [{"value", "count"}...]}}}. Items with a count of 0 are left out.
Values: count descending, then value; at most DRILL_VALUE_LIMIT, each cut at
DRILL_VALUE_MAX_CHARS characters (marked "truncated": true).
"""
from __future__ import annotations

from datetime import date
from typing import Any

import polars as pl

from backend.app.core import profiler as P

DRILL_VALUE_LIMIT = 20
DRILL_VALUE_MAX_CHARS = 200

EMAIL_VALID = r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$"
PHONE_VALID = r"^\+?[0-9]{7,15}$"


def _id(text: str) -> pl.Expr:
    return pl.lit(text, dtype=pl.String)


def _mask(value: pl.Expr) -> pl.Expr:
    """The format mask of calculate_patterns."""
    return (
        value.str.replace_all(r"\p{N}", "9")
        .str.replace_all(r"\p{M}", "")
        .str.replace_all(r"\p{Lu}", "A")
        .str.replace_all(r"\p{Ll}", "a")
        .str.replace_all(r"[^\P{L}Aa]", "A")
    )


def _collect(frame: pl.DataFrame, item_exprs: list[pl.Expr], items: dict[str, Any],
             extra: tuple[str, ...] = ()) -> None:
    """Group the distinct values of frame (columns v, n) by every item id
    the expressions give (null = not in that item)."""
    if not item_exprs or frame.height == 0:
        return
    tagged = (
        frame.select("v", "n", *extra, pl.concat_list(item_exprs).alias("item"))
        .explode("item")
        .drop_nulls("item")
    )
    if tagged.height == 0:
        return
    grouped = (
        tagged.sort(["n", "v"], descending=[True, False])
        .group_by("item", maintain_order=True)
        .agg(
            pl.col("n").sum().alias("count"),
            pl.len().alias("distinct"),
            pl.struct("v", "n", *extra).head(DRILL_VALUE_LIMIT).alias("values"),
        )
    )
    for row in grouped.iter_rows(named=True):
        values = []
        for entry in row["values"]:
            text = entry["v"]
            shown: dict[str, Any] = {"value": text[:DRILL_VALUE_MAX_CHARS], "count": int(entry["n"])}
            if len(text) > DRILL_VALUE_MAX_CHARS:
                shown["truncated"] = True
            if row["item"] == "not_main_pattern":
                shown["pattern"] = entry["mask"]
                if entry["placeholder"]:
                    shown["placeholder"] = True
            values.append(shown)
        items[row["item"]] = {"count": int(row["count"]), "distinct": int(row["distinct"]), "values": values}


def _trimmed_items(u: pl.DataFrame, trimmed: pl.Series, column: dict[str, Any],
                   items: dict[str, Any]) -> None:
    """Items over trimmed non-blank values (u: v = trimmed value, n = rows)."""
    v = pl.col("v")
    upper = v.str.to_uppercase()
    u = u.with_columns(
        _mask(v).alias("mask"),
        upper.is_in(sorted(P.PLACEHOLDER_VALUES)).alias("placeholder"),
    )
    mask = pl.col("mask")
    exprs: list[pl.Expr] = []

    top_patterns = column.get("top_patterns") or []
    if top_patterns:
        exprs.append(pl.when(mask.is_in([p["pattern"] for p in top_patterns])).then(_id("pattern:") + mask))
    if column.get("main_pattern"):
        exprs.append(pl.when(mask != column["main_pattern"]["pattern"]).then(_id("not_main_pattern")))
    if column.get("character_class_counts"):
        exprs.append(
            pl.when(v.str.contains(r"^[0-9]+$")).then(_id("class:numeric"))
            .when(v.str.contains(r"^[\p{L}\p{M} ]+$")).then(_id("class:alphabetic"))
            .when(v.str.contains(r"^[\p{L}\p{M}\p{N} ]+$") & v.str.contains(r"\p{L}") & v.str.contains(r"\p{N}"))
            .then(_id("class:alphanumeric"))
            .otherwise(_id("class:other"))
        )

    if column.get("placeholder_count"):
        exprs.append(pl.when(pl.col("placeholder")).then(_id("placeholder")))
    if column.get("double_space_count"):
        exprs.append(pl.when(v.str.contains(r"\s{2,}")).then(_id("double_space")))
    if column.get("special_character_count"):
        exprs.append(pl.when(v.str.contains(r"[^\p{L}\p{M}\p{N}\s]")).then(_id("special_character")))
    if column.get("contains_digit_count"):
        exprs.append(pl.when(v.str.contains(r"[0-9]")).then(_id("contains_digit")))
    if column.get("uppercase_count") is not None:
        has_upper, has_lower = v.str.contains(r"\p{Lu}"), v.str.contains(r"\p{Ll}")
        exprs.append(
            pl.when(has_upper & ~has_lower).then(_id("case:upper"))
            .when(has_lower & ~has_upper).then(_id("case:lower"))
            .when(has_upper & has_lower).then(_id("case:mixed"))
        )

    if column.get("invalid_count"):
        if column["validation_type"] == "Email":
            valid = v.str.contains(EMAIL_VALID)
        else:
            valid = v.str.replace_all(r"[\s().-]", "").str.contains(PHONE_VALID)
        exprs.append(pl.when(~valid).then(_id("invalid")))

    if column.get("numeric_invalid_count") is not None:
        numbers = trimmed.cast(pl.Float64, strict=False)
        finite = numbers.filter(numbers.is_finite())
        x = v.cast(pl.Float64, strict=False)
        not_number = x.is_null() | ~x.is_finite()
        if len(finite) == 0:
            # The file changed since it was profiled: no number is left, so
            # there are no quartiles and no outliers (browser: the same).
            exprs.append(pl.when(not_number).then(_id("numeric_invalid")))
        else:
            q1 = float(finite.quantile(0.25, interpolation="linear"))
            q3 = float(finite.quantile(0.75, interpolation="linear"))
            low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
            exprs.append(
                pl.when(not_number).then(_id("numeric_invalid"))
                .when(x < low).then(_id("outlier_low"))
                .when(x > high).then(_id("outlier_high"))
            )

    if column.get("flag_pair"):
        exprs.append(pl.when(~upper.is_in(column["flag_pair"].split("/"))).then(_id("flag_other")))

    _collect(u, exprs, items, extra=("mask", "placeholder"))


def _date_items(u: pl.DataFrame, trimmed: pl.Series, column: dict[str, Any], today: date,
                items: dict[str, Any]) -> None:
    if column.get("inferred_type") not in ("Date", "Datetime") or not column.get("date_format"):
        return
    detected = P.detect_temporal_format(trimmed, column.get("name", ""))
    if detected is None:
        return
    kind, temporal_format = detected
    if P.describe_date_format(temporal_format) != column["date_format"]:
        return
    parsed = P.parse_temporal(u["v"], temporal_format, kind == "Datetime")
    days = parsed if kind == "Date" else parsed.dt.date()
    d = pl.col("d")
    _collect(u.with_columns(days.alias("d")), [
        pl.when(d > today).then(_id("future_date")),
        pl.when((d.dt.year() < 1900) | d.is_in(list(P.DUMMY_DATES))).then(_id("dummy_date")),
        _id("year:") + d.dt.year().cast(pl.String),
    ], items)


def _stored_items(g: pl.DataFrame, column: dict[str, Any], items: dict[str, Any]) -> None:
    """Items over values as stored (g: v = stored value, t = trimmed, n = rows)."""
    v = pl.col("v")
    usable = pl.col("t") != ""
    exprs: list[pl.Expr] = []
    lengths = column.get("length_distribution") or []
    if lengths:
        length = v.str.len_chars()
        exprs.append(pl.when(usable & length.is_in([l["length"] for l in lengths]))
                     .then(_id("length:") + length.cast(pl.String)))
    if column.get("leading_trailing_space_count"):
        exprs.append(pl.when(usable & (v != pl.col("t"))).then(_id("leading_trailing_space")))
    if column.get("non_ascii_count"):
        exprs.append(pl.when(usable & v.str.contains(r"[^\x00-\x7F]")).then(_id("non_ascii")))
    for key, pattern in (("line_break", P.LINE_BREAK_PATTERN),
                         ("non_breaking_space", P.NON_BREAKING_SPACE_PATTERN),
                         ("zero_width", P.ZERO_WIDTH_PATTERN)):
        if column.get(key + "_count"):
            exprs.append(pl.when(v.str.contains(pattern)).then(_id(key)))
    _collect(g, exprs, items)


def drilldown_column(series: pl.Series, column: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    """Every drill-down item of one column; column is its profile entry."""
    result: dict[str, Any] = {
        "column": column.get("name", series.name),
        "rows": len(series),
        "limit": DRILL_VALUE_LIMIT,
        "items": {},
    }
    if series.dtype != pl.String:
        return result
    non_null = series.drop_nulls()
    if len(non_null) == 0:
        return result

    items: dict[str, Any] = result["items"]
    g = (
        non_null.rename("v").value_counts(name="n")
        .with_columns(pl.col("v").str.strip_chars().alias("t"))
    )
    stripped = non_null.str.strip_chars()
    trimmed = stripped.filter(stripped != "")
    u = (
        g.filter(pl.col("t") != "")
        .group_by("t").agg(pl.col("n").sum())
        .rename({"t": "v"})
    )
    if u.height:
        _trimmed_items(u, trimmed, column, items)
        _date_items(u, trimmed, column, today or date.today(), items)
    _stored_items(g, column, items)
    return result


def expected_item_counts(column: dict[str, Any]) -> list[tuple[tuple[str, ...], int]]:
    """The profile counts the items explain: (item ids, count) pairs; the
    counts of the item ids add up to the count."""
    pairs: list[tuple[tuple[str, ...], int]] = []

    def add(count: Any, *item_ids: str) -> None:
        if count is not None:
            pairs.append((item_ids, int(count)))

    for p in column.get("top_patterns") or []:
        add(p["count"], "pattern:" + p["pattern"])
    if column.get("main_pattern"):
        add(column["main_pattern"]["other_count"], "not_main_pattern")
    for entry in column.get("length_distribution") or []:
        add(entry["count"], f"length:{entry['length']}")
    for key, count in (column.get("character_class_counts") or {}).items():
        add(count, "class:" + key)
    for key in ("placeholder", "leading_trailing_space", "double_space", "non_ascii",
                "special_character", "contains_digit", "line_break", "non_breaking_space", "zero_width"):
        add(column.get(key + "_count"), key)
    add(column.get("uppercase_count"), "case:upper")
    add(column.get("lowercase_count"), "case:lower")
    add(column.get("mixed_case_count"), "case:mixed")
    if column.get("validation_type"):
        add(column.get("invalid_count"), "invalid")
    add(column.get("numeric_invalid_count"), "numeric_invalid")
    add(column.get("numeric_outlier_count"), "outlier_low", "outlier_high")
    if column.get("flag_pair"):
        add(column.get("flag_other_count"), "flag_other")
    if column.get("date_format") and column.get("inferred_type") in ("Date", "Datetime"):
        add(column.get("future_date_count"), "future_date")
        add(column.get("dummy_date_count"), "dummy_date")
        for entry in column.get("year_distribution") or []:
            add(entry["count"], f"year:{entry['year']}")
    return pairs
