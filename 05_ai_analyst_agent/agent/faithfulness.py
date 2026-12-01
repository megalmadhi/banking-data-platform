"""The faithfulness check: does every number in an answer come from something the agent really saw?

Why: in run 3 the agent answered "Small business, 27.25%, 13,378 loans" while its query had returned
10,378. The asked-for fact was right, so the exam passed it, but a reader trusts every number.

How: collect every number the agent was allowed to use (the question, our instructions, the KPI
definitions and schema it looked up, the rows its queries returned) and check that each number in
the answer matches one of them, allowing only for the rounding the answer itself shows
("$2.85 billion" may stand for 2,847,282,831.43; "13,378" must be exactly 13,378).
Plain code, no AI: it is cheap, repeatable and can't be talked out of its result.
"""
import re

MULTIPLIERS = {"billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "thousand": 1e3, "k": 1e3}
SMALL_NUMBERS_ALLOWED = 10  # list numbers ("1."), "top 5", "2 queries": too common to demand a source

_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*(billion|bn|million|mn|thousand|m|k)?\b", re.IGNORECASE)


def number_mentions(text: str) -> list[tuple[float, float]]:
    """Every number in a text as (value, rounding step): '$2.85 billion' -> (2.85e9, 0.01e9)."""
    clean = (text or "").replace(" ", " ").replace(" ", " ")
    clean = re.sub(r"(?<=\d),(?=\d{3})", "", clean)  # 2,260,668 -> 2260668 (but not 'A, B')
    found = []
    for match in _NUMBER.finditer(clean):
        digits, unit = match.group(1), (match.group(2) or "").lower()
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        multiplier = MULTIPLIERS.get(unit, 1)
        found.append((float(digits) * multiplier, 10 ** -decimals * multiplier))
    return found


def numbers_in(text: str) -> list[float]:
    """All numbers in a text, with 'billion'/'million' applied: '$9.51 billion, 18.46 %' -> [9.51e9, 18.46]."""
    return [value for value, _ in number_mentions(text)]


def source_numbers(value) -> list[float]:
    """Every number inside a tool result, the question or a text, walking lists and dicts.
    Numbers in query rows are taken as they are (no text parsing, so '[2016, 67.47]' stays two numbers)."""
    found = []
    if isinstance(value, bool) or value is None:
        return found
    if isinstance(value, (int, float)):
        found.append(float(value))
    elif isinstance(value, dict):
        for item in value.values():
            found += source_numbers(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            found += source_numbers(item)
    else:
        text = str(value)
        try:
            found.append(float(text))  # a Decimal or a number stored as text
        except ValueError:
            found += numbers_in(text)
    return found


def unsupported_numbers(answer: str, sources: list[float]) -> list[float]:
    """The numbers in the answer that match nothing the agent saw (empty list = faithful).
    A source may be shown rounded (to the answer's own precision) or as a percentage (0.1846 -> 18.46 %)."""
    candidates = set(sources) | {s * 100 for s in sources}
    missing = []
    for value, step in number_mentions(answer):
        if value.is_integer() and 0 <= value <= SMALL_NUMBERS_ALLOWED:
            continue
        tolerance = step * 0.5 + 1e-9 * max(abs(value), 1)
        if not any(abs(value - s) <= tolerance for s in candidates):
            missing.append(value)
    return missing
