import polars as pl
import pytest

from backend.app.core.profiler import profile_dataframe


def test_basic_column_statistics():
    df = pl.DataFrame(
        {
            "name": ["A", "B", "A", None],
            "age": [20, 30, 20, 40],
        }
    )

    result = profile_dataframe(df)

    assert result["total_rows"] == 4
    assert result["total_columns"] == 2

    name = next(c for c in result["columns"] if c["name"] == "name")

    assert name["null_count"] == 1
    assert name["distinct_count"] == 2
    assert name["duplicate_value_count"] == 1
    assert name["blank_count"] == 0
    assert name["min_length"] == 1
    assert name["max_length"] == 1
    assert name["avg_length"] == 1.0


def test_blank_strings_and_nulls():
    df = pl.DataFrame({"city": ["Chennai", "", "  ", None]})

    result = profile_dataframe(df)
    city = result["columns"][0]

    assert city["null_count"] == 1
    assert city["blank_count"] == 2
    assert city["distinct_count"] == 3


def test_empty_dataframe():
    result = profile_dataframe(pl.DataFrame())

    assert result["total_rows"] == 0
    assert result["total_columns"] == 0
    assert result["columns"] == []

def test_constant_column_detection():
    df = pl.DataFrame({"status": ["ACTIVE", "ACTIVE", "ACTIVE"]})
    result = profile_dataframe(df)
    column = result["columns"][0]

    assert column["is_constant"] is True
    assert column["is_empty"] is False
    assert column["distinct_count"] == 1


def test_empty_column_detection():
    df = pl.DataFrame({"value": [None, None, None]})
    result = profile_dataframe(df)
    column = result["columns"][0]

    assert column["is_empty"] is True
    assert column["is_constant"] is False
    assert column["null_count"] == 3
    assert column["completeness_percentage"] == 0.0


def test_quality_percentages():
    df = pl.DataFrame({"city": ["Chennai", "", "  ", None]})
    result = profile_dataframe(df)
    column = result["columns"][0]

    assert column["completeness_percentage"] == 25.0
    assert column["blank_percentage"] == 50.0
    assert column["distinct_percentage"] == 25.0


def test_mixed_numeric_and_text_values_are_preserved():
    df = pl.DataFrame(
        {"zipcode": ["600001", "600002", "Unknown", None]}
    )

    result = profile_dataframe(df)
    column = result["columns"][0]

    assert column["total_rows"] == 4
    assert column["null_count"] == 1
    assert column["distinct_count"] == 3


def test_infer_integer_type():
    df = pl.DataFrame({"age": ["20", "30", "40"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Integer"


def test_infer_decimal_type():
    df = pl.DataFrame({"price": ["10.5", "20.75", "30.0"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Decimal"


def test_infer_boolean_type():
    df = pl.DataFrame({"active": ["true", "false", "true"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Boolean"


def test_infer_date_type():
    df = pl.DataFrame({"date": ["2026-10-10", "2026-10-11"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Date"


def test_infer_datetime_type():
    df = pl.DataFrame(
        {"created_at": ["2026-10-10 09:30:00", "2026-10-11 10:45:00"]}
    )
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Datetime"


def test_infer_mixed_values_as_string():
    df = pl.DataFrame({"zipcode": ["600001", "600002", "Unknown"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "String"


def test_infer_day_first_date_type():
    df = pl.DataFrame(
        {"birth_date": ["01-01-1970", "15-05-1990", "31-12-2020"]}
    )
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Date"


def test_infer_slash_separated_date_type():
    df = pl.DataFrame(
        {"birth_date": ["15/05/1990", "31/12/2020"]}
    )
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Date"


def test_phone_number_column_is_not_treated_as_integer():
    df = pl.DataFrame(
        {"Mobile": ["9811110443", "9820324286", "9268880303"]}
    )
    column = profile_dataframe(df)["columns"][0]

    assert column["inferred_type"] == "Phone Number"


def test_postal_code_detection():
    df = pl.DataFrame({"zipcode": ["060001", "060002", "060003"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Postal Code"


def test_identifier_detection():
    df = pl.DataFrame({"customer_id": ["10001", "10002", "10003"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Identifier"


def test_age_remains_integer():
    df = pl.DataFrame({"age": ["20", "30", "40"]})
    column = profile_dataframe(df)["columns"][0]
    assert column["inferred_type"] == "Integer"


def test_email_validation():
    df = pl.DataFrame({
        "email": [
            "mohit@example.com",
            "invalid-email",
            "user@test.org",
            "",
            None,
        ]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["validation_type"] == "Email"
    assert column["valid_count"] == 2
    assert column["invalid_count"] == 1
    assert column["validity_percentage"] == 66.67


def test_phone_validation():
    df = pl.DataFrame({
        "Mobile": [
            "9876543210",
            "98765",
            "+919876543210",
            None,
            "",
        ]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["validation_type"] == "Phone Number"
    assert column["valid_count"] == 2
    assert column["invalid_count"] == 1
    assert column["validity_percentage"] == 66.67



def test_unrelated_column_has_no_format_validation():
    df = pl.DataFrame({"age": ["20", "30", "40"]})

    column = profile_dataframe(df)["columns"][0]

    assert column["validation_type"] is None
    assert column["valid_count"] is None
    assert column["invalid_count"] is None
    assert column["validity_percentage"] is None


def test_numeric_statistics_for_string_column():
    df = pl.DataFrame({
        "amount": ["10", "20", "30", "40"]
    })

    column = profile_dataframe(df)["columns"][0]

    # Existing type inference should remain intact.
    assert column["inferred_type"] == "Integer"

    # These fields will be added by our numeric profiling enhancement.
    assert column["numeric_min"] == 10.0
    assert column["numeric_max"] == 40.0
    assert column["numeric_mean"] == 25.0
    assert column["numeric_median"] == 25.0


def test_numeric_statistics_with_invalid_values():
    df = pl.DataFrame({
        "amount": ["10", "20", "not-a-number", "30", "20", None]
    })

    column = profile_dataframe(df)["columns"][0]

    # Numeric statistics should use successfully parsed values only.
    assert column["numeric_min"] == 10.0
    assert column["numeric_max"] == 30.0
    assert column["numeric_mean"] == 20.0
    assert column["numeric_median"] == 20.0

    # Invalid values must be reported separately from actual nulls.
    assert column["numeric_invalid_count"] == 1
    assert column["null_count"] == 1


def test_numeric_statistics_do_not_convert_identifiers():
    df = pl.DataFrame({
        "customer_id": ["001", "002", "003"]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["inferred_type"] == "Identifier"

    # Identifier values must not be treated as numeric measures.
    assert column["numeric_min"] is None
    assert column["numeric_max"] is None



def test_numeric_statistics_detect_iqr_outliers():
    df = pl.DataFrame({
        "amount": [
            "10", "11", "12", "13", "14",
            "15", "16", "17", "18", "1000",
        ]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["numeric_q1"] is not None
    assert column["numeric_q3"] is not None
    assert column["numeric_iqr"] is not None
    assert column["numeric_outlier_count"] == 1


def test_numeric_statistics_no_outliers():
    df = pl.DataFrame({
        "amount": ["10", "11", "12", "13", "14"]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["numeric_outlier_count"] == 0


def test_identifiers_have_no_numeric_outlier_statistics():
    df = pl.DataFrame({
        "customer_id": ["001", "002", "003"]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["numeric_q1"] is None
    assert column["numeric_q3"] is None
    assert column["numeric_iqr"] is None
    assert column["numeric_outlier_count"] is None



def test_blank_values_are_separate_from_null_values():
    import polars as pl

    from backend.app.core.profiler import profile_dataframe

    df = pl.DataFrame(
        {
            "city": [
                "Chennai",
                "",
                "   ",
                None,
            ]
        }
    )

    result = profile_dataframe(df)
    column = result["columns"][0]

    assert column["total_rows"] == 4
    assert column["null_count"] == 1
    assert column["blank_count"] == 2
    assert column["filled_count"] == 3
    assert column["completeness_percentage"] == 25.0


def test_text_columns_do_not_report_numeric_invalid_values():
    import polars as pl

    from backend.app.core.profiler import profile_dataframe

    df = pl.DataFrame(
        {
            "city": ["Chennai", "Mumbai", "Delhi"],
            "email": [
                "arun@example.com",
                "devi@example.com",
                "farah@example.com",
            ],
        }
    )

    result = profile_dataframe(df)
    columns = {column["name"]: column for column in result["columns"]}

    for name in ("city", "email"):
        column = columns[name]

        assert column["inferred_type"] == "String"
        assert column["numeric_min"] is None
        assert column["numeric_max"] is None
        assert column["numeric_invalid_count"] is None
        assert column["numeric_outlier_count"] is None


def test_duplicate_count_excludes_nulls():
    df = pl.DataFrame({
        "value": ["A", "A", "B", None]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["null_count"] == 1
    assert column["filled_count"] == 3
    assert column["distinct_count"] == 2
    assert column["duplicate_value_count"] == 1


def test_top_values_exclude_actual_nulls():
    df = pl.DataFrame({
        "email": [
            "arun@example.com",
            "NULL",
            "N/A",
            None,
            "arun@example.com",
        ]
    })

    column = profile_dataframe(df)["columns"][0]
    top_values = column["top_values"]

    assert sum(item["count"] for item in top_values) == 4
    assert any(
        item["value"] == "NULL" and item["count"] == 1
        for item in top_values
    )
    assert any(
        item["value"] == "N/A" and item["count"] == 1
        for item in top_values
    )
    assert not any(item["value"] == "None" for item in top_values)


def test_completeness_excludes_nulls_and_whitespace():
    df = pl.DataFrame({
        "phone": ["9876543210", "1234567890", "   ", None]
    })

    column = profile_dataframe(df)["columns"][0]

    assert column["null_count"] == 1
    assert column["blank_count"] == 1
    assert column["completeness_percentage"] == 50.0


def test_mixed_decimal_column_reports_type_and_invalid_value():
    df = pl.DataFrame({
        "amount": [
            "120.50",
            "45.00",
            "invalid",
            "99.00",
            "-5.00",
        ]
    })

    column = profile_dataframe(df)["columns"][0]

    # Current behavior: mixed numeric/text values remain String.
    assert column["inferred_type"] == "String"

    # Numeric profiling should still identify valid and invalid values.
    assert column["numeric_min"] == -5.0
    assert column["numeric_max"] == 120.5
    assert column["numeric_invalid_count"] == 1


@pytest.mark.parametrize(
    "column_name",
    ["amount_paid", "is_paid", "valid", "android", "liquid", "grid"],
)
def test_words_ending_in_id_are_not_identifiers(column_name):
    df = pl.DataFrame({column_name: ["10.5", "20.0", "30.25"]})
    column = profile_dataframe(df)["columns"][0]

    assert column["inferred_type"] != "Identifier"


def test_boolean_column_with_id_like_suffix_is_boolean():
    df = pl.DataFrame({"is_paid": ["yes", "no", "yes"]})
    column = profile_dataframe(df)["columns"][0]

    assert column["inferred_type"] == "Boolean"


@pytest.mark.parametrize(
    "column_name",
    ["CustomerID", "customer-id", "Customer ID", "id", "uuid"],
)
def test_identifier_names_in_other_formats(column_name):
    df = pl.DataFrame({column_name: ["A1", "B2", "C3"]})
    column = profile_dataframe(df)["columns"][0]

    assert column["inferred_type"] == "Identifier"

# ------------------------------------------------------------
# Text quality checks
# ------------------------------------------------------------

def _column(values, name="value"):
    return profile_dataframe(pl.DataFrame({name: values}))["columns"][0]


def test_text_quality_whitespace_checks():
    column = _column(
        ["ARUN KUMAR", "  DEVI", "FARAH  KHAN", "RAVI ", "", None],
        "name",
    )

    # Nulls and blank strings are excluded from text checks.
    assert column["text_checked_count"] == 4
    assert column["leading_trailing_space_count"] == 2
    assert column["double_space_count"] == 1


def test_text_quality_case_and_digit_checks():
    column = _column(["CHENNAI", "chennai", "Chennai", "600001A"], "city")

    assert column["uppercase_count"] == 2
    assert column["lowercase_count"] == 1
    assert column["mixed_case_count"] == 1
    assert column["contains_digit_count"] == 1


def test_text_quality_special_and_non_ascii_characters():
    column = _column(["O'NEIL", "JOSÉ", "ABC", "A&B"], "name")

    # Accented letters are letters, not special characters.
    assert column["special_character_count"] == 2
    assert column["non_ascii_count"] == 1


def test_text_quality_placeholder_values():
    column = _column(
        ["N/A", "null", "Chennai", " NA ", "-", "Unknown", "N/A"],
        "city",
    )

    assert column["placeholder_count"] == 6
    placeholders = {item["value"]: item["count"] for item in column["placeholder_values"]}
    assert placeholders["N/A"] == 2
    assert placeholders["null"] == 1


def test_zero_is_not_a_placeholder():
    column = _column(["0", "5", "10"], "quantity")

    assert column["placeholder_count"] == 0
    assert column["placeholder_values"] == []


def test_numeric_columns_skip_character_checks():
    column = _column(["-5.00", "10.50", " 7.25"], "amount")

    assert column["inferred_type"] == "Decimal"
    # Signs and decimal points are not special characters for numbers.
    assert column["special_character_count"] is None
    assert column["uppercase_count"] is None
    # Whitespace still matters for numeric text.
    assert column["leading_trailing_space_count"] == 1


def test_empty_column_text_checks():
    column = _column([None, None], "value")

    assert column["text_checked_count"] == 0
    assert column["leading_trailing_space_count"] == 0
    assert column["placeholder_count"] == 0
    assert column["special_character_count"] is None


# ------------------------------------------------------------
# Uniqueness and value frequency
# ------------------------------------------------------------

def test_distinct_counts_after_trimming_and_ignoring_case():
    column = _column(["Chennai", " Chennai", "CHENNAI", "Delhi", None, ""], "city")

    assert column["trimmed_distinct_count"] == 3
    assert column["case_insensitive_distinct_count"] == 2
    # " Chennai" merges with "Chennai" once spaces are trimmed.
    assert column["whitespace_variant_count"] == 1
    # "CHENNAI" merges with "Chennai" once case is ignored.
    assert column["case_variant_count"] == 1


def test_candidate_key_requires_complete_unique_values():
    assert _column(["1", "2", "3"], "customer_id")["is_candidate_key"] is True
    assert _column(["1", "2", "2"], "customer_id")["is_candidate_key"] is False
    assert _column(["1", "2", None], "customer_id")["is_candidate_key"] is False
    assert _column(["1", "2", " "], "customer_id")["is_candidate_key"] is False


def test_top_values_include_percentage_of_rows():
    column = _column(["A", "A", "B", None], "grade")

    top = {item["value"]: item for item in column["top_values"]}
    assert top["A"]["count"] == 2
    assert top["A"]["percentage"] == 50.0
    assert top["B"]["percentage"] == 25.0


def test_low_cardinality_columns_list_every_value():
    values = [f"CODE{i:02d}" for i in range(15)] * 2
    column = _column(values, "code")

    assert column["all_values_listed"] is True
    assert len(column["top_values"]) == 15


def test_high_cardinality_columns_list_top_ten():
    values = [f"V{i:02d}" for i in range(30)]
    column = _column(values, "code")

    assert column["all_values_listed"] is False
    assert len(column["top_values"]) == 10


def test_candidate_key_rejects_values_that_differ_only_by_spaces():
    column = _column(["1", " 1", "2"], "customer_id")

    assert column["is_candidate_key"] is False


# ------------------------------------------------------------
# Date analysis
# ------------------------------------------------------------

def test_date_statistics_range_future_and_dummy_dates():
    column = _column(
        ["2020-01-15", "2021-06-30", "2999-01-01", "0001-01-01", None],
        "created_on",
    )

    assert column["inferred_type"] == "Date"
    assert column["date_format"] == "YYYY-MM-DD"
    assert column["date_min"] == "0001-01-01"
    assert column["date_max"] == "2999-01-01"
    assert column["future_date_count"] == 1
    assert column["dummy_date_count"] == 1
    assert column["date_format_ambiguous"] is False


def test_common_dummy_dates_are_flagged():
    column = _column(["1900-01-01", "9999-12-31", "2020-05-05"], "start_date")

    assert column["dummy_date_count"] == 2


def test_ambiguous_day_month_dates_are_flagged():
    column = _column(["01/02/2020", "03/04/2021"], "join_date")

    assert column["inferred_type"] == "Date"
    assert column["date_format"] == "DD/MM/YYYY"
    assert column["date_format_ambiguous"] is True


def test_unambiguous_day_first_dates_are_not_flagged():
    column = _column(["25/12/2020", "01/02/2020"], "join_date")

    assert column["date_format"] == "DD/MM/YYYY"
    assert column["date_format_ambiguous"] is False


def test_datetime_statistics():
    column = _column(
        ["2026-10-10 09:30:00", "2026-10-11 10:45:00"],
        "created_at",
    )

    assert column["inferred_type"] == "Datetime"
    assert column["date_min"] == "2026-10-10 09:30:00"
    assert column["date_max"] == "2026-10-11 10:45:00"
    assert column["future_date_count"] == 0


def test_non_date_columns_have_no_date_statistics():
    column = _column(["Chennai", "Delhi"], "city")

    assert column["date_min"] is None
    assert column["date_format"] is None
    assert column["future_date_count"] is None


# ------------------------------------------------------------
# Patterns
# ------------------------------------------------------------

def test_character_class_breakdown():
    column = _column(["600001", "ABC", "AB12", "A-1", "JOHN SMITH"], "code")

    assert column["character_class_counts"] == {
        "numeric": 1,
        "alphabetic": 2,
        "alphanumeric": 1,
        "other": 1,
    }


def test_pattern_masks():
    column = _column(["AAZCS5796D", "ABCDE1234F", "abc12", "ABCDE1234F"], "pan")

    top = column["top_patterns"][0]
    assert top["pattern"] == "AAAAA9999A"
    assert top["count"] == 3
    assert top["percentage"] == 75.0
    assert column["distinct_pattern_count"] == 2
    assert column["top_patterns"][1]["pattern"] == "aaa99"


def test_length_distribution():
    column = _column(["123456789"] * 3 + ["12345678"], "account_no")

    assert column["length_distribution"] == [
        {"length": 9, "count": 3, "percentage": 75.0},
        {"length": 8, "count": 1, "percentage": 25.0},
    ]
    assert column["distinct_length_count"] == 2


def test_patterns_ignore_nulls_and_blanks():
    column = _column(["AB1", None, "  ", "CD2"], "code")

    assert column["character_class_counts"]["alphanumeric"] == 2
    assert column["top_patterns"] == [
        {"pattern": "AA9", "count": 2, "percentage": 100.0}
    ]


def test_main_pattern_when_one_mask_covers_80_percent_or_more():
    # 8 of 10 non-blank values share 999999; nulls and blanks are not counted.
    values = ["110001"] * 6 + ["560034"] * 2 + ["MMM33444", "N/A", None, "  "]
    column = _column(values, "pin")

    assert column["main_pattern"] == {
        "pattern": "999999",
        "percentage": 80.0,
        "other_count": 2,
        "other_patterns": 2,
    }


def test_no_main_pattern_below_80_percent_or_when_every_value_matches():
    below = _column(["110001"] * 79 + ["AB"] * 21, "pin")
    every = _column(["110001", "560034"], "pin")
    empty = _column([None, " "], "pin")

    assert below["main_pattern"] is None
    assert every["main_pattern"] is None
    assert empty["main_pattern"] is None


def test_main_pattern_share_is_a_named_constant():
    from backend.app.core import profiler

    assert profiler.MAIN_PATTERN_SHARE == 80
    top = [{"pattern": "99", "count": 4, "percentage": 80.0}]
    assert profiler.main_pattern(top, 5, 2) == {
        "pattern": "99", "percentage": 80.0, "other_count": 1, "other_patterns": 1,
    }
    assert profiler.main_pattern(top, 6, 2) is None
    assert profiler.main_pattern([], 0, 0) is None


def test_empty_column_has_no_patterns():
    column = _column([None, None], "value")

    assert column["character_class_counts"] is None
    assert column["top_patterns"] == []
    assert column["length_distribution"] == []


# ------------------------------------------------------------
# Indian-language text
# ------------------------------------------------------------

def test_indic_vowel_signs_are_not_special_characters():
    column = _column(["चेन्नई", "निधि", "தமிழ்"], "city")

    assert column["special_character_count"] == 0
    assert column["non_ascii_count"] == 3
    assert column["character_class_counts"]["alphabetic"] == 3


def test_masks_hide_letters_from_scripts_without_case():
    column = _column(["निधि", "निधि"], "name")

    # Letters become A and vowel signs are dropped, so no raw text leaks.
    assert column["top_patterns"][0]["pattern"] == "AA"


# ------------------------------------------------------------
# Special characters that are normal for the column
# ------------------------------------------------------------

def test_email_columns_skip_special_character_check():
    column = _column(["arun@example.com", "devi@test.org", "N/A"], "email")

    # "@" and "." are part of every email address.
    assert column["special_character_count"] is None
    # Placeholders are still reported.
    assert column["placeholder_count"] == 1


def test_phone_columns_skip_special_character_check():
    column = _column(["+91 98765 43210", "98765-43210", "9876543210"], "mobile")

    assert column["inferred_type"] == "Phone Number"
    assert column["special_character_count"] is None


def test_mostly_numeric_text_columns_skip_character_checks():
    column = _column(["120.50", "-5.00", "99.00", "45.00", "invalid"], "amount")

    assert column["inferred_type"] == "String"
    assert column["numeric_invalid_count"] == 1
    assert column["special_character_count"] is None
    assert column["uppercase_count"] is None


def test_ordinary_text_still_reports_special_characters():
    column = _column(["O'NEIL", "SMITH"], "surname")

    assert column["special_character_count"] == 1


def test_unique_non_identifier_columns_are_not_candidate_keys():
    column = _column(["Chennai", "Pune", "Delhi"], "city")

    # Every value differs, but a city is not an identifier.
    assert column["is_unique"] is True
    assert column["is_candidate_key"] is False


def test_identifier_columns_with_unique_values_are_candidate_keys():
    column = _column(["C001", "C002", "C003"], "customer_id")

    assert column["is_unique"] is True
    assert column["is_candidate_key"] is True


def test_columns_with_repeats_are_not_unique():
    column = _column(["A", "A", "B"], "grade")

    assert column["is_unique"] is False
    assert column["is_candidate_key"] is False


# ------------------------------------------------------------
# Non-finite numbers (inf, nan)
# ------------------------------------------------------------

def test_infinite_and_nan_text_are_invalid_numbers():
    import json

    result = profile_dataframe(
        pl.DataFrame({"amount": ["10", "20", "inf", "nan", "-inf", "30"] + ["20"] * 9})
    )
    column = result["columns"][0]

    # Only real numbers are used for the statistics; nan is a placeholder.
    assert (column["numeric_invalid_count"], column["placeholder_count"]) == (2, 1)
    assert column["numeric_min"] == 10.0
    assert column["numeric_max"] == 30.0
    assert column["numeric_mean"] == 20.0
    # The profile must be valid JSON (no Infinity / NaN).
    json.dumps(result, allow_nan=False)


def test_column_of_only_inf_and_nan_is_not_decimal():
    column = _column(["inf", "nan", "-inf"], "amount")

    assert column["inferred_type"] != "Decimal"


# ------------------------------------------------------------
# Leading zeros: codes, not numbers
# ------------------------------------------------------------

def test_leading_zero_values_are_codes():
    column = _column(["002901591", "014092884", "15500375"], "account_no")

    assert column["inferred_type"] == "Code"
    # A mean or standard deviation of account numbers means nothing.
    assert column["numeric_min"] is None
    assert column["numeric_stddev"] is None


def test_zero_and_plain_numbers_stay_integer():
    assert _column(["0", "10", "20"], "quantity")["inferred_type"] == "Integer"


def test_decimals_below_one_stay_decimal():
    assert _column(["0.5", "0.25"], "rate")["inferred_type"] == "Decimal"


def test_negative_leading_zero_is_code():
    assert _column(["-0012", "5"], "ref")["inferred_type"] == "Code"


def test_identifier_names_still_win_over_codes():
    assert _column(["00123", "00124"], "customer_id")["inferred_type"] == "Identifier"


def test_codes_keep_character_checks():
    column = _column(["00123", "00A24"], "branch_code")

    assert column["inferred_type"] == "String"   # a letter makes it plain text
    column = _column(["00123", "00124"], "branch_code")
    assert column["contains_digit_count"] == 2
    assert column["special_character_count"] == 0


# ------------------------------------------------------------
# More date formats (bank, ERP and database exports)
# ------------------------------------------------------------

@pytest.mark.parametrize(
    "values, expected_type, expected_format",
    [
        (["15-AUG-2022", "01-JAN-2020"], "Date", "DD-MON-YYYY"),
        (["15-Aug-2022", "01-Jan-2020"], "Date", "DD-MON-YYYY"),
        (["12-25-2021", "02-13-2020"], "Date", "MM-DD-YYYY"),
        (["25.12.2021", "13.02.2020"], "Date", "DD.MM.YYYY"),
        (["25/12/2021 10:30:00", "13/02/2020 09:05:07"], "Datetime", "DD/MM/YYYY HH:MI:SS"),
        (["12/25/2021 10:30:00", "02/13/2020 09:05:07"], "Datetime", "MM/DD/YYYY HH:MI:SS"),
        (["2021-12-25 10:30", "2020-02-01 09:05"], "Datetime", "YYYY-MM-DD HH:MI"),
        (["2021-12-25 10:30:00.123", "2020-02-01 09:05:07"], "Datetime", "YYYY-MM-DD HH:MI:SS.FFF"),
    ],
)
def test_common_export_date_formats_are_recognised(values, expected_type, expected_format):
    column = _column(values, "value_date")

    assert column["inferred_type"] == expected_type
    assert column["date_format"] == expected_format


def test_month_name_dates_have_correct_range():
    column = _column(["15-AUG-2022", "01-JAN-2020"], "value_date")

    assert (column["date_min"], column["date_max"]) == ("2020-01-01", "2022-08-15")


def test_compact_dates_need_a_date_like_column_name():
    dated = _column(["20211225", "20200201"], "value_date")
    assert dated["inferred_type"] == "Date"
    assert dated["date_format"] == "YYYYMMDD"
    assert dated["date_min"] == "2020-02-01"

    # Without a date-like name, 8-digit values stay numbers.
    assert _column(["20211225", "20200201"], "amount")["inferred_type"] == "Integer"
    # Month 13 is not a date.
    assert _column(["20211325"], "value_date")["inferred_type"] != "Date"


def test_ambiguous_dash_and_datetime_dates_are_flagged():
    assert _column(["01-02-2020", "03-04-2021"], "value_date")["date_format_ambiguous"] is True
    assert _column(
        ["01/02/2020 10:00:00", "03/04/2021 11:00:00"], "value_date"
    )["date_format_ambiguous"] is True


# Two-digit years use Oracle's RR rule (00-49 -> 2000s, 50-99 -> 1900s), the
# rule the source systems (Oracle, Finacle DD-MON-RR) use themselves. Every
# such column is marked century_assumed so the guess is visible.

def test_two_digit_years_use_the_oracle_rr_rule():
    column = _column(["15-AUG-22", "01-JAN-85", "31-DEC-49", "01-JAN-50"], "value_date")

    assert column["inferred_type"] == "Date"
    assert column["date_format"] == "DD-MON-YY"
    assert column["century_assumed"] is True
    assert column["date_min"] == "1950-01-01"
    assert column["date_max"] == "2049-12-31"


def test_a_wrong_century_guess_shows_up_as_a_future_date():
    # A 1945 birth date written 45 becomes 2045: the future-date check catches it.
    column = _column(["01-JAN-45", "01-JAN-85"], "birth_date")

    assert column["future_date_count"] == 1


def test_rr_century_decides_leap_years():
    # 29 Feb 00 is valid (2000 is a leap year); 29 Feb 01 is not.
    assert _column(["02/29/00", "12/31/99"], "value_date")["date_format"] == "MM/DD/YY"
    assert _column(["29/02/01", "28/02/01"], "value_date")["inferred_type"] == "String"


def test_two_digit_day_month_order_is_flagged_when_ambiguous():
    column = _column(["01/02/03", "04/05/06"], "value_date")

    assert column["date_format"] == "DD/MM/YY"
    assert column["date_format_ambiguous"] is True


def test_four_digit_years_are_unchanged_and_not_assumed():
    column = _column(["15-AUG-2022", "01-JAN-1985"], "value_date")

    assert column["date_format"] == "DD-MON-YYYY"
    assert column["century_assumed"] is False


def test_two_digit_year_datetimes():
    column = _column(["15-AUG-22 10:30:00", "01-JAN-85 23:59:59"], "posted_at")

    assert column["inferred_type"] == "Datetime"
    assert column["date_format"] == "DD-MON-YY HH:MI:SS"
    assert column["date_min"] == "1985-01-01 23:59:59"


def test_two_digit_years_count_in_mixed_date_columns():
    column = _column(["15-AUG-22", "2022-08-15", "01-JAN-85", "x"], "value_date")

    assert {"format": "DD-MON-YY", "count": 2} in column["date_format_mix"]


def test_non_date_columns_have_no_century_flag():
    assert _column(["PATNA", "GAYA"], "city")["century_assumed"] is None


def test_compact_dates_need_exactly_eight_digits():
    assert _column(["2021125", "2020201"], "value_date")["inferred_type"] != "Date"


def test_top_value_ties_are_listed_in_value_order():
    # 30 distinct values, each appearing twice: the top 10 must always be
    # the 10 smallest values in order, not a random pick that changes per run.
    values = [f"V{index:02d}" for index in range(29, -1, -1)] * 2
    column = _column(values, "code")

    assert [item["value"] for item in column["top_values"]] == [f"V{index:02d}" for index in range(10)]


def test_top_values_sorted_by_count_then_value():
    column = _column(["b", "a", "c", "c", "b", "d", "d", "d"], "city")

    assert [(item["value"], item["count"]) for item in column["top_values"]] == [
        ("d", 3), ("b", 2), ("c", 2), ("a", 1),
    ]


def test_placeholder_value_ties_are_listed_in_value_order():
    column = _column(["TBD", "N/A", "-", "NULL", "?", "Chennai"], "city")

    assert [item["value"] for item in column["placeholder_values"]] == ["-", "?", "N/A", "NULL", "TBD"]


def test_year_zero_dates_do_not_crash_profiling():
    column = _column(["0000-01-01", "2020-05-05", "0999-03-04"], "value_date")

    assert column["inferred_type"] == "Date"
    assert column["date_min"] == "0000-01-01"
    assert column["date_max"] == "2020-05-05"
    assert column["dummy_date_count"] == 2


def test_year_zero_datetimes_do_not_crash_profiling():
    column = _column(["0000-01-01 10:00:00", "2020-05-05 08:30:59"], "created_at")

    assert column["inferred_type"] == "Datetime"
    assert column["date_min"] == "0000-01-01 10:00:00"
    assert column["date_max"] == "2020-05-05 08:30:59"


# ------------------------------------------------------------
# Name-based rules that gave wrong signals on a real MDM extract
# ------------------------------------------------------------

@pytest.mark.parametrize(
    "column_name, values",
    [
        ("MobileValidated", ["Yes-Correct", "Invalid", "To be Validated-HCP"]),
        ("EmailValidated", ["Invalid", "Yes-Correct", "Invalid"]),
        ("EconsentEmail", ["No", "Yes", "No"]),
        ("EconsentMobile", ["Yes", "No", "Yes"]),
        ("PhoneNoValidated", [None, None, None]),
        ("PreferredEmailFlag", ["Y", "N", "Y@"]),   # only 1 of 3 looks like an email
    ],
)
def test_status_columns_named_after_email_or_phone_are_not_validated(column_name, values):
    column = _column(values, column_name)

    assert column["validation_type"] is None
    assert column["valid_count"] is None
    assert column["invalid_count"] is None
    assert column["validity_percentage"] is None


def test_email_column_with_mostly_bad_addresses_is_still_validated():
    # 2 of 3 contain "@", so this is an email column, and 1 of them is invalid.
    column = _column(["a@example.com", "b@", "not given"], "email")

    assert column["validation_type"] == "Email"
    assert (column["valid_count"], column["invalid_count"]) == (1, 2)


def test_phone_column_with_mostly_bad_numbers_is_still_validated():
    # 2 of 3 have at least 7 digits, so this is a phone column.
    column = _column(["98450 12345", "12345678901234567", "N/A"], "mobile_no")

    assert column["validation_type"] == "Phone Number"
    assert (column["valid_count"], column["invalid_count"]) == (1, 2)


@pytest.mark.parametrize(
    "column_name",
    ["curentrecno", "memrecno", "srcrecno", "rec_no", "Batchid", "batchID", "orderid",
     "TxnId", "groupid", "SessionId",
     # ID numbers written together (MDM style): member id number, etc.
     "memidnum", "MemIdNum", "memid", "cust_idno", "member_id_num", "Id_number", "partyIdNbr",
     # MDM enterprise IDs: joined names ending in "mdmid", and "eid" as its own word
     "finalmdmid", "FinalMDMID", "srcmdmid", "eid", "EID", "final_eid", "mdm-eid", "FinalEid"],
)
def test_record_numbers_and_joined_id_names_are_identifiers(column_name):
    column = _column(["4", "106389", "538374", "10"], column_name)

    assert column["inferred_type"] == "Identifier"
    assert column["numeric_mean"] is None
    assert column["numeric_outlier_count"] is None


@pytest.mark.parametrize(
    "column_name",
    ["valid", "paid", "rapid", "humid", "covid", "squid", "record_count", "recnote",
     "validno", "rapidnum", "paidnumber", "squidno",
     # "eid" counts only as its own word; "mdmid" only at the end
     "weid", "finaleid", "eid_date", "mdmidx"],
)
def test_ordinary_words_are_still_not_identifiers(column_name):
    assert _column(["1", "2", "3"], column_name)["inferred_type"] != "Identifier"


@pytest.mark.parametrize(
    "column_name",
    ["medicalRegcode", "AffiliationCode", "PositionCode", "branch_code", "invoice_no",
     "AccountNumber", "policy_num", "member_nbr"],
)
def test_code_and_number_columns_get_no_number_statistics(column_name):
    column = _column(["1008", "10287", "SRI999", "1125373"], column_name)

    assert column["numeric_min"] is None
    assert column["numeric_mean"] is None
    assert column["numeric_outlier_count"] is None
    assert column["numeric_invalid_count"] is None


@pytest.mark.parametrize("column_name", ["amount", "qty", "score", "no_of_items", "unit_cost"])
def test_measure_columns_keep_number_statistics(column_name):
    column = _column(["10", "20", "30"], column_name)

    assert column["numeric_mean"] == 20.0


# ------------------------------------------------------------
# Duplicate rows (whole-row exact matches)
# ------------------------------------------------------------

def test_duplicate_rows_are_counted_beyond_the_first_copy():
    df = pl.DataFrame({
        "id": ["1", "2", "1", "1", "3"],
        "city": ["Pune", "Delhi", "Pune", "Pune", "Pune"],
    })
    result = profile_dataframe(df)

    assert result["distinct_row_count"] == 3
    assert result["duplicate_row_count"] == 2
    assert result["duplicate_row_percentage"] == 40.0


def test_rows_that_differ_in_one_column_are_not_duplicates():
    df = pl.DataFrame({"id": ["1", "1"], "city": ["Pune", "Delhi"]})

    assert profile_dataframe(df)["duplicate_row_count"] == 0


def test_missing_values_count_as_equal_for_duplicate_rows():
    df = pl.DataFrame({"id": ["1", "1"], "city": [None, None]})

    assert profile_dataframe(df)["duplicate_row_count"] == 1


def test_spaces_make_rows_different():
    # Exact comparison: the trailing space is a real difference in the file.
    df = pl.DataFrame({"id": ["1", "1"], "city": ["Pune", "Pune "]})

    assert profile_dataframe(df)["duplicate_row_count"] == 0


def test_empty_file_has_no_duplicate_rows():
    df = pl.DataFrame({"id": pl.Series([], dtype=pl.String)})
    result = profile_dataframe(df)

    assert (result["distinct_row_count"], result["duplicate_row_count"], result["duplicate_row_percentage"]) == (0, 0, 0.0)


# ------------------------------------------------------------
# Punctuation variants (DR. vs DR)
# ------------------------------------------------------------

def test_punctuation_variants_are_counted_and_grouped():
    column = _column(["DR.", "DR", "DR.", "dr", "MR", "S/O", "SO", "To-be Validated", "To be validated"], "title")

    # Groups: {DR., DR, dr} -> 1 extra beyond case; {S/O, SO}; {To-be Validated, To be validated}
    assert column["punctuation_variant_count"] == 3
    assert column["punctuation_variant_groups"] == [
        {"count": 4, "values": [{"value": "DR.", "count": 2}, {"value": "DR", "count": 1}, {"value": "dr", "count": 1}]},
        {"count": 2, "values": [{"value": "S/O", "count": 1}, {"value": "SO", "count": 1}]},
        {"count": 2, "values": [{"value": "To be validated", "count": 1}, {"value": "To-be Validated", "count": 1}]},
    ]


def test_case_only_differences_are_not_punctuation_variants():
    column = _column(["DR", "dr", "Dr"], "title")

    assert column["case_variant_count"] == 2
    assert column["punctuation_variant_count"] == 0
    assert column["punctuation_variant_groups"] == []


def test_punctuation_only_values_are_left_to_the_placeholder_check():
    column = _column(["-", "--", ".", "N/A", "NA"], "remarks")

    # "-", "--" and "." become empty and are ignored; N/A and NA are variants.
    assert column["punctuation_variant_count"] == 1
    assert [len(g["values"]) for g in column["punctuation_variant_groups"]] == [2]


def test_spaces_inside_and_around_values_count_as_punctuation_variants():
    column = _column(["AKASH KUMAR", "AKASHKUMAR", " AKASH KUMAR "], "name")

    # " AKASH KUMAR " trims to "AKASH KUMAR" (a space variant, not this one).
    assert column["punctuation_variant_count"] == 1


def test_letters_in_other_scripts_and_digits_are_kept():
    column = _column(["कुमार", "कुमार.", "A1", "A-1", "A2"], "name")

    assert column["punctuation_variant_count"] == 2


def test_at_most_five_groups_and_five_values_each_are_listed():
    values = [f"V{i}{p}" for i in range(7) for p in ("", ".", "-", "/", "_", "#", "!")]
    column = _column(values, "code_name")

    assert column["punctuation_variant_count"] == 7 * 6
    assert len(column["punctuation_variant_groups"]) == 5
    assert all(len(g["values"]) == 5 for g in column["punctuation_variant_groups"])
    assert all(g["count"] == 7 for g in column["punctuation_variant_groups"])


def test_non_text_columns_have_no_punctuation_variants():
    from backend.app.core.profiler import calculate_distinct_variants

    result = calculate_distinct_variants(None)
    assert result["punctuation_variant_count"] == 0
    assert result["punctuation_variant_groups"] == []


@pytest.mark.parametrize(
    "column_name, values",
    [
        ("amount", ["1.25", "12.5", "125"]),               # Decimal
        ("price", ["1.25", "12.5", "x"]),                  # mostly numeric text
        ("joined", ["2020-1-12", "2020-11-2"]),             # Date: different days, same digits
    ],
)
def test_numbers_and_dates_are_not_checked_for_punctuation_variants(column_name, values):
    column = _column(values, column_name)

    assert column["punctuation_variant_count"] == 0
    assert column["punctuation_variant_groups"] == []


def test_mixed_date_formats_in_a_text_column_are_punctuation_variants():
    # Not a Date column (two formats), so the same date written two ways is flagged.
    column = _column(["01-02-2020", "01/02/2020"], "joined")

    assert column["inferred_type"] == "String"
    assert column["punctuation_variant_count"] == 1


def test_phone_numbers_are_checked_for_punctuation_variants():
    column = _column(["98450-12345", "9845012345", "98450 12345"], "mobile")

    assert column["inferred_type"] == "Phone Number"
    assert column["punctuation_variant_count"] == 2


# ------------------------------------------------------------
# Mixed date formats in text columns
# ------------------------------------------------------------

def test_mixed_date_formats_are_counted_per_format():
    column = _column(
        ["2015-06-30", "2015-06-30", "2015-06-23", "6/23/2015", "12-05-2019", "1-Jan", None, ""],
        "CreatedDate",
    )

    assert column["inferred_type"] == "String"
    assert column["date_format_mix"] == [
        {"format": "YYYY-MM-DD", "count": 3},
        {"format": "DD-MM-YYYY", "count": 1},
        {"format": "MM/DD/YYYY", "count": 1},
    ]
    assert column["unparsed_date_count"] == 1      # "1-Jan" has no year


def test_each_value_takes_the_first_format_it_fits_day_first():
    # 01/02/2020 fits both DD/MM and MM/DD; day-first wins, as in type detection.
    column = _column(["01/02/2020", "13/02/2020", "02/13/2020"], "value_on")

    assert column["date_format_mix"] == [
        {"format": "DD/MM/YYYY", "count": 2},
        {"format": "MM/DD/YYYY", "count": 1},
    ]
    assert column["unparsed_date_count"] == 0


def test_datetimes_and_dates_mix():
    column = _column(["2017-05-24 19:00:00", "2020-12-22", "2020-12-23", "2020-12-24", "not a date"], "signed")

    assert column["date_format_mix"] == [
        {"format": "YYYY-MM-DD", "count": 3},
        {"format": "YYYY-MM-DD HH:MI:SS", "count": 1},
    ]
    assert column["unparsed_date_count"] == 1


def test_compact_dates_count_only_in_date_named_columns():
    dated = _column(["20210520", "2021-05-21"], "run_date")
    plain = _column(["20210520"] + ["2021-05-21"] * 4, "batch")

    assert {"format": "YYYYMMDD", "count": 1} in dated["date_format_mix"]
    assert plain["date_format_mix"] == [{"format": "YYYY-MM-DD", "count": 4}]
    assert plain["unparsed_date_count"] == 1


def test_mostly_non_date_text_has_no_date_format_mix():
    # Only 1 of 3 values reads as a date: this is not a date column.
    column = _column(["2020-01-01", "PATNA", "GAYA"], "city")

    assert column["date_format_mix"] == []
    assert column["unparsed_date_count"] is None


@pytest.mark.parametrize("values", [["2020-01-01", "2020-01-02"], ["1", "2"]])
def test_date_and_number_columns_have_no_date_format_mix(values):
    column = _column(values, "value")

    assert column["inferred_type"] in ("Date", "Integer")
    assert column["date_format_mix"] == []
    assert column["unparsed_date_count"] is None


# ------------------------------------------------------------
# Month-first date with hours and minutes (Excel's default export)
# ------------------------------------------------------------

def test_month_first_datetime_without_seconds_is_detected():
    column = _column(["3/30/2022 18:28", "12/22/2020 10:40", "11/25/2020 2:12"], "signed_at")

    assert column["inferred_type"] == "Datetime"
    assert column["date_format"] == "MM/DD/YYYY HH:MI"
    assert column["date_min"] == "2020-11-25 02:12:00"
    assert column["date_max"] == "2022-03-30 18:28:00"


def test_day_first_still_wins_when_both_readings_work():
    column = _column(["03/04/2022 10:00", "05/06/2022 11:30"], "signed_at")

    assert column["date_format"] == "DD/MM/YYYY HH:MI"
    assert column["date_format_ambiguous"] is True


def test_month_first_datetimes_count_in_a_mixed_column():
    column = _column(["2017-05-24 19:00:00", "3/30/2022 18:28", "12/22/2020 10:40", "12/23/2020 9:15", "1-Jan"], "signed_at")

    assert column["date_format_mix"] == [
        {"format": "MM/DD/YYYY HH:MI", "count": 3},
        {"format": "YYYY-MM-DD HH:MI:SS", "count": 1},
    ]
    assert column["unparsed_date_count"] == 1


# ------------------------------------------------------------
# Cleaned lengths (Excel TRIM) and hidden-space characters
# ------------------------------------------------------------

def test_cleaned_lengths_use_excel_trim_on_ordinary_spaces():
    # "  AKHILESH  KUMAR " -> "AKHILESH KUMAR" (14); "   " is empty after cleaning.
    column = _column(["  AKHILESH  KUMAR ", "RAVI", "   ", None], "name")

    assert (column["min_length"], column["max_length"]) == (3, 18)   # as stored, unchanged
    assert column["cleaned_min_length"] == 4
    assert column["cleaned_max_length"] == 14
    assert column["cleaned_avg_length"] == 9.0


def test_cleaned_average_rounds_half_away_from_zero_like_excel():
    # Lengths 5, 5, 5, 6, 6, 6, 5, 3 -> 41 / 8 = 5.125 -> Excel ROUND gives 5.13.
    values = ["AAAAA", "BBBBB", "CCCCC", "DDDDDD", "EEEEEE", "FFFFFF", "GGGGG", "HHH"]
    assert _column(values, "code_name")["cleaned_avg_length"] == 5.13


def test_cleaning_leaves_tabs_line_breaks_and_non_breaking_spaces_in_place():
    column = _column(["A\tB", "A\nB", "A\u00a0\u00a0B", " A  B "], "name")

    # Tab, line break and non-breaking spaces stay (3, 3 and 4 characters);
    # only the last value has ordinary spaces to clean (" A  B " -> "A B", 3).
    assert (column["cleaned_min_length"], column["cleaned_max_length"]) == (3, 4)


@pytest.mark.parametrize(
    "column_name, values",
    [
        ("joined", ["2020-01-01", "2021-12-31"]),
        ("qty", ["1", "250"]),
        ("rate", ["1.5", "22.75"]),
        ("posted_at", ["2021-05-20 15:44:22", "2021-05-21 09:00:00"]),
    ],
)
def test_dates_and_numbers_have_no_cleaned_lengths(column_name, values):
    column = _column(values, column_name)

    assert column["inferred_type"] in ("Date", "Integer", "Decimal", "Datetime")
    assert column["cleaned_min_length"] is None
    assert column["cleaned_max_length"] is None
    assert column["cleaned_avg_length"] is None
    assert column["max_length"] is not None          # as-stored lengths are kept


def test_codes_and_identifiers_have_cleaned_lengths():
    assert _column(["00123", "0045"], "branch")["cleaned_max_length"] == 5
    assert _column(["A1", "B22"], "customer_id")["cleaned_max_length"] == 3


def test_hidden_space_characters_are_counted_separately():
    values = [
        "26.1234\n", "LINE1\r\nLINE2", "PARA\u2029", "26\u00a0.5", "A\u202fB",
        "\u200b26.1", "ZWJ\u200dX", "\ufeffBOM", "plain", None,
    ]
    column = _column(values, "latitude_text")

    assert column["line_break_count"] == 3
    assert column["non_breaking_space_count"] == 2
    assert column["zero_width_count"] == 3


def test_hidden_space_counts_are_zero_for_clean_columns():
    column = _column(["PATNA", "GAYA"], "city")

    assert (column["line_break_count"], column["non_breaking_space_count"], column["zero_width_count"]) == (0, 0, 0)


# ------------------------------------------------------------
# Year-wise distribution (date columns)
# ------------------------------------------------------------

def test_year_distribution_counts_rows_per_year_oldest_first():
    column = _column(["2021-01-05", "2019-03-01", "2021-07-09", "2023-12-31", None], "joined")

    assert column["year_distribution"] == [
        {"year": 2019, "count": 1}, {"year": 2021, "count": 2}, {"year": 2023, "count": 1},
    ]


def test_year_distribution_uses_the_parsed_dates():
    # Two-digit years by the RR rule; a leap second at year end rolls into the next year.
    assert _column(["15-AUG-22", "01-JAN-85"], "value_date")["year_distribution"] == [
        {"year": 1985, "count": 1}, {"year": 2022, "count": 1},
    ]
    assert _column(["2021-12-31 23:59:60", "2021-06-01 10:00:00"], "posted_at")["year_distribution"] == [
        {"year": 2021, "count": 1}, {"year": 2022, "count": 1},
    ]


def test_non_date_columns_have_no_year_distribution():
    assert _column(["PATNA", "GAYA"], "city")["year_distribution"] == []
    assert _column(["2015-06-30", "6/23/2015"], "CreatedDate")["year_distribution"] == []   # mixed: not a Date


# ------------------------------------------------------------
# Flag check: values other than the expected pair
# ------------------------------------------------------------

def test_flag_named_column_reports_values_outside_the_pair():
    column = _column(["N", "O", "N", "O", "Y", " n ", None], "Bpmflag")

    assert column["flag_pair"] == "Y/N"
    assert column["flag_other_count"] == 2
    assert column["flag_other_values"] == [{"value": "O", "count": 2}]


@pytest.mark.parametrize(
    "values, pair",
    [
        (["YES", "NO", "yes", "No"], "YES/NO"),
        (["TRUE", "FALSE", "true"], "TRUE/FALSE"),
        (["T", "F", "F"], "T/F"),
        (["1", "0", "0", "1"], "1/0"),
    ],
)
def test_flag_pairs_are_recognised_ignoring_case(values, pair):
    column = _column(values, "active_flag")

    assert column["flag_pair"] == pair
    assert column["flag_other_count"] == 0
    assert column["flag_other_values"] == []


@pytest.mark.parametrize("name", ["is_active", "has_kyc", "nri_ind", "MinorIndicator", "consent_yn", "KYCFlag"])
def test_flag_names(name):
    assert _column(["Y", "N", "X"], name)["flag_pair"] == "Y/N"


def test_values_alone_mark_a_flag_when_almost_all_are_one_pair():
    values = ["Y"] * 50 + ["N"] * 45 + ["U"] * 5          # 95% Y/N, 3 distinct
    column = _column(values, "consent")

    assert column["flag_pair"] == "Y/N"
    assert column["flag_other_values"] == [{"value": "U", "count": 5}]


@pytest.mark.parametrize(
    "name, values",
    [
        ("consent", ["Y"] * 8 + ["N"] + ["U", "X"]),                  # 82%: not enough without a flag name
        ("city", ["PATNA", "GAYA", "Y", "N"]),
        ("qty", [str(i % 12) for i in range(100)]),                   # many distinct values
    ],
)
def test_ordinary_columns_are_not_flags(name, values):
    column = _column(values, name)

    assert column["flag_pair"] is None
    assert column["flag_other_count"] is None
    assert column["flag_other_values"] == []


def test_flag_named_column_with_no_pair_values_is_not_judged():
    assert _column(["A", "B"], "status_flag")["flag_pair"] is None


def test_a_column_of_only_ones_is_a_constant_code_not_a_flag():
    # TitleCode = "1" in every row: no 0 anywhere, so 1/0 is not evidence of a flag.
    assert _column(["1"] * 5, "TitleCode")["flag_pair"] is None
    # With both values present, or a flag-like name, it is a flag.
    assert _column(["1", "0", "1"], "consent")["flag_pair"] == "1/0"
    assert _column(["1", "1"], "active_flag")["flag_pair"] == "1/0"
    # Words keep working with a single value: a column that is all "NO" is still a Y/N-type flag.
    assert _column(["NO", "NO"], "KBL")["flag_pair"] == "YES/NO"


# --------------------------------------------------
# Key analysis: smallest column sets that identify every row
# --------------------------------------------------

from backend.app.core import profiler as profiler_module  # noqa: E402


def keys_of(df):
    analysis = profile_dataframe(df)["key_analysis"]
    return [k["columns"] for k in analysis["keys"]], analysis


def test_single_unique_identifier_is_the_key_and_pairs_are_not_searched():
    df = pl.DataFrame({
        "customer_id": ["C1", "C2", "C3", "C4"],
        "city": ["X", "X", "Y", "Y"],
        "branch": ["1", "2", "1", "2"],
    })
    keys, analysis = keys_of(df)
    assert keys == [["customer_id"]]
    assert analysis["key_size"] == 1
    assert analysis["near_key"] is None


def test_pair_key_when_no_single_column_is_unique():
    df = pl.DataFrame({
        "source_system": ["A", "A", "B", "B"],
        "local_id": ["1", "2", "1", "2"],
        "status": ["Y", "Y", "N", "Y"],
    })
    keys, analysis = keys_of(df)
    assert keys == [["source_system", "local_id"]]
    assert analysis["key_size"] == 2
    assert analysis["rows_checked"] == 4
    assert analysis["search_complete"] is True


def test_exact_duplicate_rows_are_set_aside_before_looking_for_keys():
    df = pl.DataFrame({
        "source_system": ["A", "A", "B", "B", "A", "A"],
        "local_id": ["1", "2", "1", "2", "1", "1"],
    })
    keys, analysis = keys_of(df)
    assert keys == [["source_system", "local_id"]]
    assert analysis["rows_checked"] == 4
    assert analysis["duplicate_rows_excluded"] == 2


def test_columns_with_missing_values_cannot_be_part_of_a_key():
    df = pl.DataFrame({
        "record_id": ["1", "2", " ", "4"],
        "name": ["a", "b", "c", "d"],
        "code": ["X", "X", "Y", "Y"],
    })
    keys, analysis = keys_of(df)
    assert "record_id" not in analysis["eligible_columns"]
    assert keys == [["name"]]


def test_values_differing_only_in_surrounding_spaces_are_the_same_key_value():
    df = pl.DataFrame({
        "account_no": ["A1", "A1 ", "B2"],
        "branch_code": ["01", "01", "02"],
        "seq": ["1", "2", "1"],
    })
    keys, _ = keys_of(df)
    assert ["account_no"] not in keys
    assert keys == [["account_no", "seq"], ["branch_code", "seq"]]


def test_constant_decimal_and_long_text_columns_are_not_key_candidates():
    long_text = ["word " * 12 + str(i) for i in range(4)]
    df = pl.DataFrame({
        "country": ["IN", "IN", "IN", "IN"],
        "amount": ["1.5", "2.5", "3.5", "4.5"],
        "remarks": long_text,
        "region": ["N", "N", "S", "S"],
        "slot": ["1", "2", "1", "2"],
    })
    keys, analysis = keys_of(df)
    assert analysis["eligible_columns"] == ["region", "slot"]
    assert keys == [["region", "slot"]]


def test_only_the_smallest_keys_are_reported():
    df = pl.DataFrame({
        "a": ["1", "1", "2", "2"],
        "b": ["1", "2", "1", "2"],
        "c": ["x", "y", "x", "z"],
    })
    keys, analysis = keys_of(df)
    assert analysis["key_size"] == 2
    assert all(len(k) == 2 for k in keys)
    assert ["a", "b"] in keys


def test_three_column_key_when_no_pair_identifies_every_row():
    rows = [(a, b, c) for a in "12" for b in "12" for c in "12"]
    df = pl.DataFrame({
        "plant": [r[0] for r in rows],
        "line": [r[1] for r in rows],
        "shift": [r[2] for r in rows],
    })
    keys, analysis = keys_of(df)
    assert keys == [["plant", "line", "shift"]]
    assert analysis["key_size"] == 3


def test_identifier_named_keys_are_listed_before_other_keys_of_the_same_size():
    df = pl.DataFrame({
        "colour": ["r", "g", "r", "g"],
        "shape": ["o", "o", "x", "x"],
        "src_code": ["A", "A", "B", "B"],
        "member_id": ["1", "2", "1", "2"],
    })
    keys, analysis = keys_of(df)
    assert keys[0] == ["src_code", "member_id"]
    assert analysis["keys"][0]["identifier_like"] is True
    assert {"identifier_like": False, "columns": ["colour", "shape"]} in analysis["keys"]


def test_at_most_five_keys_are_listed(monkeypatch):
    df = pl.DataFrame({f"c{i}": [str(r * 10 + i) for r in range(3)] for i in range(7)})
    keys, _ = keys_of(df)
    assert len(keys) == profiler_module.KEY_RESULT_LIMIT == 5
    assert keys == [["c0"], ["c1"], ["c2"], ["c3"], ["c4"]]


def test_duplicate_beyond_the_sample_still_rules_a_key_out(monkeypatch):
    monkeypatch.setattr(profiler_module, "KEY_SAMPLE_ROWS", 3)
    # The first 3 rows hold no repeat of (batch, item); rows 5 and 6 do.
    df = pl.DataFrame({
        "batch": ["1", "1", "2", "2", "3", "3"],
        "item": ["1", "2", "1", "2", "1", "1"],
        "lot": ["a", "b", "a", "b", "a", "b"],
    })
    keys, _ = keys_of(df)
    assert keys == [["batch", "lot"]]


def test_second_sample_rules_a_candidate_out_before_every_row_is_checked(monkeypatch):
    monkeypatch.setattr(profiler_module, "KEY_SAMPLE_ROWS", 2)
    monkeypatch.setattr(profiler_module, "KEY_SECOND_SAMPLE_ROWS", 4)
    # No checks on every row allowed: the search stays complete only if the
    # repeat of (1, 1) in rows 1 and 4 is found by the second sample.
    monkeypatch.setattr(profiler_module, "KEY_MAX_FULL_CHECKS", 0)
    df = pl.DataFrame({
        "batch": ["1", "1", "2", "1", "3", "4"],
        "item": ["1", "2", "1", "1", "1", "1"],
        "amount": ["0.5", "1.5", "2.5", "3.5", "4.5", "5.5"],
    })
    keys, analysis = keys_of(df)
    assert keys == []
    assert analysis["search_complete"] is True


def test_near_key_reports_the_combinations_that_repeat():
    ids = [str(i) for i in range(20)]
    df = pl.DataFrame({
        "customer_id": ids[:19] + ["5"],
        "segment": ["R"] * 20,                       # constant: not a candidate
        "amount": [f"{i}.5" for i in range(20)],     # decimal: not a candidate
    })
    keys, analysis = keys_of(df)
    assert keys == []
    near = analysis["near_key"]
    assert near["columns"] == ["customer_id"]
    assert near["distinct_combinations"] == 19
    assert near["uniqueness_percentage"] == 95.0
    assert near["repeated_combinations"] == [{"values": ["5"], "rows": 2}]


def test_no_near_key_below_ninety_percent():
    df = pl.DataFrame({"code": ["A", "A", "A", "B", "B"], "amount": ["1.5", "2.5", "3.5", "4.5", "5.5"]})
    keys, analysis = keys_of(df)
    assert keys == []
    assert analysis["near_key"] is None


def test_triple_search_is_limited_and_says_so(monkeypatch):
    monkeypatch.setattr(profiler_module, "KEY_TRIPLE_COLUMN_LIMIT", 3)
    rows = [(a, b, c) for a in "12" for b in "12" for c in "12"]
    df = pl.DataFrame({
        "plant": [r[0] for r in rows],
        "line": [r[1] for r in rows],
        "shift": [r[2] for r in rows],
        "plant_copy": [r[0] for r in rows],
    })
    keys, analysis = keys_of(df)
    assert keys == [["plant", "line", "shift"]]
    assert analysis["search_complete"] is False


def test_no_key_analysis_for_fewer_than_two_distinct_rows():
    assert profile_dataframe(pl.DataFrame({"a": ["1", "1"]}))["key_analysis"] is None
    assert profile_dataframe(pl.DataFrame())["key_analysis"] is None


def test_a_key_with_one_id_column_is_identifier_like():
    df = pl.DataFrame({"source_system": ["A", "A", "B", "B"], "local_id": ["1", "2", "1", "2"]})
    keys, analysis = keys_of(df)
    assert keys == [["source_system", "local_id"]]
    assert analysis["keys"][0]["identifier_like"] is True


# --------------------------------------------------
# Column relationships: one column decides another (A -> B)
# --------------------------------------------------

def relationships_of(df):
    return profile_dataframe(df)["relationships"]


def rule_pairs(rel):
    return [(r["determinant"], r["dependent"]) for r in rel["rules"]]


def branches(n_codes=30, rows_per_code=3):
    """Branch codes with names, regions (many codes per region) and a channel
    unrelated to anything; every row distinct (txn_no)."""
    codes = [f"{i:03d}" for i in range(n_codes) for _ in range(rows_per_code)]
    return {
        "branch_code": codes,
        "branch_name": [f"Branch {c}" for c in codes],
        "region": [f"R{int(c) % 6}" for c in codes],
        "channel": [["A", "B", "C"][i % 3] for i in range(len(codes))],
        "txn_no": [str(i) for i in range(len(codes))],
    }


def test_code_with_one_region_is_a_rule_and_its_name_is_the_same_information():
    rel = relationships_of(pl.DataFrame(branches()))
    assert rel["same_information"] == [["branch_code", "branch_name"]]
    # branch_name says the same as branch_code: rules use branch_code only.
    assert rule_pairs(rel) == [("branch_code", "region")]
    rule = rel["rules"][0]
    assert rule == {"determinant": "branch_code", "dependent": "region",
                    "values": 30, "tested_values": 30, "rows": 90,
                    "coverage_percentage": 100.0, "low_coverage": False}


def test_unrelated_columns_are_not_a_rule():
    rel = relationships_of(pl.DataFrame(branches()))
    assert all("channel" not in pair for pair in rule_pairs(rel))
    assert all(e["dependent"] != "channel" for e in rel["exceptions"])


def test_a_few_inconsistent_values_make_a_rule_with_exceptions():
    data = branches(n_codes=40)
    data["region"][1] = "r0"            # code 000: R0 twice, r0 once (case counts)
    rel = relationships_of(pl.DataFrame(data))
    assert ("branch_code", "region") not in rule_pairs(rel)
    ex = rel["exceptions"][0]
    assert (ex["determinant"], ex["dependent"]) == ("branch_code", "region")
    assert (ex["values"], ex["tested_values"], ex["rows"]) == (40, 40, 120)
    assert ex["inconsistent_values"] == 1
    assert ex["consistency_percentage"] == 97.5
    assert (ex["coverage_percentage"], ex["low_coverage"]) == (100.0, False)
    assert ex["examples"] == [{"value": "000", "rows": 3, "dependents": [
        {"value": "R0", "rows": 2}, {"value": "r0", "rows": 1}]}]


def test_too_many_inconsistent_values_is_no_rule():
    data = branches(n_codes=40)
    for i in (1, 4, 7):                 # 3 of 40 codes inconsistent = 7.5%
        data["region"][i] = "X"
    rel = relationships_of(pl.DataFrame(data))
    assert ("branch_code", "region") not in rule_pairs(rel)
    assert all(e["dependent"] != "region" for e in rel["exceptions"])


def test_agreement_that_chance_explains_is_not_a_rule():
    # 12 cities, 2 rows each, gender almost always F: the two rows of a city
    # agree by chance, so "city -> gender" proves nothing even with no
    # inconsistent city.
    cities = [f"C{i}" for i in range(12) for _ in range(2)]
    gender = ["F"] * 22 + ["M", "M"]
    df = pl.DataFrame({"city": cities, "gender": gender, "txn_no": [str(i) for i in range(24)]})
    rel = relationships_of(df)
    assert ("city", "gender") not in rule_pairs(rel)
    assert rel["exceptions"] == []


def test_values_seen_once_are_not_tested():
    data = branches(n_codes=30)
    data["branch_code"] += ["900", "901"]       # two codes seen on one row only
    data["branch_name"] += ["Branch 900", "Branch 901"]
    data["region"] += ["R0", "R1"]
    data["channel"] += ["A", "B"]
    data["txn_no"] += ["900", "901"]
    rule = relationships_of(pl.DataFrame(data))["rules"][0]
    assert (rule["values"], rule["tested_values"]) == (32, 30)


def test_values_are_trimmed_and_missing_values_ignored():
    data = branches(n_codes=30)
    data["branch_code"][0] = " 000 "
    data["region"][1] = None
    data["region"][2] = "  "
    rule = relationships_of(pl.DataFrame(data))["rules"][0]
    assert (rule["determinant"], rule["dependent"]) == ("branch_code", "region")
    assert (rule["tested_values"], rule["rows"]) == (29, 88)


def test_a_rule_says_how_many_rows_of_the_first_column_also_have_the_second():
    # branch_code on every row, district on 2 of 20 rows per code (10%):
    # the rule holds, but only where district is filled.
    data = branches(n_codes=30, rows_per_code=20)
    data["district"] = [f"D{int(c) % 10}" if i % 20 < 2 else None for i, c in enumerate(data["branch_code"])]
    rel = relationships_of(pl.DataFrame(data))
    rules = {(r["determinant"], r["dependent"]): r for r in rel["rules"]}
    district = rules[("branch_code", "district")]
    assert (district["rows"], district["coverage_percentage"], district["low_coverage"]) == (60, 10.0, True)
    region = rules[("branch_code", "region")]
    assert (region["coverage_percentage"], region["low_coverage"]) == (100.0, False)


def test_coverage_of_exactly_half_is_not_low():
    data = branches(n_codes=30, rows_per_code=4)
    data["district"] = [f"D{int(c) % 10}" if i % 4 < 2 else None for i, c in enumerate(data["branch_code"])]
    rule = next(r for r in relationships_of(pl.DataFrame(data))["rules"] if r["dependent"] == "district")
    assert (rule["coverage_percentage"], rule["low_coverage"]) == (50.0, False)


def id_exception_table():
    """member_id -> finalmdmid with 3 of 100 values inconsistent (3%), and
    eleven state-like columns that member_id (and finalmdmid) decide with 1
    or 2 inconsistent values each (1-2%): 23 rules with exceptions."""
    codes = [c for c in range(100) for _ in range(4)]
    data = {"member_id": [f"M{c:03d}" for c in codes],
            "finalmdmid": [str(5000 + c + (1000 if c in (10, 20, 30) and i % 4 == 0 else 0))
                           for i, c in enumerate(codes)]}
    for k, m in enumerate((7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43)):
        bad = {40 + 2 * k} if k % 2 else {40 + 2 * k, 41 + 2 * k}
        data[f"state{k}"] = [f"S{c % m}" + ("x" if c in bad and i % 4 == 0 else "") for i, c in enumerate(codes)]
    data["txn_no"] = [str(i) for i in range(len(codes))]
    return data


def test_exceptions_between_two_identifiers_are_listed_first():
    rel = relationships_of(pl.DataFrame(id_exception_table()))
    listed = [(e["determinant"], e["dependent"]) for e in rel["exceptions"]]
    assert listed[0] == ("member_id", "finalmdmid")
    assert rel["exceptions"][0]["consistency_percentage"] == 97.0
    # the rest: least inconsistent first, as before
    shares = [e["inconsistent_values"] / e["tested_values"] for e in rel["exceptions"][1:]]
    assert shares == sorted(shares)
    assert len(listed) == 20 and rel["exceptions_hidden"] == 3


def test_no_exceptions_hidden_when_all_are_listed():
    data = branches(n_codes=40)
    data["region"][1] = "r0"
    assert relationships_of(pl.DataFrame(data))["exceptions_hidden"] == 0


def copy_table():
    """600 rows: mobile on 60% of them, vcmob equal to mobile on 10% (and
    empty elsewhere). Both are mostly unique, so no rule could link them."""
    data = branches(n_codes=60, rows_per_code=10)
    data["mobile"] = [f"98{i:08d}" if i % 10 < 6 else None for i in range(600)]
    data["vcmob"] = [data["mobile"][i] if i % 10 == 0 else None for i in range(600)]
    return data


def test_a_column_equal_to_another_wherever_both_are_filled_is_a_copy():
    rel = relationships_of(pl.DataFrame(copy_table()))
    assert rel["copies"] == [{"column": "vcmob", "copy_of": "mobile", "rows": 60}]
    pairs = rule_pairs(rel) + [(e["determinant"], e["dependent"]) for e in rel["exceptions"]]
    assert all("vcmob" not in pair for pair in pairs)
    assert all("vcmob" not in group for group in rel["same_information"])


def test_one_different_value_is_not_a_copy():
    data = copy_table()
    data["vcmob"][590] = "9800000001"
    assert relationships_of(pl.DataFrame(data))["copies"] == []


def test_copies_compare_trimmed_values_and_case_counts():
    data = copy_table()
    data["vcmob"][10] = "  " + data["vcmob"][10] + " "
    data["email"] = [f"u{i}@x.com" for i in range(600)]
    data["vcemail"] = [e if i % 3 == 0 else None for i, e in enumerate(data["email"])]
    data["vcemail"][3] = "U1@x.com".replace("1", "3")
    rel = relationships_of(pl.DataFrame(data))
    assert rel["copies"] == [{"column": "vcmob", "copy_of": "mobile", "rows": 60}]


def test_a_difference_found_only_on_later_rows_is_not_a_copy(monkeypatch):
    monkeypatch.setattr(profiler_module, "REL_SAMPLE_ROWS", 50)
    monkeypatch.setattr(profiler_module, "REL_SECOND_SAMPLE_ROWS", 200)
    data = copy_table()
    assert relationships_of(pl.DataFrame(data))["copies"] != []
    data["vcmob"][590] = "9800000001"
    assert relationships_of(pl.DataFrame(data))["copies"] == []


def test_a_copy_needs_five_rows_and_two_values():
    data = copy_table()
    data["vcmob"] = [data["mobile"][i] if i in (0, 10, 20, 30) else None for i in range(600)]
    assert relationships_of(pl.DataFrame(data))["copies"] == []        # 4 rows
    data["vcmob"][40] = data["mobile"][40]
    assert relationships_of(pl.DataFrame(data))["copies"] != []        # 5 rows
    data = branches(n_codes=60, rows_per_code=10)
    # flag2 has two values, but where flag is also filled only one (Y)
    data["flag"] = ["Y" if i % 2 else ("N" if i % 4 == 0 else None) for i in range(600)]
    data["flag2"] = ["Y" if i % 20 == 1 else ("N" if i % 4 == 2 else None) for i in range(600)]
    assert relationships_of(pl.DataFrame(data))["copies"] == []        # one value in common
    data["flag2"][4] = "N"
    assert relationships_of(pl.DataFrame(data))["copies"] == [{"column": "flag2", "copy_of": "flag", "rows": 31}]



# Placeholders and dummy values are missing for relationships and copies.
@pytest.mark.parametrize("text, expected", [
    ("NA", True), ("n/a", True), ("Dummy", True), ("UNKNOWN", True),
    ("dummy@x.com", True), ("TEST@x.com", True), ("test123@x.com", True), ("a_test_b", True),
    ("noemail@abc.com", True), ("NoEmail", True), ("dr.dummy1", True),
    ("contest@x.com", False), ("latest", False), ("testing", False), ("attest", False),
    ("no email", False), ("dummyvalue", False),
    ("9999999999", True), ("00000", True), ("1111111", True),
    ("0000", False), ("11", False), ("0", False), ("99999a", False), ("98989898", False),
    ("ravi@x.com", False), ("Chennai", False),
])
def test_relationship_placeholders_and_dummy_values(text, expected):
    assert profiler_module.is_relationship_placeholder(text) is expected


def dummy_email_doctors():
    """1,000 doctors with their own email on 5 rows each, plus 40 doctors who
    all use dummy@x.com, each with a different PAN."""
    data = {"doctor_no": [], "email": [], "pan": []}
    for d in range(1000):
        for _ in range(5):
            data["doctor_no"].append(str(len(data["doctor_no"])))
            data["email"].append(f"doc{d}@x.com")
            data["pan"].append(f"ABCDE{d:04d}F")
    for d in range(40):
        data["doctor_no"].append(str(len(data["doctor_no"])))
        data["email"].append("dummy@x.com")
        data["pan"].append(f"QWERT{d:04d}Z")
    return data


def test_a_dummy_email_shared_by_many_doctors_makes_no_exception():
    rel = relationships_of(pl.DataFrame(dummy_email_doctors()))
    assert all((e["determinant"], e["dependent"]) != ("email", "pan") for e in rel["exceptions"])
    # without the dummy value, email and pan decide each other
    assert ["email", "pan"] in rel["same_information"]
    assert rel["placeholders_left_out"] == [{"column": "email", "rows": 40}]


def test_rows_left_out_are_counted_per_column_on_distinct_rows():
    data = dummy_email_doctors()
    data["pan"][0] = " NA "
    data["pan"][1] = "9999999999"
    df = pl.DataFrame(data)
    rel = relationships_of(pl.concat([df, df.head(5)]))     # exact duplicate rows count once
    assert rel["placeholders_left_out"] == [{"column": "email", "rows": 40}, {"column": "pan", "rows": 2}]
    assert relationships_of(pl.DataFrame(branches()))["placeholders_left_out"] == []


def test_a_dummy_value_does_not_break_a_copy():
    data = copy_table()
    data["vcmob"][590] = "9999999999"       # mobile is filled on both rows
    data["vcmob"][20] = "TEST"
    rel = relationships_of(pl.DataFrame(data))
    assert rel["copies"] == [{"column": "vcmob", "copy_of": "mobile", "rows": 58}]


@pytest.mark.parametrize("a, b, expected", [
    ("Phone Number", "String", True), ("Integer", "Identifier", True), ("Email", "Email", True),
    ("Integer", "Float64", True), ("Date", "Datetime", True),
    ("Integer", "Date", False), ("Boolean", "Integer", False), ("Datetime", "Boolean", False),
])
def test_copies_are_checked_only_between_compatible_types(a, b, expected):
    assert profiler_module.copy_types_compatible(a, b) is expected


def test_unique_columns_decide_nothing():
    rel = relationships_of(pl.DataFrame(branches()))
    assert all(r["determinant"] != "txn_no" for r in rel["rules"])


def test_decimal_can_depend_but_does_not_decide():
    data = branches(n_codes=30)
    data["unit_price"] = [f"{int(c) * 10}.5" for c in data["branch_code"]]
    rel = relationships_of(pl.DataFrame(data))
    assert ("branch_code", "unit_price") in rule_pairs(rel)
    assert all(r["determinant"] != "unit_price" for r in rel["rules"])
    assert all("unit_price" not in group for group in rel["same_information"])


def test_inconsistency_found_only_on_later_rows_still_counts(monkeypatch):
    monkeypatch.setattr(profiler_module, "REL_SAMPLE_ROWS", 10)
    monkeypatch.setattr(profiler_module, "REL_SECOND_SAMPLE_ROWS", 40)
    data = branches(n_codes=30)
    for i in (80, 83, 86, 89):          # 4 of 30 codes inconsistent, all in the last rows
        data["region"][i] = "X"
    rel = relationships_of(pl.DataFrame(data))
    assert ("branch_code", "region") not in rule_pairs(rel)
    assert all(e["dependent"] != "region" for e in rel["exceptions"])


def test_exact_duplicate_rows_are_not_evidence():
    df = pl.DataFrame({"branch_code": ["01", "02", "03"] * 10, "region": ["A", "B", "C"] * 10})
    rel = relationships_of(df)
    assert rel["rows_checked"] == 3
    assert rel["rules"] == [] and rel["same_information"] == []


def test_only_the_first_columns_are_considered_and_it_says_so(monkeypatch):
    monkeypatch.setattr(profiler_module, "REL_MAX_COLUMNS", 3)
    rel = relationships_of(pl.DataFrame(branches()))
    assert rel["columns_considered"] == ["branch_code", "branch_name", "region"]
    assert rel["search_complete"] is False


def test_no_relationships_for_tiny_tables():
    assert profile_dataframe(pl.DataFrame({"a": ["1"], "b": ["2"]}))["relationships"] is None
    assert profile_dataframe(pl.DataFrame())["relationships"] is None


def test_columns_never_filled_on_the_same_row_have_no_relationship():
    data = branches(n_codes=30)
    half = len(data["branch_code"]) // 2
    data["sub_code"] = [f"S{int(c) % 4}" if i < half else None for i, c in enumerate(data["branch_code"])]
    data["geo_code"] = [None if i < half else f"G{int(c) % 4}" for i, c in enumerate(data["branch_code"])]
    rel = relationships_of(pl.DataFrame(data))
    pairs = rule_pairs(rel) + [(e["determinant"], e["dependent"]) for e in rel["exceptions"]]
    assert ("sub_code", "geo_code") not in pairs and ("geo_code", "sub_code") not in pairs
    assert all("geo_code" not in group or "sub_code" not in group for group in rel["same_information"])
    assert all(r["tested_values"] > 0 for r in rel["rules"])


def test_a_rule_needs_at_least_five_values_seen_on_two_rows():
    # One address seen on many rows agrees with itself many times, but that
    # is one observation: 4 tested values are not enough, 5 are.
    for tested, expected in ((4, False), (5, True)):
        data = branches(n_codes=30, rows_per_code=1)
        for i in range(tested):
            for _ in range(8):
                data["branch_code"].append(f"{i:03d}")
                data["branch_name"].append(f"Branch {i:03d}")
                data["region"].append(f"R{i % 6}")
                data["channel"].append("A")
                data["txn_no"].append(str(len(data["txn_no"])))
        rel = relationships_of(pl.DataFrame(data))
        assert (("branch_code", "region") in rule_pairs(rel)) is expected, tested


def test_two_value_columns_that_match_both_ways_are_one_group():
    # customer_type_code and customer_type: 2 values each, always paired.
    # Too few values for a rule, but matching both ways on many rows is the
    # same information, and rules about them are listed once.
    data = branches(n_codes=30)
    data["customer_type_code"] = ["D" if int(c) % 2 else "H" for c in data["branch_code"]]
    data["customer_type"] = ["Doctor" if t == "D" else "Hospital" for t in data["customer_type_code"]]
    rel = relationships_of(pl.DataFrame(data))
    assert ["customer_type_code", "customer_type"] in rel["same_information"]
    deps = [r["dependent"] for r in rel["rules"] if r["determinant"] == "branch_code"]
    assert "customer_type_code" in deps and "customer_type" not in deps


def test_a_single_repeated_value_does_not_make_a_group():
    data = branches(n_codes=30, rows_per_code=1)
    data["addr"] = [f"A{i}" for i in range(30)]
    data["loc"] = [f"L{i}" for i in range(30)]
    for _ in range(10):                       # one address and location repeated 10 times
        for name, value in (("branch_code", "000"), ("branch_name", "Branch 000"), ("region", "R0"),
                            ("channel", "A"), ("addr", "A0"), ("loc", "L0")):
            data[name].append(value)
        data["txn_no"].append(str(len(data["txn_no"])))
    rel = relationships_of(pl.DataFrame(data))
    assert all(not ({"addr", "loc"} <= set(group)) for group in rel["same_information"])


# Relationship groups (panel headings, and the tendency rule): checked in
# order: identity A with ID-like B, both ID-like, identity B, geography B.
def col(name, inferred="String", validation=None):
    return {"name": name, "inferred_type": inferred, "validation_type": validation}


GROUP_CASES = [
    (col("panno"), col("mdmid", "Identifier"), "duplicates"),
    (col("email", validation="Email"), col("legacycode", "Code"), "duplicates"),
    (col("vcmob"), col("doctor_id"), "duplicates"),
    (col("memrecno", "Identifier"), col("srcrecno", "Identifier"), "id"),
    (col("memrecno", "Identifier"), col("CityCode", "Code"), "id"),
    (col("name"), col("panno"), "identity"), (col("email"), col("pan"), "identity"),
    (col("name"), col("Mobile", validation="Phone Number"), "identity"), (col("name"), col("vcmob"), "identity"),
    (col("name"), col("PhoneNo"), "identity"), (col("name"), col("contact", "Phone Number"), "identity"),
    (col("name"), col("aadhaar_no"), "identity"), (col("mdmid", "Identifier"), col("pan"), "identity"),
    (col("memrecno", "Identifier"), col("City"), "geography"), (col("name"), col("State"), "geography"),
    (col("name"), col("zipcode"), "geography"), (col("name"), col("pin", "Postal Code"), "geography"),
    (col("name"), col("Geography"), "geography"), (col("name"), col("Zone"), "geography"),
    (col("name"), col("district_name"), "geography"), (col("pan"), col("state"), "geography"),
    (col("name"), col("speciality"), "other"), (col("name"), col("Panel"), "other"),
    (col("CityCode", "Code"), col("name"), "other"), (col("pan"), col("name"), "other"),
]


@pytest.mark.parametrize("a, b, group", GROUP_CASES)
def test_relationship_group(a, b, group):
    assert profiler_module.relationship_group(a, b) == group


# A tendency: an exception from an ID-like or identity column A to a
# geography column B (a doctor's state can change), however many rows.
def tendency_table(a_name="doctor_id", b_name="state", rows_per_value=5):
    ids = [i for i in range(600) for _ in range(rows_per_value)]
    b = [f"S{i % 10}" for i in ids]
    for row, i in enumerate(ids):
        if i % 50 == 0 and row % rows_per_value == 1:
            b[row] = f"S{(i + 1) % 10}"
    prefix = "ABCDE" if a_name == "pan" else "D"
    return pl.DataFrame({a_name: [f"{prefix}{i:05d}" for i in ids], b_name: b,
                         "visit_no": [str(r) for r in range(len(ids))]})


def pairs_of(items):
    return [(e["determinant"], e["dependent"]) for e in items]


@pytest.mark.parametrize("a_name", ["doctor_id", "pan"])
def test_an_id_or_identity_to_geography_exception_is_a_tendency(a_name):
    rel = relationships_of(tendency_table(a_name))
    assert (a_name, "state") not in pairs_of(rel["exceptions"])
    tendency = next(e for e in rel["tendencies"] if (e["determinant"], e["dependent"]) == (a_name, "state"))
    assert (tendency["tested_values"], tendency["inconsistent_values"], tendency["rows"]) == (600, 12, 3000)
    assert tendency["consistency_percentage"] == 98.0 and tendency["examples"]
    assert rel["tendencies_hidden"] == 0


@pytest.mark.parametrize("a_name, b_name", [("city", "state"), ("doctor_id", "speciality")])
def test_other_exceptions_stay_exceptions(a_name, b_name):
    rel = relationships_of(tendency_table(a_name, b_name))
    assert (a_name, b_name) in pairs_of(rel["exceptions"])
    assert rel["tendencies"] == []


# Fixed-location entities (a branch, a store) don't move: an exception from
# their ID to geography stays an exception.
@pytest.mark.parametrize("a_name, b_name", [("branch_code", "region"), ("sol_id", "state"),
                                            ("branchid", "state"), ("Store Code", "city")])
def test_a_fixed_location_to_geography_stays_an_exception(a_name, b_name):
    rel = relationships_of(tendency_table(a_name, b_name))
    assert (a_name, b_name) in pairs_of(rel["exceptions"])
    assert rel["tendencies"] == []


@pytest.mark.parametrize("a, b, tendency", [
    (col("doctor_id"), col("state"), True), (col("pan"), col("state"), True),
    (col("officer_id"), col("state"), True), (col("consolidated_id"), col("state"), True),
    (col("branch_code", "Code"), col("region"), False), (col("sol_id"), col("state"), False),
    (col("OutletNo"), col("City"), False), (col("hospital_id"), col("district"), False),
    (col("location_code", "Code"), col("zone"), False), (col("city"), col("state"), False),
])
def test_tendency_rule(a, b, tendency):
    assert profiler_module.is_tendency(a, b) is tendency


def test_tendencies_are_limited_and_counted(monkeypatch):
    monkeypatch.setattr(profiler_module, "REL_EXCEPTION_LIMIT", 0)
    rel = relationships_of(tendency_table())
    assert rel["tendencies"] == [] and rel["tendencies_hidden"] >= 1
