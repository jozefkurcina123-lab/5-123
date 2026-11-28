from decimal import Decimal as D

import pytest

from jedalen.subsidy import TIERS, monthly_limit, subsidy_band, workdays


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


def test_tiers_cover_all_bands_from_table():
    assert [t.threshold for t in TIERS] == [D(x) for x in
                                            ("4.20", "8.40", "12.60", "16.80", "21.00", "25.20", "29.40", "33.60")]
    assert [t.value for t in TIERS] == [D("2.40") * n for n in range(1, 9)]
