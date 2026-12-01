"""Tests for the faithfulness check: every number in an answer must come from something the agent saw.
Free: no AI, no database. The first test is the real K16 answer from exam run 3 (2026-11-25).
"""
from agent.faithfulness import source_numbers, unsupported_numbers

K16_SOURCES = source_numbers([
    "Which loan purpose has the highest default rate?",
    {"rules": "finished loans issued 2007-2015; only purposes with 1,000+ loans"},
    {"columns": ["purpose_name", "default_rate_pct", "loan_cnt"], "rows": [["Small business", 27.25, 10378]]},
])


def test_the_real_k16_mistake_is_caught():
    answer = ("Small business - 27.25% default rate (13,378 loans issued 2007-2015, "
              "meeting the >=1,000-loan threshold).")
    assert unsupported_numbers(answer, K16_SOURCES) == [13378]


def test_the_corrected_k16_answer_is_faithful():
    answer = "Small business - 27.25% default rate (10,378 loans issued 2007-2015, at least 1,000 loans)."
    assert unsupported_numbers(answer, K16_SOURCES) == []


def test_rounding_shown_in_the_answer_is_allowed():
    sources = [2847282831.43, 18.46, 2260668]
    assert unsupported_numbers("$2.85 billion, 18.5 %, 2.26 million loans", sources) == []


def test_a_wrong_digit_is_not_excused_as_rounding():
    sources = [2847282831.43, 18.46]
    assert unsupported_numbers("$2.95 billion and 18.6 %", sources) == [2.95e9, 18.6]


def test_a_neighbouring_year_is_not_accepted():
    assert unsupported_numbers("loans issued in 2016", [2015]) == [2016]


def test_a_share_shown_as_a_percentage_is_allowed():
    assert unsupported_numbers("18.46 % of loans defaulted", [0.1846]) == []


def test_small_list_numbers_need_no_source():
    assert unsupported_numbers("1. Grade A 2. Grade B, the top 5", []) == []


def test_query_rows_keep_their_numbers_apart():
    # read as text, "[2016, 67.47]" could merge into one number; rows are read value by value
    assert source_numbers({"rows": [[2016, 67.47]]}) == [2016, 67.47]


def test_decimal_values_stored_as_text_are_read():
    assert source_numbers({"rows": [["9510384856.44"]]}) == [9510384856.44]
