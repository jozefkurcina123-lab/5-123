from decimal import Decimal as D

import pytest

from jedalen.subsidy import monthly_limit, subsidy_band, workdays


@pytest.mark.parametrize("total, count", [
    ("0", 0), ("4.19", 0), ("4.20", 1), ("8.39", 1), ("8.40", 2), ("12.59", 2), ("12.60", 3),
    ("15.59", 3), ("16.80", 4), ("20.59", 4), ("21.00", 5), ("33.59", 7), ("33.60", 8), ("50", 8),
])
def test_band_count_matches_tuke_table(total, count):
    band = subsidy_band(D(total))
    assert band.count == count
    assert band.value == D("2.40") * count


@pytest.mark.parametrize("total", ["15.60", "16.79", "20.60", "20.99"])
def test_gap_in_table_is_not_guessed(total):
    band = subsidy_band(D(total))
    assert band.status == "gap"
    assert band.count is None and band.value is None
    assert band.below.count + 1 == band.above.count


def test_next_threshold():
    assert subsidy_band(D("3.80")).next_lo == D("4.20")
    assert subsidy_band(D("5.00")).next_lo == D("8.40")
    assert subsidy_band(D("40")).next_lo is None


def test_workdays_and_monthly_limit():
    days = workdays(2026, 11)
    assert days[0] == "2026-11-02" and days[-1] == "2026-11-30"
    assert monthly_limit("2026-11") == len(days) * 2 == 42
