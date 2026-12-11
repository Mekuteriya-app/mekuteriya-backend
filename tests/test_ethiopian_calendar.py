from datetime import date

import pytest

from mekuteriya_backend.ethiopian_calendar import (
    EthiopianDate,
    evangelist,
    fasika,
    fasts,
    gehad,
    genna,
    is_wednesday_friday_fast,
)

# Orthodox Easter (= ፋሲካ), Gregorian dates
ORTHODOX_EASTER = [
    date(2015, 4, 12), date(2016, 5, 1), date(2017, 4, 16), date(2018, 4, 8),
    date(2019, 4, 28), date(2020, 4, 19), date(2021, 5, 2), date(2022, 4, 24),
    date(2023, 4, 16), date(2024, 5, 5), date(2025, 4, 20), date(2026, 4, 12),
    date(2027, 5, 2), date(2028, 4, 16), date(2029, 4, 8), date(2030, 4, 28),
]


@pytest.mark.parametrize("easter", ORTHODOX_EASTER)
def test_fasika_is_orthodox_easter(easter):
    assert fasika(easter.year - 8).to_gregorian() == easter


def test_converting_dates():
    assert EthiopianDate(2016, 1, 1).to_gregorian() == date(2023, 9, 12)  # after a ጳጉሜን 6
    assert EthiopianDate(2017, 1, 1).to_gregorian() == date(2024, 9, 11)
    assert EthiopianDate.from_gregorian(date(2024, 5, 5)) == EthiopianDate(2016, 8, 27)  # ሚያዝያ 27
    assert EthiopianDate(2015, 13, 6).plus(1) == EthiopianDate(2016, 1, 1)
    with pytest.raises(ValueError):
        EthiopianDate(2016, 13, 6)  # ጳጉሜን 6 only in ዘመነ ሉቃስ
    for day in range(0, 3000, 7):  # there and back for eight years
        d = date(2020, 1, 1).toordinal() + day
        assert EthiopianDate.from_gregorian(date.fromordinal(d)).to_gregorian() == date.fromordinal(d)


def test_genna_is_always_7_january():
    assert evangelist(2016) == "ዮሐንስ" and genna(2016) == EthiopianDate(2016, 4, 28)
    assert evangelist(2017) == "ማቴዎስ" and genna(2017) == EthiopianDate(2017, 4, 29)
    for year in range(2010, 2030):
        assert genna(year).to_gregorian() == date(year + 8, 1, 7)


def test_the_fasts_of_2016():
    by_id = {f.id: f for f in fasts(2016)}
    g = {k: (f.start.to_gregorian(), f.end.to_gregorian()) for k, f in by_id.items()}
    assert by_id["tsome-nebiyat"].end == EthiopianDate(2016, 4, 27)  # ገና on ታኅሣሥ 28
    assert g["tsome-nenewe"] == (date(2024, 2, 26), date(2024, 2, 28))  # Monday to Wednesday
    assert g["abiy-tsom"] == (date(2024, 3, 11), date(2024, 5, 4))  # 55 days
    assert g["tsome-hawariat"] == (date(2024, 6, 24), date(2024, 7, 11))  # to ሐምሌ 4
    assert by_id["tsome-filseta"].start == EthiopianDate(2016, 12, 1)


def test_wednesday_friday_fast():
    assert is_wednesday_friday_fast(EthiopianDate.from_gregorian(date(2024, 3, 20)))  # Wednesday
    assert not is_wednesday_friday_fast(EthiopianDate.from_gregorian(date(2024, 3, 21)))  # Thursday
    assert not is_wednesday_friday_fast(EthiopianDate.from_gregorian(date(2024, 5, 8)))  # after ፋሲካ
    assert is_wednesday_friday_fast(EthiopianDate.from_gregorian(date(2024, 6, 26)))  # after the 50 days
    assert date(2026, 1, 7).weekday() == 2  # ገና 2018 is on a Wednesday: no fast
    assert not is_wednesday_friday_fast(genna(2018))


def test_gehad_moves_to_friday_on_a_weekend():
    weekday = lambda d: d.to_gregorian().weekday()
    for year in range(2010, 2040):
        day = gehad(year)
        tir_10 = EthiopianDate(year, 5, 10)
        if weekday(tir_10) < 5:
            assert day == tir_10
        else:  # Saturday or Sunday: the Friday before
            assert weekday(day) == 4 and 1 <= (tir_10.to_gregorian() - day.to_gregorian()).days <= 2
    assert EthiopianDate(2017, 5, 10).to_gregorian() == date(2025, 1, 18)  # a Saturday
    assert gehad(2017) == EthiopianDate(2017, 5, 9)
