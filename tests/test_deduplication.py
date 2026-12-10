"""Comprehensive integration and unit tests for Outlets Deduplication."""

import pytest
from deduplicator import OutletRecord, OutletsDeduplicator
from config import STATUS_IDENTICAL, STATUS_SIMILAR, STATUS_UNIQUE

COL_INDICES = {
    'id': 0,
    'Name': 1,
    'Юридическое название': 2,
    'AccountingSystemAddress': 3,
    'Street': 4,
    'IsVendor': 5,
    'Подсеть': 6,
    'Формат ТТ': 7,
    'Направление дистрибуции': 8,
    'Дистрибьютор': 9,
    'minDate': 10,
}


def make_row(id_val, name, addr, is_vendor, dist="Сладкая жизнь плюс ООО", subnetwork="Ru_Test", street=None):
    return (
        str(id_val),
        name,
        "ООО Тест",
        addr,
        street if street is not None else ("Россия, " + addr),
        str(is_vendor),
        subnetwork,
        "MD",
        "food",
        dist,
        "2020-01-01"
    )


def test_different_house_numbers_never_merge():
    """Points with different house numbers must NEVER merge."""
    r1 = make_row(1, "Магазин Магнит", "г. Москва, ул. Ленина, д. 5", 0)
    r2 = make_row(2, "Магазин Магнит", "г. Москва, ул. Ленина, д. 7", 0)

    records = [OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 2
    # Different groups
    id1, status1, _ = results[0]
    id2, status2, _ = results[1]
    assert id1 != id2
    assert status1 == STATUS_UNIQUE
    assert status2 == STATUS_UNIQUE


def test_matching_by_store_code_identical():
    """Outlets matching by internal store code at the same address get STATUS_IDENTICAL."""
    # Master point
    r_master = make_row(100, "X5 H085", "Пермский край, г. Кудымкар, ул. 50 лет Октября, 21", 1, "ПЯТЁРОЧКА")
    # Distributor point
    r_distrib = make_row(200, "Дискаунтер_H085", "Пермский край, Кудымкар, 50 лет Октября ул 21", 0, "ПЯТЁРОЧКА")

    records = [OutletRecord(0, r_master, COL_INDICES), OutletRecord(1, r_distrib, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 2
    id1, status1, row1 = results[0]
    id2, status2, row2 = results[1]

    # Both in same group
    assert id1 == id2
    assert status1 == STATUS_IDENTICAL
    assert status2 == STATUS_IDENTICAL
    # Master point is first in group
    assert row1[COL_INDICES['IsVendor']] == '1'
    assert row2[COL_INDICES['IsVendor']] == '0'


def test_national_network_isolation_between_competitors():
    """National networks (Tander vs Pyaterochka) at same address must NOT merge with each other."""
    r_magnit = make_row(1, "Магнит", "г. Самара, ул. Мира, 10", 0, "ТАНДЕР АО (take-off) с 01.04.2018")
    r_pyaterochka = make_row(2, "Пятерочка", "г. Самара, ул. Мира, 10", 0, "ПЯТЁРОЧКА")

    records = [OutletRecord(0, r_magnit, COL_INDICES), OutletRecord(1, r_pyaterochka, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 2
    assert results[0][0] != results[1][0]  # Different group IDs


def test_new_national_networks_isolation():
    """Verify that 'ДЕТСКИЙ МИР ПАО' and 'Атак take off c 01.01.2019' are recognized as national networks."""
    r_dm = make_row(1, "Детский мир", "г. Москва, ул. Ленина, 10", 0, "ДЕТСКИЙ МИР ПАО")
    r_atak = make_row(2, "Атак", "г. Москва, ул. Ленина, 10", 0, "Атак take off c 01.01.2019")
    r_reg = make_row(3, "Магазин", "г. Москва, ул. Ленина, 10", 0, "Сладкая жизнь плюс ООО")

    rec_dm = OutletRecord(0, r_dm, COL_INDICES)
    rec_atak = OutletRecord(1, r_atak, COL_INDICES)
    rec_reg = OutletRecord(2, r_reg, COL_INDICES)

    assert rec_dm.is_national is True
    assert rec_atak.is_national is True
    assert rec_reg.is_national is False

    dedup = OutletsDeduplicator([rec_dm, rec_atak, rec_reg])
    results = dedup.run()

    # None of the 3 should merge into the same group
    group_ids = {res[0] for res in results}
    assert len(group_ids) == 3


def test_regular_distributors_can_merge():
    """Different regular distributors delivering to the same store can merge."""
    r_dist1 = make_row(1, "Продукты Малинка №604", "г. Бор, Заводская ул, д. 5а", 0, "Сладкая жизнь плюс ООО")
    r_dist2 = make_row(2, "Маг. Малинка №604", "г. Бор, Заводская ул, д. 5а", 0, "ХИМБЫТОПТТОРГ ООО")

    records = [OutletRecord(0, r_dist1, COL_INDICES), OutletRecord(1, r_dist2, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 2
    assert results[0][0] == results[1][0]  # Same group ID


def test_unmatched_master_records_are_excluded():
    """Master records (IsVendor = 1) that did not match any distributor records are excluded from results."""
    r_master_unmatched = make_row(999, "Одиночный Магазин X", "г. Казань, ул. Баумана, 1", 1, "Сплат?Глобал")
    r_distrib_other = make_row(111, "Продукты", "г. Уфа, ул. Ленина, 15", 0, "Сладкая жизнь плюс ООО")

    records = [OutletRecord(0, r_master_unmatched, COL_INDICES), OutletRecord(1, r_distrib_other, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    # The master record must NOT be in the results!
    assert len(results) == 1
    assert results[0][2][COL_INDICES['id']] == '111'
    assert results[0][1] == STATUS_UNIQUE


def test_multiple_distributors_match_single_master():
    """Multiple distributor outlets can match to the same master outlet."""
    r_master = make_row(1, "Малинка №592", "г. Нижний Новгород, Кировская ул, 9а", 1, "Сплат?Глобал")
    r_d1 = make_row(2, "Стелс ООО маг.Малинка №592", "Нижегородская обл, Нижний Новгород г, Кировская ул, дом № 9А", 0, "Сладкая жизнь плюс ООО")
    r_d2 = make_row(3, "Горшкова Е.А ИП маг.Малинка № 592", "Нижегородская область обл, Нижний Новгород г, Кировская ул, дом № 9а", 0, "ХИМБЫТОПТТОРГ ООО")

    records = [
        OutletRecord(0, r_master, COL_INDICES),
        OutletRecord(1, r_d1, COL_INDICES),
        OutletRecord(2, r_d2, COL_INDICES)
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 3
    # All 3 have the same group ID
    assert results[0][0] == results[1][0] == results[2][0]
    # Master row is first
    assert results[0][2][COL_INDICES['IsVendor']] == '1'


def test_individual_row_status_with_different_legal_entities():
    """
    If a distributor outlet matches master by name exactly, it gets STATUS_IDENTICAL.
    If another distributor outlet at the same store has a different legal entity (e.g. Перминов vs Люкс),
    it gets STATUS_SIMILAR.
    """
    r_master = make_row(1, "Люкс ООО маг.Малинка №604", "Нижегородская обл, Бор г, Заводская ул, дом № 5а", 1, "Сплат?Глобал")
    r_d_exact = make_row(2, "Люкс ООО маг.Малинка №604", "Нижегородская обл, Бор г, Заводская ул, дом № 5а", 0, "Сладкая жизнь плюс ООО")
    r_d_diff_entity = make_row(3, "Перминов В.В ИП маг.Малинка № 604", "Нижегородская область обл, Бор г, Заводская ул, дом № 5А", 0, "Сладкая жизнь плюс ООО")

    records = [
        OutletRecord(0, r_master, COL_INDICES),
        OutletRecord(1, r_d_exact, COL_INDICES),
        OutletRecord(2, r_d_diff_entity, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 3
    # All share the same group ID
    assert results[0][0] == results[1][0] == results[2][0]

    # Master is IDENTICAL because it has an exact match
    assert results[0][1] == STATUS_IDENTICAL
    # Exact distributor point is IDENTICAL
    assert results[1][1] == STATUS_IDENTICAL
    # Distributor point with different legal entity is SIMILAR
    assert results[2][1] == STATUS_SIMILAR


def test_missing_house_and_alphanumeric_store_codes():
    """
    Outlets with missing house numbers ('б/н', 'n/a' or omitted) and alphanumeric store codes
    (like '304S') from national networks must merge with status STATUS_IDENTICAL.
    """
    r_master = make_row(10, "Пятерочка 304S", "Ставропольский край, Ессентуки, Октябрьская улица, б\\н", 1, "ПЯТЁРОЧКА")
    r_d1 = make_row(20, "Дискаунтер_304S", "Ставропольский край г.Ессентуки, Октябрьская ул", 0, "ПЯТЁРОЧКА")
    r_d2 = make_row(30, "Дискаунтер_304S", "Ставропольский край, Ессентуки, Октябрьская улица, n\\a", 0, "ПЯТЁРОЧКА")

    records = [
        OutletRecord(0, r_master, COL_INDICES),
        OutletRecord(1, r_d1, COL_INDICES),
        OutletRecord(2, r_d2, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 3
    # All share the same group ID
    assert results[0][0] == results[1][0] == results[2][0]
    # All get STATUS_IDENTICAL
    assert results[0][1] == STATUS_IDENTICAL
    assert results[1][1] == STATUS_IDENTICAL
    assert results[2][1] == STATUS_IDENTICAL


def test_same_code_different_cities_never_merge():
    """
    Outlets that share a store number (e.g. №118 or №149) but are in different cities/streets
    must NEVER merge together!
    """
    # Master outlet 1 in Dimitrovgrad
    r_dimitrovgrad = make_row(100, "№118 - Димитровград 1", "г. Димитровград, ул. Московска", 1, "Сплат?Глобал")
    # Distributor outlet in Arzamas
    r_arzamas = make_row(200, "Торговый центр Скиф ООО Спар №118", "607247, Нижегородская обл, Арзамасский р-н, Выездное рп, Куликова ул, дом № 28а", 0, "Сладкая жизнь плюс ООО")

    records = [
        OutletRecord(0, r_dimitrovgrad, COL_INDICES),
        OutletRecord(1, r_arzamas, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    # Dimitrovgrad master has no matches, so it must be excluded!
    # Arzamas distributor point is unmatched, so it must be UNIQUE!
    assert len(results) == 1
    assert results[0][2][COL_INDICES['id']] == '200'
    assert results[0][1] == STATUS_UNIQUE


def test_different_store_codes_never_merge():
    """
    Two outlets of the same national distributor with different store codes
    (e.g. 5268 vs 5282) must NEVER merge.
    """
    r1 = make_row(1, "5268", "5268 ССИВ Москва г, ул Академика Волгина, д.15,к.3", 0, "СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018")
    r2 = make_row(2, "5282", "5282 ССИВ Москва г, аллея Долгопрудная, д.15, к. 4", 0, "СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018")

    records = [OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 2
    # Must have different group IDs
    assert results[0][0] != results[1][0]
    assert results[0][1] == STATUS_UNIQUE
    assert results[1][1] == STATUS_UNIQUE


def test_same_house_number_different_streets_never_merge():
    """
    Two outlets with the same house number in the same city but on different streets
    (e.g. Arbat 24 vs Osennyaya 24) must NEVER merge.
    """
    r1 = make_row(1, "Дискаунтер_363H", "Московская обл. г.Москва, Арбат ул 24", 0, "ПЯТЁРОЧКА")
    r2 = make_row(2, "Дискаунтер_6905", "Московская обл. г.Москва, Осенняя ул. 24", 0, "ПЯТЁРОЧКА")

    records = [OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 2
    assert results[0][0] != results[1][0]
    assert results[0][1] == STATUS_UNIQUE
    assert results[1][1] == STATUS_UNIQUE


def test_ssiv_stores_match_with_master_coverage_points():
    """
    Distributor stores for 'СОЮЗ СВ. ИОАННА ВОИНА ООО' (e.g. 5268 and 5282)
    must match with their corresponding master coverage points, while remaining in
    distinct groups from each other.
    """
    r_dist_5268 = make_row(
        1314, "5268", "5268 ССИВ Москва г, ул Академика Волгина, д.15,к.3", 0,
        dist="СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018"
    )
    r_mast_5268 = make_row(
        476912, "5268", "Москва г, Академика Волгина ул, 15, к 3", 1,
        dist="СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018"
    )
    r_dist_5282 = make_row(
        1327, "5282", "5282 ССИВ Москва г, аллея Долгопрудная, д.15, к. 4", 0,
        dist="СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018"
    )
    r_mast_5282 = make_row(
        476963, "5282", "Москва г, Долгопрудная аллея, 15, к 4", 1,
        dist="СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018"
    )

    records = [
        OutletRecord(0, r_dist_5268, COL_INDICES),
        OutletRecord(1, r_mast_5268, COL_INDICES),
        OutletRecord(2, r_dist_5282, COL_INDICES),
        OutletRecord(3, r_mast_5282, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 4

    # Find rows for 5268 and 5282
    group_5268 = [r for r in results if r[2][COL_INDICES['Name']] == "5268"]
    group_5282 = [r for r in results if r[2][COL_INDICES['Name']] == "5282"]

    assert len(group_5268) == 2
    assert len(group_5282) == 2

    # Group 5268 checks
    id_5268_1, status_5268_1, row_5268_1 = group_5268[0]
    id_5268_2, status_5268_2, row_5268_2 = group_5268[1]
    assert id_5268_1 == id_5268_2
    assert status_5268_1 == STATUS_IDENTICAL
    assert status_5268_2 == STATUS_IDENTICAL
    assert row_5268_1[COL_INDICES['IsVendor']] == "1"
    assert row_5268_2[COL_INDICES['IsVendor']] == "0"

    # Group 5282 checks
    id_5282_1, status_5282_1, row_5282_1 = group_5282[0]
    id_5282_2, status_5282_2, row_5282_2 = group_5282[1]
    assert id_5282_1 == id_5282_2
    assert status_5282_1 == STATUS_IDENTICAL
    assert status_5282_2 == STATUS_IDENTICAL
    assert row_5282_1[COL_INDICES['IsVendor']] == "1"
    assert row_5282_2[COL_INDICES['IsVendor']] == "0"

    # Different groups
    assert id_5268_1 != id_5282_1


def test_tander_strict_subnetwork_isolation():
    """
    For 'ТАНДЕР АО (take-off) с 01.04.2018', outlets with different 'Подсеть'
    (e.g. Ru_Магнит vs Ru_Аптека Магнит) must NEVER merge.
    """
    # Master point has Ru_Магнит
    r_master = make_row(
        281475778144109, "Аптека Санья", "Коми, Ухта г, Комсомольская пл, 8/12", 1,
        dist="Сплат?Глобал", subnetwork="Ru_Магнит"
    )
    # Distributor point has Ru_Аптека Магнит
    r_dist = make_row(
        166633189115438379, "Аптека Санья", "Коми, Ухта г, Комсомольская пл, 8/12", 0,
        dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Аптека Магнит"
    )

    records = [OutletRecord(0, r_master, COL_INDICES), OutletRecord(1, r_dist, COL_INDICES)]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    # The master record with no matches is excluded.
    # The distributor record is UNIQUE.
    assert len(results) == 1
    assert results[0][2][COL_INDICES['id']] == "166633189115438379"
    assert results[0][1] == STATUS_UNIQUE


def test_atak_code_matching_rule():
    """
    For 'Атак take off c 01.01.2019':
    - Outlets with identical codes match as IDENTICAL (even with different address formats).
    - Outlets with different codes NEVER merge (even at the exact same address).
    """
    # Same code 548, different address formats
    r1 = make_row(1, "Атак 548", "Московская обл, Одинцово г, Горки-10 п, 24А", 0, dist="Атак take off c 01.01.2019")
    r2 = make_row(2, "548", "(548) GORKI", 0, dist="Атак take off c 01.01.2019")
    # Different code 204
    r3 = make_row(3, "Атак 204", "Московская обл, Одинцово г, Горки-10 п, 24А", 0, dist="Атак take off c 01.01.2019")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 3
    # r1 and r2 are grouped together
    id1, s1, row1 = results[0]
    id2, s2, row2 = results[1]
    id3, s3, row3 = results[2]

    assert id1 == id2
    assert s1 == STATUS_IDENTICAL
    assert s2 == STATUS_IDENTICAL

    # r3 is in a separate group
    assert id3 != id1
    assert s3 == STATUS_UNIQUE


def test_pyaterochka_code_matching_rule():
    """
    For 'ПЯТЁРОЧКА':
    - Outlets with identical alphanumeric codes (e.g. S088) match as IDENTICAL.
    - Outlets with different codes NEVER merge.
    """
    r1 = make_row(10, "Пятерочка S088", "Московская обл. г.Москва, Масловка В.ул 4", 0, dist="ПЯТЁРОЧКА")
    r2 = make_row(20, "Дискаунтер_S088", "Москва г, Верхняя Масловка ул, 4", 0, dist="ПЯТЁРОЧКА")
    r3 = make_row(30, "Дискаунтер_3242", "Москва г, Верхняя Масловка ул, 4", 0, dist="ПЯТЁРОЧКА")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 3
    assert results[0][0] == results[1][0]
    assert results[0][1] == STATUS_IDENTICAL
    assert results[1][1] == STATUS_IDENTICAL

    assert results[2][0] != results[0][0]
    assert results[2][1] == STATUS_UNIQUE


def test_tander_name_and_subnetwork_matching_rule():
    """
    For 'ТАНДЕР АО (take-off) с 01.04.2018':
    - Outlets match IF AND ONLY IF both Name and Подсеть match identically!
    - If Name matches but Подсеть differs -> DO NOT MERGE.
    - If Подсеть matches but Name differs -> DO NOT MERGE.
    """
    # Identical Name and Subnetwork
    r1 = make_row(1, "Шаровница", "Московская обл, Воскресенск г, Виноградово п, стр 1", 0,
                  dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит")
    r2 = make_row(2, "Шаровница", "140230, Московская обл, Коммунистическая ул, д. 1", 0,
                  dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит")
    # Same Name, different Subnetwork
    r3 = make_row(3, "Шаровница", "Московская обл, Воскресенск г, Виноградово п, стр 1", 0,
                  dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит Косметика")
    # Different Name, same Subnetwork
    r4 = make_row(4, "Турома", "Московская обл, Воскресенск г, Виноградово п, стр 1", 0,
                  dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
        OutletRecord(3, r4, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 4
    # r1 and r2 are merged into one group
    assert results[0][0] == results[1][0]
    assert results[0][1] == STATUS_IDENTICAL
    assert results[1][1] == STATUS_IDENTICAL

    # r3 and r4 are each in their own separate unique groups
    assert results[2][0] != results[0][0]
    assert results[3][0] != results[0][0]
    assert results[2][0] != results[3][0]
    assert results[2][1] == STATUS_UNIQUE
    assert results[3][1] == STATUS_UNIQUE


def test_similarity_percentage_option(tmp_path):
    """
    Test include_similarity=True:
    - deduplicator.run returns 4-tuples with similarity scores.
    - write_excel_results outputs 'Similarity %' as the last column.
    """
    from excel_handler import write_excel_results, read_excel_data
    import openpyxl

    r1 = make_row(1, "Дискаунтер_S088", "Москва г, ул. Масловка, 4", 0, dist="ПЯТЁРОЧКА")
    r2 = make_row(2, "Пятерочка S088", "Москва г, ул. Масловка, 4", 0, dist="ПЯТЁРОЧКА")
    r3 = make_row(3, "Пятерочка 9999", "Москва г, ул. Ленина, 10", 0, dist="ПЯТЁРОЧКА")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 3
    # Check 4-tuple: (final_id, status, raw_row, sim_score)
    assert len(results[0]) == 4
    assert results[0][3] == 100.0
    assert results[1][3] == 100.0
    assert results[2][3] == 0.0

    # Write to Excel and verify
    out_file = tmp_path / "test_out.xlsx"
    headers = list(COL_INDICES.keys())
    write_excel_results(out_file, headers, results, include_similarity=True)

    wb = openpyxl.load_workbook(out_file, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))

    # Check header
    assert rows[0][0] == "Итоговый ID"
    assert rows[0][1] == "Статус"
    assert rows[0][-1] == "Similarity %"

    # Check data rows: identical rows have 1.0 (100%), unique has 0.0 (0%)
    assert rows[1][-1] == 1.0
    assert rows[2][-1] == 1.0
    assert rows[3][-1] == 0.0


def test_dixi_and_metro_code_matching():
    """
    Verify that Дикси and МЕТРО match by store code in isolation:
    - Same code -> identical.
    - Different code -> cannot merge.
    """
    # Dixi
    r_d1 = make_row(1, "Дикси ДИКСИ-77007", "Москва г, Тверская ул, 1", 0, dist="Дикси Юг АО (take-off) с 01.04.2018")
    r_d2 = make_row(2, "ДИКСИ-77007", "Москва г, ул. Тверская, дом 1", 0, dist="Дикси Юг АО (take-off) с 01.04.2018")
    r_d3 = make_row(3, "ДИКСИ-50879", "Москва г, Тверская ул, 1", 0, dist="Дикси Юг АО (take-off) с 01.04.2018")

    # Metro
    r_m1 = make_row(4, "МЕТРО 52", "Москва г, Ленинградское ш, 71", 0, dist="МЕТРО КЭШ ЭНД КЕРРИ ООО (take-off) с 01.04.2018")
    r_m2 = make_row(5, "52", "Москва г, Ленинградское ш, 71", 0, dist="МЕТРО КЭШ ЭНД КЕРРИ ООО (take-off) с 01.04.2018")
    r_m3 = make_row(6, "МЕТРО 318", "Москва г, Ленинградское ш, 71", 0, dist="МЕТРО КЭШ ЭНД КЕРРИ ООО (take-off) с 01.04.2018")

    records = [
        OutletRecord(0, r_d1, COL_INDICES),
        OutletRecord(1, r_d2, COL_INDICES),
        OutletRecord(2, r_d3, COL_INDICES),
        OutletRecord(3, r_m1, COL_INDICES),
        OutletRecord(4, r_m2, COL_INDICES),
        OutletRecord(5, r_m3, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 6

    # Dixi groups
    d1 = [r for r in results if r[2][COL_INDICES['id']] == '1'][0]
    d2 = [r for r in results if r[2][COL_INDICES['id']] == '2'][0]
    d3 = [r for r in results if r[2][COL_INDICES['id']] == '3'][0]

    assert d1[0] == d2[0]
    assert d1[1] == STATUS_IDENTICAL
    assert d2[1] == STATUS_IDENTICAL
    assert d3[0] != d1[0]
    assert d3[1] == STATUS_UNIQUE

    # Metro groups
    m1 = [r for r in results if r[2][COL_INDICES['id']] == '4'][0]
    m2 = [r for r in results if r[2][COL_INDICES['id']] == '5'][0]
    m3 = [r for r in results if r[2][COL_INDICES['id']] == '6'][0]

    assert m1[0] == m2[0]
    assert m1[1] == STATUS_IDENTICAL
    assert m2[1] == STATUS_IDENTICAL
    assert m3[0] != m1[0]
    assert m3[1] == STATUS_UNIQUE


def test_perekrestok_code_and_subnetwork_matching():
    """
    Verify that ПЕРЕКРЕСТОК ТД АО matches strictly by Store Code + Подсеть:
    - Same store code in Name and same Подсеть -> identical (even if Name string differs, e.g., 'Супермаркет_2280' vs 'Перекресток 2280').
    - Same store code, different Подсеть -> do NOT merge.
    - Different store code, same Подсеть -> do NOT merge.
    """
    r1 = make_row(10, "Супермаркет_2280", "Москва г, Совхозная ул, 41", 0,
                  dist="ПЕРЕКРЕСТОК ТД АО", subnetwork="Ru_Перекресток")
    r2 = make_row(20, "Перекресток 2280", "Москва, Совхозная ул, 41", 0,
                  dist="ПЕРЕКРЕСТОК ТД АО", subnetwork="Ru_Перекресток")
    r3 = make_row(30, "ПЕРЕКРЕСТОК ТД АО 2280 | совхозная-универсам", "г. Москва, ул. Совхозная, д. 41", 0,
                  dist="ПЕРЕКРЕСТОК ТД АО", subnetwork="Ru_Перекресток")
    # Different subnetwork (Карусель)
    r4 = make_row(40, "Супермаркет_2280", "Москва г, Совхозная ул, 41", 0,
                  dist="ПЕРЕКРЕСТОК ТД АО", subnetwork="Ru_Карусель")
    # Different code (2281)
    r5 = make_row(50, "Супермаркет_2281", "Москва г, Совхозная ул, 41", 0,
                  dist="ПЕРЕКРЕСТОК ТД АО", subnetwork="Ru_Перекресток")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
        OutletRecord(3, r4, COL_INDICES),
        OutletRecord(4, r5, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 5
    res1 = [r for r in results if r[2][COL_INDICES['id']] == '10'][0]
    res2 = [r for r in results if r[2][COL_INDICES['id']] == '20'][0]
    res3 = [r for r in results if r[2][COL_INDICES['id']] == '30'][0]
    res4 = [r for r in results if r[2][COL_INDICES['id']] == '40'][0]
    res5 = [r for r in results if r[2][COL_INDICES['id']] == '50'][0]

    # r1, r2, r3 merged into the same group
    assert res1[0] == res2[0] == res3[0]
    assert res1[1] == STATUS_IDENTICAL
    assert res2[1] == STATUS_IDENTICAL
    assert res3[1] == STATUS_IDENTICAL

    # r4 (different subnetwork) and r5 (different code) are separate unique groups
    assert res4[0] != res1[0]
    assert res5[0] != res1[0]
    assert res4[0] != res5[0]
    assert res4[1] == STATUS_UNIQUE
    assert res5[1] == STATUS_UNIQUE


def test_auchan_and_lenta_3digit_code_padding():
    """
    Verify 1- and 2-digit store codes are padded to 3 digits for Ашан and Лента:
    - ID 88664618376834150 (name '1') and ID 88664618385207909 (name '(001) MYTISHI') merge!
    - ID 88664618376833599 (name '36') and ID 88664617663859091 (name 'Ашан (036) KUNCEVO') merge!
    - Lenta 'Лента 1' and 'Лента 001' merge!
    """
    # Auchan example 1: 1 and (001) MYTISHI
    r_a1 = make_row("88664618376834150", "1", "Московская обл, Мытищи г, Осташковское ш, 1", 0,
                    dist="АШАН ООО (take-off) с 01.04.2018")
    r_a2 = make_row("88664618385207909", "(001) MYTISHI", "Московская область,гМытищи,Осташковское шоссе, 1, МКАД 91 км", 0,
                    dist="АШАН ООО (take-off) с 01.04.2018")

    # Auchan example 2: 36 and Ашан (036) KUNCEVO
    r_a3 = make_row("88664618376833599", "36", "Москва г, Ярцевская ул, 19", 0,
                    dist="АШАН ООО (take-off) с 01.04.2018")
    r_a4 = make_row("88664617663859091", "Ашан (036) KUNCEVO", "Московская область,гМосква,ул. Ярцевская, д.19,стр.1", 0,
                    dist="АШАН ООО (take-off) с 01.04.2018")

    # Lenta example: Лента 5 and Лента 005
    r_l1 = make_row("101", "Лента 5", "г. Санкт-Петербург, ул. Савушкина, 112", 0,
                    dist="Лента ООО (take-off) с 01.04.2018")
    r_l2 = make_row("102", "Лента 005", "Санкт-Петербург, Савушкина ул, 112", 0,
                    dist="Лента ООО (take-off) с 01.04.2018")

    records = [
        OutletRecord(0, r_a1, COL_INDICES),
        OutletRecord(1, r_a2, COL_INDICES),
        OutletRecord(2, r_a3, COL_INDICES),
        OutletRecord(3, r_a4, COL_INDICES),
        OutletRecord(4, r_l1, COL_INDICES),
        OutletRecord(5, r_l2, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 6

    # Auchan group 1: 1 and 001
    res_a1 = [r for r in results if r[2][COL_INDICES['id']] == "88664618376834150"][0]
    res_a2 = [r for r in results if r[2][COL_INDICES['id']] == "88664618385207909"][0]
    assert res_a1[0] == res_a2[0]
    assert res_a1[1] == STATUS_IDENTICAL
    assert res_a2[1] == STATUS_IDENTICAL

    # Auchan group 2: 36 and 036
    res_a3 = [r for r in results if r[2][COL_INDICES['id']] == "88664618376833599"][0]
    res_a4 = [r for r in results if r[2][COL_INDICES['id']] == "88664617663859091"][0]
    assert res_a3[0] == res_a4[0]
    assert res_a3[1] == STATUS_IDENTICAL
    assert res_a4[1] == STATUS_IDENTICAL

    # Auchan groups are distinct
    assert res_a1[0] != res_a3[0]

    # Lenta group: 5 and 005
    res_l1 = [r for r in results if r[2][COL_INDICES['id']] == "101"][0]
    res_l2 = [r for r in results if r[2][COL_INDICES['id']] == "102"][0]
    assert res_l1[0] == res_l2[0]
    assert res_l1[1] == STATUS_IDENTICAL
    assert res_l2[1] == STATUS_IDENTICAL


def test_globus_hypermarket_full_and_short_address_matching():
    """
    For 'ГИПЕРГЛОБУС ООО (take-off)':
    - Full-address records at the same hypermarket (e.g. 'Гипер Глобус Владимир 2', 'Глобус ВЛД', 'ВЛД', 'Владимир')
      must ALL merge into the SAME group with STATUS_IDENTICAL (100%).
    - A short-address record (Name: 'ВЛД', Addr: 'ВЛД') matching a full-address group must be added to that SAME
      group, but marked as STATUS_SIMILAR.
    """
    dist = "ГИПЕРГЛОБУС ООО (take-off)"
    # 4 full-address records at Suzdalskiy pr-kt 28
    r_full1 = make_row(1, "Гипер Глобус  Владимир 2", "Владимир, Суздальский пр-т, д. 28,", 0, dist=dist, subnetwork="Ru_Globus")
    r_full2 = make_row(2, "Владимир", "Владимир, Суздальский пр-т, д. 28,", 0, dist=dist, subnetwork="Ru_Globus")
    r_full3 = make_row(3, "Глобус ВЛД", "Владимирская обл, Владимир г, Суздальский пр-кт, 28", 0, dist=dist, subnetwork="Ru_Globus")
    r_full4 = make_row(4, "ВЛД", "Владимирская обл, Владимир г, Суздальский пр-кт, 28", 0, dist=dist, subnetwork="Ru_Globus")
    # 1 short-address record
    r_short = make_row(5, "ВЛД", "ВЛД", 0, dist=dist, subnetwork="Ru_Globus")

    records = [
        OutletRecord(0, r_full1, COL_INDICES),
        OutletRecord(1, r_full2, COL_INDICES),
        OutletRecord(2, r_full3, COL_INDICES),
        OutletRecord(3, r_full4, COL_INDICES),
        OutletRecord(4, r_short, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 5
    # All 5 must share the exact same group ID!
    group_ids = {r[0] for r in results}
    assert len(group_ids) == 1

    # Check statuses
    res_full1 = [r for r in results if r[2][COL_INDICES['id']] == '1'][0]
    res_full2 = [r for r in results if r[2][COL_INDICES['id']] == '2'][0]
    res_full3 = [r for r in results if r[2][COL_INDICES['id']] == '3'][0]
    res_full4 = [r for r in results if r[2][COL_INDICES['id']] == '4'][0]
    res_short = [r for r in results if r[2][COL_INDICES['id']] == '5'][0]

    assert res_full1[1] == STATUS_IDENTICAL
    assert res_full1[3] == 100.0
    assert res_full2[1] == STATUS_IDENTICAL
    assert res_full2[3] == 100.0
    assert res_full3[1] == STATUS_IDENTICAL
    assert res_full3[3] == 100.0
    assert res_full4[1] == STATUS_IDENTICAL
    assert res_full4[3] == 100.0

    # Short record is added to the group as SIMILAR
    assert res_short[1] == STATUS_SIMILAR
    assert res_short[3] == 75.0


def test_globus_short_address_only_matching():
    """
    If there are only short-address records (no full-address counterpart in the dataset),
    they merge with each other as STATUS_IDENTICAL.
    """
    dist = "ГИПЕРГЛОБУС ООО (take-off)"
    r1 = make_row(10, "ОДН", "ОДН", 0, dist=dist, subnetwork="Ru_Globus")
    r2 = make_row(20, "ОДН", "ОДН", 0, dist=dist, subnetwork="Ru_Globus")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 2
    assert results[0][0] == results[1][0]
    assert results[0][1] == STATUS_IDENTICAL
    assert results[1][1] == STATUS_IDENTICAL
    assert results[0][3] == 100.0
    assert results[1][3] == 100.0


def test_globus_dynamic_acronym_matching_unknown_city():
    """
    Verify dynamic acronym matching for a new city not present in the dictionary.
    E.g. abbreviation 'НКР' matches 'Некрасовка' at the same street/house.
    """
    dist = "ГИПЕРГЛОБУС ООО (take-off)"
    r1 = make_row(100, "Глобус НКР", "Москва, Покровская ул, 10", 0, dist=dist, subnetwork="Ru_Globus")
    r2 = make_row(200, "Гипер Глобус Некрасовка", "Москва г, ул. Покровская, дом 10", 0, dist=dist, subnetwork="Ru_Globus")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 2
    assert results[0][0] == results[1][0]
    assert results[0][1] == STATUS_IDENTICAL
    assert results[1][1] == STATUS_IDENTICAL


def test_globus_different_cities_never_merge():
    """
    Different Globus stores (e.g. Vladimir vs Ryazan) must NEVER merge.
    """
    dist = "ГИПЕРГЛОБУС ООО (take-off)"
    r_vld = make_row(1, "Глобус ВЛД", "Владимирская обл, Владимир г, Суздальский пр-кт, 28", 0, dist=dist, subnetwork="Ru_Globus")
    r_ryaz = make_row(2, "Глобус РЯЗ", "Рязанская обл, Рязанский р-н, Дядьково с, 1", 0, dist=dist, subnetwork="Ru_Globus")

    records = [
        OutletRecord(0, r_vld, COL_INDICES),
        OutletRecord(1, r_ryaz, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run()

    assert len(results) == 2
    assert results[0][0] != results[1][0]
    assert results[0][1] == STATUS_UNIQUE
    assert results[1][1] == STATUS_UNIQUE


def test_globus_elektrostal_address_variants_merge():
    """
    Records with different address formulations (e.g. 'Массив 1 тер, стр 2' vs 'массив 1, стр. 2')
    and short address records ('ЭЛС') must all merge into a single group for that hypermarket.
    """
    dist = "ГИПЕРГЛОБУС ООО (take-off)"
    r1 = make_row(101, "Гипер Глобус  Электросталь 9", "Электросталь, Ногинский р-н, пос. Случайный, массив 1, стр. 2,", 0, dist=dist, subnetwork="Ru_Globus")
    r2 = make_row(102, "ЭЛС", "Московская обл, Электросталь г, Случайный п, Массив 1 тер, стр 2", 0, dist=dist, subnetwork="Ru_Globus")
    r3 = make_row(103, "ЭЛС", "ЭЛС", 0, dist=dist, subnetwork="Ru_Globus")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 3
    # All 3 records must be in the same group!
    assert results[0][0] == results[1][0] == results[2][0]

    # Full address records must be STATUS_IDENTICAL (100.0%)
    res_full1 = [r for r in results if r[2][COL_INDICES['id']] == '101'][0]
    res_full2 = [r for r in results if r[2][COL_INDICES['id']] == '102'][0]
    res_short = [r for r in results if r[2][COL_INDICES['id']] == '103'][0]

    assert res_full1[1] == STATUS_IDENTICAL
    assert res_full1[3] == 100.0
    assert res_full2[1] == STATUS_IDENTICAL
    assert res_full2[3] == 100.0

    # Short address record must be STATUS_SIMILAR (75.0%)
    assert res_short[1] == STATUS_SIMILAR
    assert res_short[3] == 75.0


def test_detskiy_mir_different_streets_and_names_never_merge():
    """
    Two outlets in the same settlement with the same house number ('2')
    but on different streets (e.g. ул. Никитина vs ул. Хабарова) and with different mall names
    must NEVER merge into the same group.
    """
    dist = "ДЕТСКИЙ МИР ПАО"
    r1 = make_row(
        323696223217277690,
        "ДМ Московский Столица",
        "г.Москва, г.Московский,Никитина,2",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )
    r2 = make_row(
        323696223217278702,
        "ДМ Московский Новомосковский",
        "Московский,ул.Хабарова,2",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 2
    # Must NOT be in the same group!
    assert results[0][0] != results[1][0]
    # Both must be STATUS_UNIQUE
    assert results[0][1] == STATUS_UNIQUE
    assert results[1][1] == STATUS_UNIQUE


def test_detskiy_mir_naberezhnye_chelny_different_streets_never_merge():
    """
    Two Detskiy Mir outlets in Naberezhnye Chelny with base house '2'
    on different streets (Сююмбике пр-кт vs наб. Габдуллы Тукая)
    must NEVER merge into the same group.
    """
    dist = "ДЕТСКИЙ МИР ПАО"
    r1 = make_row(
        323696223217289820,
        "ДМ Набережные Челны Омега",
        "Набережные Челны,Сююмбике пр-кт,2/19",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )
    r2 = make_row(
        323696223217290599,
        "ДМ Набережные Челны Эссен",
        "Набережные Челны,наб.Габдуллы Тукая,2",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 2
    assert results[0][0] != results[1][0]
    assert results[0][1] == STATUS_UNIQUE
    assert results[1][1] == STATUS_UNIQUE


def test_detskiy_mir_identical_name_incomplete_address_matches_as_similar():
    """
    Detskiy Mir outlets with 100% identical store names but incomplete physical address
    (e.g. city only vs street only) must merge into the same group with STATUS_SIMILAR (75.0%).
    """
    dist = "ДЕТСКИЙ МИР ПАО"
    # Pair 1: Voronezh Lastochkino
    r1 = make_row(
        323696223230757975,
        "ДМ Воронеж Ласточкино",
        "г Воронеж",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )
    r2 = make_row(
        323696223234410929,
        "ДМ Воронеж Ласточкино",
        "Острогожская",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )
    # Pair 2: Yekaterinburg Megapolis
    r3 = make_row(
        323696223230757987,
        "ДМ Екатеринбург Мегаполис",
        "г Екатеринбург",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )
    r4 = make_row(
        323696223234410937,
        "ДМ Екатеринбург Мегаполис",
        "8 марта",
        0,
        dist=dist,
        subnetwork="Ru_Детский мир"
    )

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
        OutletRecord(3, r4, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    assert len(results) == 4

    # Pair 1 must be in the same group
    res_vor1 = [r for r in results if r[2][COL_INDICES['id']] == '323696223230757975'][0]
    res_vor2 = [r for r in results if r[2][COL_INDICES['id']] == '323696223234410929'][0]
    assert res_vor1[0] == res_vor2[0]
    assert res_vor1[1] == STATUS_IDENTICAL
    assert res_vor2[1] == STATUS_SIMILAR
    assert res_vor2[3] == 75.0

    # Pair 2 must be in the same group
    res_ekb1 = [r for r in results if r[2][COL_INDICES['id']] == '323696223230757987'][0]
    res_ekb2 = [r for r in results if r[2][COL_INDICES['id']] == '323696223234410937'][0]
    assert res_ekb1[0] == res_ekb2[0]
    assert res_ekb1[1] == STATUS_IDENTICAL
    assert res_ekb2[1] == STATUS_SIMILAR
    assert res_ekb2[3] == 75.0

    # Pairs must be in different groups from each other
    assert res_vor1[0] != res_ekb1[0]


def test_detskiy_mir_format_separation():
    """
    Outlets of 'ДЕТСКИЙ МИР ПАО' with different format prefixes
    ('ДМ', 'ДМ МИНИ', 'ЗОО', 'РЦ') must NEVER merge with each other,
    even at the identical physical address.
    """
    dist = "ДЕТСКИЙ МИР ПАО"
    # Case 1: ДМ vs ЗОО at the exact same address (Видное, ул. Радужная, 2)
    r1 = make_row(101, "ДМ Видное Ларец", "Видное, Московской обл.,ул.Радужная,2", 0, dist=dist, subnetwork="Ru_Детский мир")
    r2 = make_row(102, "ЗОО Видное Ларец", "Видное,ул.Радужная,2", 0, dist=dist, subnetwork="Ru_Детский мир")

    # Case 2: ДМ vs ДМ МИНИ at the same address
    r3 = make_row(103, "ДМ Самара Аврора", "Самара, Аэродромная ул, д. 47", 0, dist=dist, subnetwork="Ru_Детский мир")
    r4 = make_row(104, "ДМ МИНИ Самара Аврора", "Самара, Аэродромная ул, д. 47", 0, dist=dist, subnetwork="Ru_Детский мир")

    # Case 3: ДМ vs РЦ
    r5 = make_row(105, "РЦ Крёкшино-ИМ", "д.Крекшино, Терминальный пр-зд, стр.4", 0, dist=dist, subnetwork="Ru_Детский мир")
    r6 = make_row(106, "ДМ Крёкшино-ИМ", "д.Крекшино, Терминальный пр-зд, стр.4", 0, dist=dist, subnetwork="Ru_Детский мир")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
        OutletRecord(3, r4, COL_INDICES),
        OutletRecord(4, r5, COL_INDICES),
        OutletRecord(5, r6, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    # Every outlet must be in its own separate unique group
    group_ids = [r[0] for r in results]
    assert len(set(group_ids)) == 6
    for r in results:
        assert r[1] == STATUS_UNIQUE


def test_highway_km_deduplication_pyatnitskoe():
    """
    Outlets on a major highway recorded with variations (highway+km+house, km+house,
    trailing comma without house number, genitive vs nominative street forms,
    and border cities Moscow vs Krasnogorsk) must all merge into a single group.
    """
    dist = "ОКЕЙ ООО (take off)"
    r1 = make_row(1, "ГМ Москва Пятницкое", "Московская обл, Красногорск г, 7-й (автодорога Пятницкое шоссе тер.) км, 2", 0, dist=dist, subnetwork="Ru_О'Кей", street=" влд 2")
    r2 = make_row(2, "ГМ Москва Пятницкое", "Московская обл, Красногорск г, 7-й (автодорога Пятницкое шоссе тер.) км, 2", 0, dist=dist, subnetwork="Ru_О'Кей", street=" ")
    r3 = make_row(3, "ГМ Москва Пятницкое", "Московская обл, Красногорск г, 7-й км, 2", 0, dist=dist, subnetwork="Ru_О'Кей", street="Россия, Московская обл, Красногорск г, автодорога Пятницкое шоссе, 7-й км д 2")
    r4 = make_row(4, "ГМ Москва Пятницкое", "Москва г, Пятницкое ш, 7-й км, 2", 0, dist=dist, subnetwork="Ru_О'Кей", street=" ")
    r5 = make_row(5, "ГМ Москва Пятницкое", "Москва г, Пятницкое ш, 7-й км,", 0, dist=dist, subnetwork="Ru_О'Кей", street=" ")
    r6 = make_row(6, "ГМ Москва Пятницкое 7 км", "Московская область.,г.Москва,7 км Пятницкого ш., вл. 2", 0, dist=dist, subnetwork="Ru_О'Кей", street="Россия, Московская обл, Красногорск г, Отрадное п, Пятницкое ш ")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
        OutletRecord(3, r4, COL_INDICES),
        OutletRecord(4, r5, COL_INDICES),
        OutletRecord(5, r6, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    # All 6 records must merge into ONE single group!
    group_ids = [r[0] for r in results]
    assert len(set(group_ids)) == 1
    # First record is group anchor (IDENTICAL), other matched records are IDENTICAL
    for r in results:
        assert r[1] == STATUS_IDENTICAL


def test_border_agglomeration_deduplication_tallinskoe():
    """
    Outlets on Tallinskoye Highway 27 recorded under Saint Petersburg vs Leningrad Oblast (Villozi / Lomonosovsky)
    must merge into one group with STATUS_IDENTICAL.
    """
    dist = "ОКЕЙ ООО (take off)"
    r1 = make_row(10, "ГМ СПб Таллинское", "Ленинградская обл, Ломоносовский р-н, Таллинское ш, 27", 0, dist=dist, subnetwork="Ru_О'Кей", street="Россия, Ленинградская обл, Ломоносовский р-н, Виллози гп, Дом 27 ")
    r2 = make_row(20, "ГМ СПб Таллинское", "Ленинградская обл, Ломоносовский р-н, Виллози гп, Таллинское ш, 27", 0, dist=dist, subnetwork="Ru_О'Кей", street="Россия, Ленинградская обл, Ломоносовский р-н, Таллинское ш д 27")
    r3 = make_row(30, "ГМ СПб Таллинское", "Ленинградская обл, Ломоносовский р-н, Виллози д, Таллинское ш, 27", 0, dist=dist, subnetwork="Ru_О'Кей", street="Россия, Ленинградская обл, Ломоносовский р-н, Виллози гп, Дом 27 ")
    r4 = make_row(40, "ГМ СПб Таллинское", "Санкт-Петербург г, Таллинское ш, 27", 0, dist=dist, subnetwork="Ru_О'Кей", street="Россия, Санкт-Петербург г, Старо-Паново, Таллинское ш д 27")
    r5 = make_row(50, "ГМ СПб Таллинское", "Ленинградская обл, Ломоносовский р-н, Таллинское ш, 27", 0, dist=dist, subnetwork="Ru_О'Кей", street="Россия, Ленинградская обл, Ломоносовский р-н, Таллинское ш д 27")

    records = [
        OutletRecord(0, r1, COL_INDICES),
        OutletRecord(1, r2, COL_INDICES),
        OutletRecord(2, r3, COL_INDICES),
        OutletRecord(3, r4, COL_INDICES),
        OutletRecord(4, r5, COL_INDICES),
    ]
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=True)

    # All 5 records must merge into ONE single group!
    group_ids = [r[0] for r in results]
    assert len(set(group_ids)) == 1
    for r in results:
        assert r[1] == STATUS_IDENTICAL


def test_national_network_coverage_scoping_semicolon_distributors():
    """
    Coverage points (IsVendor == 1) specify semicolon-separated distributor names
    in 'Дистрибьютор'. National retail networks (NATIONAL_NETWORKS) are strictly scoped:
    - Coverage point ONLY matches national distributors that are listed in its distributor column.
    - National distributors NOT listed in the semicolon string are strictly rejected (score 0.0).
    - Regular non-national distributors are NOT subject to this restriction and can match.
    """
    from deduplicator import calculate_outlet_match_score

    # 1. Master point with 2 national distributors allowed
    r_master = make_row(
        100, "Ашан 045", "Москва г, ул. Вавилова, 3", 1,
        dist="АШАН ООО (take-off) с 01.04.2018; ОКЕЙ ООО (take off)"
    )
    rec_master = OutletRecord(0, r_master, COL_INDICES)
    assert rec_master.allowed_distributors == {
        "АШАН ООО (take-off) с 01.04.2018",
        "ОКЕЙ ООО (take off)",
    }

    # 1a. Matching national distributor (АШАН)
    r_ashan = make_row(201, "АШАН 045", "Москва г, ул. Вавилова, 3", 0, dist="АШАН ООО (take-off) с 01.04.2018")
    rec_ashan = OutletRecord(1, r_ashan, COL_INDICES)
    score_ashan, exact_ashan = calculate_outlet_match_score(rec_master, rec_ashan)
    assert exact_ashan is True
    assert score_ashan >= 95.0

    # 1b. Matching national distributor (О'КЕЙ)
    r_okey = make_row(202, "ГМ ОКЕЙ Вавилова", "Москва г, ул. Вавилова, 3", 0, dist="ОКЕЙ ООО (take off)", subnetwork="Ru_О'Кей")
    rec_okey = OutletRecord(2, r_okey, COL_INDICES)
    score_okey, _ = calculate_outlet_match_score(rec_master, rec_okey)
    assert score_okey > 0.0

    # 1c. Non-allowed national distributor (ПЯТЁРОЧКА) with identical store code & address -> STRICT REJECT
    r_pyat = make_row(203, "Пятерочка 045", "Москва г, ул. Вавилова, 3", 0, dist="ПЯТЁРОЧКА")
    rec_pyat = OutletRecord(3, r_pyat, COL_INDICES)
    score_pyat, exact_pyat = calculate_outlet_match_score(rec_master, rec_pyat)
    assert exact_pyat is False
    assert score_pyat == 0.0

    # 1d. Non-allowed national distributor (ТАНДЕР / Магнит) with identical address -> STRICT REJECT
    r_magnit = make_row(204, "Магнит", "Москва г, ул. Вавилова, 3", 0, dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит")
    rec_magnit = OutletRecord(4, r_magnit, COL_INDICES)
    score_magnit, exact_magnit = calculate_outlet_match_score(rec_master, rec_magnit)
    assert exact_magnit is False
    assert score_magnit == 0.0

    # 2. Master point with regular distributor (Сплат?Глобал)
    r_master_splat = make_row(300, "Магазин Продукты", "Москва г, ул. Ленина, 10", 1, dist="Сплат?Глобал")
    rec_master_splat = OutletRecord(5, r_master_splat, COL_INDICES)

    # 2a. National distributor (ПЯТЁРОЧКА) -> strictly rejected
    r_pyat_splat = make_row(301, "Магазин Продукты", "Москва г, ул. Ленина, 10", 0, dist="ПЯТЁРОЧКА")
    rec_pyat_splat = OutletRecord(6, r_pyat_splat, COL_INDICES)
    score_splat_pyat, _ = calculate_outlet_match_score(rec_master_splat, rec_pyat_splat)
    assert score_splat_pyat == 0.0

    # 2b. Regular distributor (Сладкая жизнь плюс ООО) -> allowed to match
    r_reg = make_row(302, "Магазин Продукты", "Москва г, ул. Ленина, 10", 0, dist="Сладкая жизнь плюс ООО")
    rec_reg = OutletRecord(7, r_reg, COL_INDICES)
    score_reg, exact_reg = calculate_outlet_match_score(rec_master_splat, rec_reg)
    assert exact_reg is True
    assert score_reg >= 95.0

    # 3. Full end-to-end deduplication pipeline check
    dedup = OutletsDeduplicator([rec_master, rec_ashan, rec_pyat, rec_magnit])
    results = dedup.run(include_similarity=True)
    res_by_id = {r[2][0]: r for r in results}

    # rec_master (100) and rec_ashan (201) are merged into one group
    assert res_by_id["100"][0] == res_by_id["201"][0]
    assert res_by_id["201"][1] == STATUS_IDENTICAL

    # rec_pyat (203) and rec_magnit (204) are unique groups, NOT merged with rec_master
    assert res_by_id["203"][0] != res_by_id["100"][0]
    assert res_by_id["203"][1] == STATUS_UNIQUE
    assert res_by_id["204"][0] != res_by_id["100"][0]
    assert res_by_id["204"][1] == STATUS_UNIQUE


def test_kamalov_family_reregistration_same_address_identical():
    """
    Outlets with the exact same physical address + same normalized (surname, patronymic)
    merge as STATUS_IDENTICAL (100%), while same surname with different patronymic does not.
    """
    r_m = make_row(1, "ИП КАМАЛОВ МАЗАХИР ТЕЛЬМАН ОГЛЫ", "109125, Москва г, Саратовская ул, дом № 24", 1, dist="АГОРА КОМПАНИЯ ООО")
    r_d = make_row(2, "ИП Камалов Дилгам Тельман оглы", "109125, Москва г, Саратовская ул, дом № 24", 0, dist="АГОРА КОМПАНИЯ ООО")
    r_w = make_row(3, "ИП Прокофьева Ульяна Алексеевна НАЛ", "462114, Оренбургская обл, Черный Отрог с, д. 10", 0, dist="Семыкин Вадим Иванович ИП")
    r_h = make_row(4, "ИП Прокофьев Алексей Валерьевич 7 дн", "462114, Оренбургская обл, Черный Отрог с, д. 10", 0, dist="Семыкин Вадим Иванович ИП")

    records = [
        OutletRecord(0, r_m, COL_INDICES),
        OutletRecord(1, r_d, COL_INDICES),
        OutletRecord(2, r_w, COL_INDICES),
        OutletRecord(3, r_h, COL_INDICES),
    ]
    results = OutletsDeduplicator(records).run(include_similarity=True)
    res_by_id = {r[2][0]: r for r in results}

    assert res_by_id["1"][0] == res_by_id["2"][0]
    assert res_by_id["1"][1] == STATUS_IDENTICAL
    assert res_by_id["2"][1] == STATUS_IDENTICAL
    assert res_by_id["2"][3] == 100.0

    # Different patronymics are NOT merged by the family rule
    assert res_by_id["3"][0] != res_by_id["4"][0]


def test_vokzal_savelovsky_vs_kievsky_separated_and_similarity_consistent():
    """
    Savelyovsky Vokzal vs Kievsky Vokzal must NOT merge despite shared word 'вокзала'.
    One-sided stroenie ('д. 2' vs 'д. 2, стр. 16') stays STATUS_SIMILAR with Similarity % < 95.
    """
    r_sav_m = make_row(1, 'ООО "ТНП Торг"', "127015, Москва г, Савёловского Вокзала пл, дом № 2", 1, dist="АГОРА КОМПАНИЯ ООО", street="Россия, Москва г, Савёловского Вокзала пл, Дом 2")
    r_kiev_1 = make_row(2, 'ООО "ТНП Торг"', "121059, Москва г, Киевского Вокзала пл, дом № 2", 0, dist="АГОРА КОМПАНИЯ ООО", street="Россия, Москва г, Киевского Вокзала пл, Дом 2")
    r_kiev_2 = make_row(3, "ТНП ТОРГ ООО", "121059, Москва г, Киевского Вокзала пл, дом № 2", 0, dist="ЮРВЕС ООО", street="Россия, Москва г, Киевского Вокзала пл, Дом 2")
    r_sav_16 = make_row(4, "ТНП ТОРГ ООО", "г. Москва, пл. Савеловского вокзала, д. 2, стр. 16, магазин МАНДАРИН", 0, dist="ЮРВЕС ООО", street=" ")

    records = [OutletRecord(i, r, COL_INDICES) for i, r in enumerate([r_sav_m, r_kiev_1, r_kiev_2, r_sav_16])]
    results = OutletsDeduplicator(records).run(include_similarity=True)
    res_by_id = {r[2][0]: r for r in results}

    # Savelyovsky master + str. 16 share group, str. 16 is SIMILAR with < 95%
    assert res_by_id["1"][0] == res_by_id["4"][0]
    assert res_by_id["4"][1] == STATUS_SIMILAR
    assert res_by_id["4"][3] < 95.0

    # Kievsky points form their own separate IDENTICAL group
    assert res_by_id["2"][0] == res_by_id["3"][0]
    assert res_by_id["2"][0] != res_by_id["1"][0]
    assert res_by_id["2"][1] == STATUS_IDENTICAL
    assert res_by_id["3"][1] == STATUS_IDENTICAL


def test_korpus_one_sided_similar_not_100_and_sklad_not_litera():
    """
    Case 41: 'дом № 57' vs 'дом № 57, корпус 1' -> STATUS_SIMILAR with Similarity % < 95 (not 100%).
    Case 43: 'дом № 3 СКЛАД' vs 'дом № 3' -> STATUS_IDENTICAL (100%), not misparsed as '3с'.
    """
    r41_m = make_row(10, "Каминская ИП Глинки 57", "295033, Крым Респ, Симферополь г, Глинки ул, дом № 57", 1, dist="АТЛАНТ ЮГ ООО")
    r41_d1 = make_row(11, "Каминская ИП Глинки 57", "295022, Крым Респ, Симферополь г, Глинки ул, дом № 57", 0, dist="АТЛАНТ ЮГ ООО")
    r41_d2 = make_row(12, "Каминская Л.Н.ИП", "295000, Республика Крым, Симферополь г, Глинки ул, дом № 57, корпус 1", 0, dist="ТД КИНЕТИКА ООО")

    r43_m = make_row(20, "Индивидуальный предприниматель Сорокина Татьяна Александровна_2", "353900, Краснодарский край, Новороссийск г, Бирюзова ул, дом № 3 СКЛАД", 1, dist="АТЛАНТ ЮГ ООО")
    r43_d = make_row(21, "Индивидуальный предприниматель Сорокина Татьяна Александровна", "353900, Краснодарский край, Новороссийск г, Бирюзова ул, дом № 3", 0, dist="АТЛАНТ ЮГ ООО")

    records = [OutletRecord(i, r, COL_INDICES) for i, r in enumerate([r41_m, r41_d1, r41_d2, r43_m, r43_d])]
    results = OutletsDeduplicator(records).run(include_similarity=True)
    res_by_id = {r[2][0]: r for r in results}

    assert res_by_id["10"][0] == res_by_id["11"][0] == res_by_id["12"][0]
    assert res_by_id["11"][1] == STATUS_IDENTICAL
    assert res_by_id["12"][1] == STATUS_SIMILAR
    assert res_by_id["12"][3] < 95.0

    assert res_by_id["20"][0] == res_by_id["21"][0]
    assert res_by_id["20"][1] == STATUS_IDENTICAL
    assert res_by_id["21"][1] == STATUS_IDENTICAL
    assert res_by_id["21"][3] == 100.0


def test_noise_cleaning_payment_tails_identical_at_95_threshold():
    """
    Payment/legal tails ('НАЛ', '7 дн', '21дн.', 'Индивидуальный предприниматель', 'ФЛП')
    are cleaned so identical outlets merge as STATUS_IDENTICAL even at 95% threshold.
    """
    r1 = make_row(1, "ИП Прокофьева Ульяна Алексеевна НАЛ", "462114, Оренбургская обл, Черный Отрог с, Ленина ул, д. 10", 0)
    r2 = make_row(2, "ИП Прокофьева Ульяна Алексеевна 7 дн", "462114, Оренбургская обл, Черный Отрог с, Ленина ул, д. 10", 0)
    r3 = make_row(3, "Индивидуальный предприниматель Дерягина Татьяна Николаевна", "347130, Ростовская обл, Селивановская ст-ца, Кооперативная ул, дом № 48", 0)
    r4 = make_row(4, "Дерягина Татьяна Николаевна ФЛП", "347130, Ростовская обл, Селивановская ст-ца, Кооперативная ул, дом № 48", 0)

    records = [OutletRecord(i, r, COL_INDICES) for i, r in enumerate([r1, r2, r3, r4])]
    results = OutletsDeduplicator(records).run(include_similarity=True)
    res_by_id = {r[2][0]: r for r in results}

    assert res_by_id["1"][0] == res_by_id["2"][0]
    assert res_by_id["1"][1] == STATUS_IDENTICAL
    assert res_by_id["2"][1] == STATUS_IDENTICAL
    assert res_by_id["3"][0] == res_by_id["4"][0]
    assert res_by_id["3"][1] == STATUS_IDENTICAL
    assert res_by_id["4"][1] == STATUS_IDENTICAL


def test_false_merges_prevented_streets_cities_and_fake_codes():
    """
    Regression checks for false merges detected in Capitals deduplication:
    - Eysk vs Sochi in Krasnodar Krai (ID 3874)
    - Narodnaya vs Narodnogo Opolcheniya in SPb (ID 1551)
    - Inghfarma Magas (Mutalieva) vs Magas Zabava (Kulieva) (ID 4066)
    - Pyaterochka 133 (Volskaya) vs Smart_NN 133 (Glushko) (ID 1952)
    """
    pairs = [
        (
            make_row(101, "Палехова Виктория Александровна", "353691, Краснодарский край, Ейский р-н, Ейск г, Шоссейный пер, дом № 2, корпус 7", 1),
            make_row(102, "Шляхова Наталия Александровна ИП", "354037, Краснодарский край, Сочи г, Шоссейная ул, дом 2б", 0),
        ),
        (
            make_row(201, "ООО ТК Прогресс", "193079, Санкт-Петербург г., Народная ул., дом 6, Лит. А", 1),
            make_row(202, 'ООО "ТК Прогресс"', "198216, Санкт-Петербург, Народного Ополчения пр, дом 6", 0),
        ),
        (
            make_row(301, "Ингфарма, Магас", "386001, Ингушетия Респ, Магас г, Х-Б.Муталиева ул, дом № 3", 1),
            make_row(302, "Магас Забава (Кулиева 3)", "Ингушетия,г.Магас,ул.Кулиева 3", 0),
        ),
        (
            make_row(401, "133 - г.Мск, п. Некрасовка, 1- г. Москва", "г. Москва г.Москва Вольская 1-z 17 1", 1, dist="ПЯТЁРОЧКА", street=" д 17"),
            make_row(402, "133 Москва, ул,Академика Глушко, 15", "117216, Город Москва г, Академика Глушко ул", 0, dist="Сладкая жизнь плюс ООО", street="Россия, Москва г, Академика Глушко ул "),
        ),
    ]

    for row_a, row_b in pairs:
        records = [OutletRecord(0, row_a, COL_INDICES), OutletRecord(1, row_b, COL_INDICES)]
        results = OutletsDeduplicator(records).run()
        # Master has no match -> excluded; distributor row is UNIQUE
        assert len(results) == 1
        assert results[0][2][0] == str(row_b[0])
        assert results[0][1] == STATUS_UNIQUE


def test_gorohov_noise_and_missing_patronymic_become_identical():
    """
    Cases 3705, 3707, 3721, 3732, 3743:
    - Missing patronymic FIO ('ЭСЕНАЛИЕВ МУРАДИН' vs 'ЭСЕНАЛИЕВ МУРАДИН РАМАЗАНОВИЧ') -> IDENTICAL.
    - 'за наличку', 'РОЗНИЦА', 'Т-12', 'эл.накл.', 'ЭДО' cleaned -> IDENTICAL.
    """
    pairs = [
        (
            make_row(1, "ЭСЕНАЛИЕВ МУРАДИН РАМАЗАНОВИЧ", "357015, Ставропольский край, м.о. Кочубеевский, с Балахоновское, ул Свободы, двлд. 153 пом 1-5", 1, street="Россия, Ставропольский край, Кочубеевский р-н, Балахоновское с, Свободы ул, Домовладение 153"),
            make_row(2, "ЭСЕНАЛИЕВ МУРАДИН ЭДО УПД", "357015, Ставропольский край, р-н Кочубеевский, с Балахоновское, ул Свободы, двлд. 153, м.о. Кочубеев", 0, street="Россия, Ставропольский край, Кочубеевский р-н, Балахоновское с, Свободы ул, Домовладение 153"),
        ),
        (
            make_row(3, "ТЕР-МАРТИРОСОВА ЭЛЬМИРА за наличку", "Александровское с, Красноармейская ул, д 618В", 1),
            make_row(4, "ТЕР-МАРТИРОСОВА ЭЛЬМИРА РОЗНИЦА", "Александровское с, Красноармейская ул, д 618В", 0),
        ),
        (
            make_row(5, "ДУЩЕНКО ЕЛЕНА эл.накл. Садовая Т-12", "Невинномысск ул.Садовая 8 магазин «АВС»", 1),
            make_row(6, "ДУЩЕНКО ЕЛЕНА эл.накл. Садовая розница", "Невинномысск ул.Садовая 8 магазин «АВС»", 0),
        ),
        (
            make_row(7, "Васильева Елена Т-12 Шпаковка  ЭЛ.НАКЛ.", "Михайловск Ул. Войкова 399/1 м-н Белорусской косметики Красотка", 1, street="Россия, Ставропольский край, Михайловск г, Войкова ул д 399/1М"),
            make_row(8, "Васильева Елена РОЗНИЦА  Шпаковка  ЭЛ.НАКЛ.", "Михайловск Ул. Войкова 399/1 м-н Белорусской косметики Косметичка", 0, street="Россия, Ставропольский край, Михайловск г, Войкова ул д 399/1М"),
        ),
    ]
    for m_row, d_row in pairs:
        records = [OutletRecord(0, m_row, COL_INDICES), OutletRecord(1, d_row, COL_INDICES)]
        results = OutletsDeduplicator(records).run(include_similarity=True)
        assert len(results) == 2
        assert results[0][0] == results[1][0]
        assert results[0][1] == STATUS_IDENTICAL
        assert results[1][1] == STATUS_IDENTICAL
        assert results[1][3] == 100.0


def test_conflicting_house_litera_and_korpus_never_merge_and_slash_korpus_equivalent():
    """
    Cases 3848, 3905, 3955:
    - 40А vs 40 Б -> NEVER merge (not even as Похожая).
    - дом 2 стр Б vs дом 2, корп. 16 vs корп. 24 -> NEVER merge across different korpus/stroenie.
    - дом № 35, корпус 12А vs дом 35/12А -> equivalent, merge as STATUS_IDENTICAL.
    """
    # 3848: 40А vs 40 Б
    r_40a = make_row(1, "Ярус ООО (Алексеевка)", "309850, Белгородская обл, Алексеевка г, 1-й Народный пер, дом № 40А", 1)
    r_40b = make_row(2, "Ярус ООО", "309850, Белгородская обл, Алексеевка г, Народный пер, дом № 40 Б", 0)
    res_3848 = OutletsDeduplicator([OutletRecord(0, r_40a, COL_INDICES), OutletRecord(1, r_40b, COL_INDICES)]).run()
    assert len(res_3848) == 1
    assert res_3848[0][1] == STATUS_UNIQUE

    # 3905: стр Б vs корп. 16 vs корп. 24
    r_strb = make_row(10, "Амизян Артур А. ИП", "350073, Краснодарский край, Краснодар г, им лётчика Позднякова ул, дом 2 стр Б", 1)
    r_k16 = make_row(11, "Амизян Артур А. ИП", "350073, Краснодарский край, Краснодар г, им лётчика Позднякова ул, дом 2, корп. 16", 0)
    r_k24 = make_row(12, "Амизян Артур А. ИП", "350073, Краснодарский край, Краснодар г, им лётчика Позднякова ул, дом 2, корп. 24", 0)
    res_3905 = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([r_strb, r_k16, r_k24])]).run()
    assert len(res_3905) == 2
    assert res_3905[0][0] != res_3905[1][0]
    assert res_3905[0][1] == STATUS_UNIQUE
    assert res_3905[1][1] == STATUS_UNIQUE

    # 3955: корпус 12А vs /12А -> IDENTICAL
    r_k12a = make_row(20, "Новый Квартал ООО", "354008, Краснодарский край, Сочи г, Рахманинова пер, дом № 35, корпус 12А", 1)
    r_s12a = make_row(21, "Новый-Квартал ООО", "354008, Краснодарский край, Сочи г, Рахманинова пер, дом 35/12А", 0)
    res_3955 = OutletsDeduplicator([OutletRecord(0, r_k12a, COL_INDICES), OutletRecord(1, r_s12a, COL_INDICES)]).run(include_similarity=True)
    assert len(res_3955) == 2
    assert res_3955[0][0] == res_3955[1][0]
    assert res_3955[1][1] == STATUS_IDENTICAL
    assert res_3955[1][3] == 100.0


def test_region_only_address_different_people_never_merge():
    """
    Case 13216: Identical region-only string ('Чувашская Республика') without city/street/house
    must not treat address as complete location -> different IP owners stay separate.
    """
    r1 = make_row(1, "Малахова Татьяна Леонидовна ИП", "Чувашская Республика", 0, street="Россия, Чувашская Республика - Чувашия ")
    r2 = make_row(2, "Москвина Светлана Леонидовна ИП", "Чувашская Республика", 0, street="Россия, Чувашская Республика - Чувашия ")
    results = OutletsDeduplicator([OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]).run()
    assert len(results) == 2
    assert results[0][0] != results[1][0]
    assert results[0][1] == STATUS_UNIQUE
    assert results[1][1] == STATUS_UNIQUE


def test_single_letter_litera_and_korpus_equivalence_and_conflict():
    """
    Cases 1218 & 1262:
    - Single-letter house litera ('7а', '1а') matches identical single-letter korpus ('7, корпус А', '1, корпус а') -> IDENTICAL.
    - Conflicting single-letter litera vs single-letter korpus ('7а' vs '7, корпус Б') -> NEVER merge.
    """
    # 1218: 7а vs 7, корпус А
    m1 = make_row(1, "ИП Алибекова Алиса Хаирбековна 30 дн", "462800, Оренбургская обл, Новоорский р-н, Новоорск п, Красноуральская ул, дом № 7а", 1, dist="Семыкин Вадим Иванович ИП; СПЛАТ ГЛОБАЛ")
    d1 = make_row(2, "ИП Алибекова Алиса Хаирбековна 21 дн", "462800, Оренбургская обл, Новоорский р-н, Новоорск п, Красноуральская ул, дом № 7, корпус А", 0, dist="Семыкин Вадим Иванович ИП")
    res1 = OutletsDeduplicator([OutletRecord(0, m1, COL_INDICES), OutletRecord(1, d1, COL_INDICES)]).run(include_similarity=True)
    assert len(res1) == 2
    assert res1[0][0] == res1[1][0]
    assert res1[0][1] == STATUS_IDENTICAL
    assert res1[1][1] == STATUS_IDENTICAL
    assert res1[1][3] == 100.0

    # 1262: д. 1а, кв. 8 vs дом № 1, корпус а, кв.8
    m2 = make_row(3, "ИП Сарсенова Альбина Ризовна", "РБ, г. Баймак, ул. Мира, д. 1а, кв. 8", 1, dist="Семыкин Вадим Иванович ИП; СПЛАТ ГЛОБАЛ")
    d2 = make_row(4, "ИП Сарсенова Альбина Ризовна 21 дн", "453632, Башкортостан Респ, Баймакский р-н, Баймак г, Мира ул, дом № 1, корпус а, кв.8", 0, dist="Семыкин Вадим Иванович ИП")
    res2 = OutletsDeduplicator([OutletRecord(0, m2, COL_INDICES), OutletRecord(1, d2, COL_INDICES)]).run(include_similarity=True)
    assert len(res2) == 2
    assert res2[0][0] == res2[1][0]
    assert res2[0][1] == STATUS_IDENTICAL
    assert res2[1][1] == STATUS_IDENTICAL
    assert res2[1][3] == 100.0

    # Negative: 7а vs 7, корпус Б -> NEVER merge
    d_conflict = make_row(5, "ИП Алибекова Алиса Хаирбековна 21 дн", "462800, Оренбургская обл, Новоорский р-н, Новоорск п, Красноуральская ул, дом № 7, корпус Б", 0, dist="Семыкин Вадим Иванович ИП")
    res3 = OutletsDeduplicator([OutletRecord(0, m1, COL_INDICES), OutletRecord(1, d_conflict, COL_INDICES)]).run()
    assert len(res3) == 1
    assert res3[0][1] == STATUS_UNIQUE


def test_no_house_addresses_aligned_to_similar():
    """
    Case 4108: Addresses without a house number ('б/н') must consistently be marked as STATUS_SIMILAR (75.0%),
    even when raw address strings happen to be literally identical ('г Москва, ул Наташи Ковшовой').
    """
    m = make_row(1, "ПЛЕС-С", "г Москва, ул Наташи Ковшовой", 1, dist="АГУР ООО; СПЛАТ ГЛОБАЛ", street="Россия, Москва г, Наташи Ковшовой ул ")
    d1 = make_row(2, "ПЛЕС-С", "г Москва, ул Наташи Ковшовой", 0, dist="АГУР ООО", street="Россия, Москва г, Наташи Ковшовой ул ")
    d2 = make_row(3, "ПЛЕС-С", "г. Москва, ул Наташи Ковшовой", 0, dist="АГУР ООО", street="Россия, Москва г, Наташи Ковшовой ул ")
    results = OutletsDeduplicator([
        OutletRecord(0, m, COL_INDICES),
        OutletRecord(1, d1, COL_INDICES),
        OutletRecord(2, d2, COL_INDICES),
    ]).run(include_similarity=True)

    assert len(results) == 3
    assert results[0][0] == results[1][0] == results[2][0]
    assert results[0][1] == STATUS_SIMILAR
    assert results[1][1] == STATUS_SIMILAR and results[1][3] == 75.0
    assert results[2][1] == STATUS_SIMILAR and results[2][3] == 75.0


def test_empty_address_rows_do_not_swallow_real_addresses_and_group_as_similar():
    """
    Cases 13157 & 18023:
    - Empty-address rows ('Чувашская Республика') must NEVER swallow real-addressed outlets of the same name.
    - Real-addressed outlets at 'Йошкар-Ола, ул Строителей 29А' across distributors merge into ONE IDENTICAL group.
    - Other cities stay separate.
    - Empty-address rows of the same (distributor, clean_name) group ONLY among themselves as STATUS_SIMILAR (75.0%).
    """
    rows = [
        make_row(1, "ПЛЕС-С", "Чувашская Республика", 0, dist="АГУР ООО", street="Россия, Чувашская Республика - Чувашия "),
        make_row(2, "ПЛЕС-С", "Чувашская Республика", 0, dist="АГУР ООО", street="Россия, Чувашская Республика - Чувашия "),
        make_row(3, "ПЛЕС-С", "Марий Эл, г Йошкар-Ола, ул Строителей 29А", 0, dist="АГУР ООО", street="Россия, Марий Эл Респ, Йошкар-Ола г, Строителей ул, Дом 29А "),
        make_row(4, "ПЛЕС-С", "Марий Эл, г Йошкар-Ола, ул Строителей 29А", 0, dist="АГУР ООО", street="Россия, Марий Эл Респ, Йошкар-Ола г, Строителей ул, Дом 29А "),
        make_row(5, "ПЛЕС-С", "г Барнаул, снт Кораблик, д 42", 0, dist="АГУР ООО", street="Россия, Алтайский край, Барнаул г, Кораблик снт д 42"),
        make_row(6, "ПЛЕС-С", "Марий Эл, г Йошкар-Ола, ул Строителей 29А", 0, dist="ОНАР-12 ООО", street="Россия, Марий Эл Респ, Йошкар-Ола г, Строителей ул, Дом 29А "),
        make_row(7, "ПЛЕС-С", "Марий Эл, г Йошкар-Ола, ул Строителей 29А", 0, dist="ОНАР-12 ООО", street="Россия, Марий Эл Респ, Йошкар-Ола г, Строителей ул, Дом 29А "),
    ]
    results = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate(rows)]).run(include_similarity=True)
    by_id = {r[2][COL_INDICES['id']]: r for r in results}

    # 4 Yoshkar-Ola rows from both distributors -> ONE IDENTICAL group
    yoshkar_gids = {by_id[str(i)][0] for i in (3, 4, 6, 7)}
    assert len(yoshkar_gids) == 1
    for i in (3, 4, 6, 7):
        assert by_id[str(i)][1] == STATUS_IDENTICAL
        assert by_id[str(i)][3] == 100.0

    # Barnaul -> separate UNIQUE
    assert by_id['5'][1] == STATUS_UNIQUE
    assert by_id['5'][0] not in yoshkar_gids

    # 2 empty rows -> ONE group, both SIMILAR (75.0%), separate from real addresses
    assert by_id['1'][0] == by_id['2'][0]
    assert by_id['1'][0] not in yoshkar_gids
    assert by_id['1'][0] != by_id['5'][0]
    assert by_id['1'][1] == STATUS_SIMILAR and by_id['1'][3] == 75.0
    assert by_id['2'][1] == STATUS_SIMILAR and by_id['2'][3] == 75.0


def test_multilocation_name_key_disabled_while_single_location_preserved():
    """
    Multi-location regular (distributor, clean_name) disables the name-only blocking key so empty rows
    never attach randomly to one of multiple stores, while genuinely single-location IP owners still match.
    """
    # 1. Multi-location IP (2 stores + 2 empty rows): empty rows group only with each other as SIMILAR
    multi_rows = [
        make_row(10, "Гусева Елизавета Николаевна ИП", "Чувашская Республика", 0, dist="АГУР ООО", street="Россия, Чувашская Республика - Чувашия "),
        make_row(11, "Гусева Елизавета Николаевна ИП", "425450, Республика Марий Эл, пгт Сернур, ул Казанская, д. 15", 0, dist="АГУР ООО"),
        make_row(12, "Гусева Елизавета Николаевна ИП", "424000, Республика Марий Эл, г Йошкар-Ола, ул Ленина, д. 20", 0, dist="АГУР ООО"),
        make_row(13, "ГУСЕВА Елизавета Николаевна ИП", "Чувашская Республика", 0, dist="АГУР ООО", street="Россия, Чувашская Республика - Чувашия "),
    ]
    res_multi = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate(multi_rows)]).run(include_similarity=True)
    by_id_m = {r[2][COL_INDICES['id']]: r for r in res_multi}
    assert by_id_m['11'][1] == STATUS_UNIQUE
    assert by_id_m['12'][1] == STATUS_UNIQUE
    assert by_id_m['10'][0] == by_id_m['13'][0]
    assert by_id_m['10'][0] not in {by_id_m['11'][0], by_id_m['12'][0]}
    assert by_id_m['10'][1] == STATUS_SIMILAR and by_id_m['10'][3] == 75.0
    assert by_id_m['13'][1] == STATUS_SIMILAR and by_id_m['13'][3] == 75.0

    # 2. Single-location IP (1 store + 1 empty row): still matches as SIMILAR with real store as leader
    single_rows = [
        make_row(20, "Малахова Татьяна Леонидовна ИП", "Чувашская Республика", 0, dist="АГУР ООО", street="Россия, Чувашская Республика - Чувашия "),
        make_row(21, "Малахова Татьяна Леонидовна ИП", "424019, Республика Марий Эл, г Йошкар-Ола, ул Красноармейская, д. 120Б", 0, dist="АГУР ООО"),
    ]
    res_single = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate(single_rows)]).run(include_similarity=True)
    by_id_s = {r[2][COL_INDICES['id']]: r for r in res_single}
    assert by_id_s['20'][0] == by_id_s['21'][0]
    assert by_id_s['21'][1] == STATUS_IDENTICAL
    assert by_id_s['20'][1] == STATUS_SIMILAR and by_id_s['20'][3] == 75.0

    # 3. Multi-location spanning master + distrib (house 23 in master, house 25 in distrib + 1 empty row)
    mixed_rows = [
        make_row(30, "Кропотов Дмитрий Васильевич ИП", "425550, Марий Эл Респ, пгт Куженер, ул Советская, д. 23", 1, dist="АГУР ООО; СПЛАТ ГЛОБАЛ"),
        make_row(31, "Кропотов Дмитрий Васильевич ИП", "425550, Марий Эл Респ, пгт Куженер, ул Советская, д. 25", 0, dist="АГУР ООО"),
        make_row(32, "Кропотов Дмитрий Васильевич ИП", "Чувашская Республика", 0, dist="АГУР ООО", street="Россия, Чувашская Республика - Чувашия "),
    ]
    res_mixed = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate(mixed_rows)]).run(include_similarity=True)
    by_id_x = {r[2][COL_INDICES['id']]: r for r in res_mixed}
    assert by_id_x['31'][0] != by_id_x['32'][0]
    assert by_id_x['31'][1] == STATUS_UNIQUE
    assert by_id_x['32'][1] == STATUS_UNIQUE


def test_mn_litera_volzhskiy_district_and_rural_settlement_become_identical():
    """
    Cases 5131, 5157, 5197, 5226, 5259 -> STATUS_IDENTICAL (100%):
    - 5131: 'р-н Волжский, пгт Приволжский' matches 'пос.Приволжский'.
    - 5157, 5197, 5226: 'д. 13 м-н', 'д. 29 м-н', 'д.10 м-н' do not turn into house literas '13м'/'29м'/'10м'.
    - 5259: 'Верх-Ушнур (Верх-Ушнурское с/п) с, дом № 1, корпус А' matches 'Верх-УШНУР с, д 1 А'.
    """
    pairs = [
        # 5131
        (
            make_row(1, "Кузьмина Елена Рудольфовна Договор 2022", "пос.Приволжский, ул.Рыночная площадь,7", 1, dist="АГУР ООО; СПЛАТ ГЛОБАЛ"),
            make_row(2, "Кузьмина Елена Рудольфовна ИП", "425030, Марий Эл Респ, р-н Волжский, пгт Приволжский, ул Рыночная площадь, д. 7", 0, dist="ОНАР-12 ООО"),
        ),
        # 5157
        (
            make_row(3, "Мила ООО (Чебоксары)", 'Чувашская Республика - Чувашия, р-н Вурнарский, пгт Вурнары, пер Зеленый, д. 13 м-н "Мила 2"', 1, dist="АГУР ООО; СПЛАТ ГЛОБАЛ", street="Россия, Чувашская Республика - Чувашия, Вурнарский р-н, Вурнары пгт, Зеленый пер д 13М"),
            make_row(4, "МИЛА ООО (Чебоксары)", "Чувашская Республика  пгт Вурнары, пер Зеленый, д. 13", 0, dist="ОНАР-12 ООО"),
        ),
        # 5197
        (
            make_row(5, "Яшина Людмила Викторовна ИП (Козьмодемьянск)", "425350, Марий Эл Респ, Козьмодемьянск г, Комсомольская 29,Континент", 1, dist="АГУР ООО; СПЛАТ ГЛОБАЛ"),
            make_row(6, "Яшина Людмила Викторовна ИП (Козьмодемьянск)", "Республика Марий Эл, г Козьмодемьянск, ул Комсомольская, д. 29 м-н Континент", 0, dist="ОНАР-12 ООО"),
        ),
        # 5226
        (
            make_row(7, "Иванова Алевтина Юрьевна", "Марий Эл Респ, р-н Куженерский, пгт Куженер, ул Совхозная, Дом 10", 1, dist="АГУР ООО; СПЛАТ ГЛОБАЛ"),
            make_row(8, "ИВАНОВА Алевтина Юрьевна", '425550, Республика Марий Эл, р-н Куженерский, пгт Куженер,  ул Совхозная д.10 м-н "ЛИДЕР"', 0, dist="ОНАР-12 ООО"),
        ),
        # 5259
        (
            make_row(9, "Михайлов Алексей Вадимович", '424039, 425418, Марий Эл Респ, Советский р-н, Верх-Ушнур (Верх-Ушнурское с/п) с, Центральная ул, дом № 1, корпус А, бокс м-н "Надежда"', 1, dist="АГУР ООО; СПЛАТ ГЛОБАЛ"),
            make_row(10, "МИХАЙЛОВ Алексей Вадимович", '424039, 425418, Марий Эл Респ, Советский р-н,  Верх-УШНУР с, Центральная ул, д 1 А,  м-н "Надежда"', 0, dist="ОНАР-12 ООО"),
        ),
        # Streetless village addresses (with and without parenthetical с/с) must still block & match identically
        (
            make_row(11, "Пестова О.Ю ИП", "606471, Нижегородская обл, Бор г, Рекшино (Кантауровский с/с) д, дом № 13", 1, dist="Сладкая жизнь плюс ООО; СПЛАТ ГЛОБАЛ"),
            make_row(12, "Пестова О.Ю ИП", "606471, Нижегородская обл, Бор г, Рекшино (Кантауровский с/с) д, дом № 13", 0, dist="Сладкая жизнь плюс ООО"),
        ),
    ]
    for m_row, d_row in pairs:
        results = OutletsDeduplicator([OutletRecord(0, m_row, COL_INDICES), OutletRecord(1, d_row, COL_INDICES)]).run(include_similarity=True)
        assert len(results) == 2
        assert results[0][0] == results[1][0]
        assert results[0][1] == STATUS_IDENTICAL
        assert results[1][1] == STATUS_IDENTICAL
        assert results[1][3] == 100.0


def test_numbered_and_lettered_streets_match_variants_and_reject_different_numbers():
    """
    - Matching numbered street variants ('1 Линия ул' vs '1-я Линия ул', 'пер 5-й' vs 'ул. 5-ый переулок',
      'микрорайон 5' vs '5-й мкр') merge as STATUS_IDENTICAL (100%).
    - Different numbered/lettered units in the same city with the same house number
      ('1 Линия д. 3' vs '2 Линия д. 3', 'В мкр д. 6' vs 'Г мкр д. 6') NEVER merge.
    """
    # Positive: 1 Линия == 1-я Линия, пер 5-й == ул. 5-ый переулок
    pos_pairs = [
        (
            make_row(1, "ИП Шарикова Светлана Юрьевна НАЛ.", "461047, Оренбургская обл, Бузулук г, 1 Линия ул, дом № 3", 1),
            make_row(2, "ИП Шарикова Светлана Юрьевна НАЛ", "461047, Оренбургская обл, Бузулук г, 1-я Линия ул, д. 3", 0),
        ),
        (
            make_row(3, "Думанов Константин Сергеевич", "385019, Республика Адыгея, г Майкоп, пер 5-й, д. 2", 1),
            make_row(4, "ДУМАНОВ КОНСТАНТИН СЕРГЕЕВИЧ", "385730, Адыгея Респ, г. Майкоп, ул. 5-ый переулок, д. 2", 0),
        ),
        (
            make_row(5, "Продпоставка ООО", "г. Байканур; микрорайон 5;д. 19А", 1),
            make_row(6, "Продпоставка ООО", "г. Байканур, 5-й мкр, д. 19А", 0),
        ),
        (
            make_row(7, "Магазин Продукты", "г. Енакиево, ул. 30 лет Победы, д. 12", 1),
            make_row(8, "Магазин Продукты", "г. Енакиево ул 30-летия Победы 12", 0),
        ),
    ]
    for m_row, d_row in pos_pairs:
        res = OutletsDeduplicator([OutletRecord(0, m_row, COL_INDICES), OutletRecord(1, d_row, COL_INDICES)]).run(include_similarity=True)
        assert len(res) == 2
        assert res[0][0] == res[1][0]
        assert res[0][1] == STATUS_IDENTICAL
        assert res[1][1] == STATUS_IDENTICAL
        assert res[1][3] == 100.0

    # Negative: 1 Линия vs 2 Линия, В мкр vs Г мкр, and 40 лет Октября vs 50 лет Октября must NEVER merge
    neg_pairs = [
        (
            make_row(10, "Магазин Продукты", "461047, Оренбургская обл, Бузулук г, 1 Линия ул, дом № 3", 0),
            make_row(11, "Магазин Продукты", "461047, Оренбургская обл, Бузулук г, 2 Линия ул, дом № 3", 0),
        ),
        (
            make_row(12, "Магазин Продукты", "142290, Московская область обл, Пущино г, В мкр, дом № 6", 0),
            make_row(13, "Магазин Продукты", "142290, Московская область обл, Пущино г, Г мкр, дом № 6", 0),
        ),
        (
            make_row(14, "Магазин Продукты", "г. Енакиево, ул. 40 лет Октября, д. 10", 0),
            make_row(15, "Магазин Продукты", "г. Енакиево, ул. 50 лет Октября, д. 10", 0),
        ),
        (
            make_row(16, "Магазин Продукты", "г. Енакиево, ул. 30 лет Победы, д. 10", 0),
            make_row(17, "Магазин Продукты", "г. Енакиево, ул. 50 лет Победы, д. 10", 0),
        ),
    ]
    for r1, r2 in neg_pairs:
        res = OutletsDeduplicator([OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]).run()
        assert len(res) == 2
        assert res[0][0] != res[1][0]
        assert res[0][1] == STATUS_UNIQUE
        assert res[1][1] == STATUS_UNIQUE


def test_spar_gln_slash_identical_and_address_in_name_does_not_merge_different_entities():
    """
    - Case 3754: '/ 390645030' internal code after house number does not block STATUS_IDENTICAL (100%).
    - Case 140 / old 6088: 'Чеботарев В.В. Алушта, ул Набережная, д. 6' must NOT hijack
      'ФУНТЪ ООО г Алушта, ул Набережная, д. 6, помещ. 5' via shared address tokens inside Name;
      both 'ФУНТЪ ООО' distributor rows merge cleanly as STATUS_IDENTICAL (100%).
    - Address-only Name ('299029, Севастополь г, Шабалина ул, дом 7А') still matches 'Апекс Плюс (Севастополь/Шабалина)'.
    """
    # 1. Case 3754: Spar / 390645030 -> IDENTICAL 100%
    m_spar = make_row(1, 'ООО ЕвроРитейл""', 'Калининградская область, г. Калининград, ул. Карла Маркса, д. 18', 1, dist='КРОН ООО; СПЛАТ ГЛОБАЛ')
    d_spar = make_row(2, 'ЕвроРитейл, "Спар № 76", г. Калининград, ул. К. Маркса, д. 18  / 390645030', 'ЕвроРитейл, "Спар № 76", г. Калининград, ул. К. Маркса, д. 18  / 390645030', 0, dist='ЮНИТОН ООО')
    res_spar = OutletsDeduplicator([OutletRecord(0, m_spar, COL_INDICES), OutletRecord(1, d_spar, COL_INDICES)]).run(include_similarity=True)
    assert len(res_spar) == 2
    assert res_spar[0][0] == res_spar[1][0]
    assert res_spar[0][1] == STATUS_IDENTICAL
    assert res_spar[1][1] == STATUS_IDENTICAL
    assert res_spar[1][3] == 100.0

    # 2. Case 140 / old 6088: Чеботарев must NOT hijack ФУНТЪ ООО; both ФУНТЪ rows merge identically
    m_cheb = make_row(10, 'Чеботарев В.В. Алушта, ул Набережная, д. 6', '298500, Республика Крым, г Алушта, ул Набережная, д. 6', 1, dist='АТЛАНТ ЮГ ООО; СПЛАТ ГЛОБАЛ')
    d_funt1 = make_row(11, 'ФУНТЪ ООО', '298500, Республика Крым, г Алушта, ул Набережная, д. 6, помещ. 6', 0, dist='АТЛАНТ ЮГ ООО')
    d_funt2 = make_row(12, 'ФУНТЪ ООО г Алушта, ул Набережная, д. 6, помещ. 5', '298500, Республика Крым, г Алушта, ул Набережная, д. 6, помещ. 5', 0, dist='АТЛАНТ ЮГ ООО')
    res_funt = OutletsDeduplicator([
        OutletRecord(0, m_cheb, COL_INDICES),
        OutletRecord(1, d_funt1, COL_INDICES),
        OutletRecord(2, d_funt2, COL_INDICES),
    ]).run(include_similarity=True)
    # Master Чеботарев has no match -> excluded; both ФУНТЪ rows form ONE IDENTICAL group
    assert len(res_funt) == 2
    assert res_funt[0][0] == res_funt[1][0]
    assert res_funt[0][1] == STATUS_IDENTICAL
    assert res_funt[1][1] == STATUS_IDENTICAL
    assert {r[2][COL_INDICES['id']] for r in res_funt} == {'11', '12'}

    # 3. Safety guard: address-only Name on one side STILL matches as SIMILAR
    m_apex = make_row(20, 'Апекс Плюс ( Севастополь/Шабалина)', '299029, Севастополь г, Шабалина ул, дом 7А', 1, dist='АТЛАНТ ЮГ ООО; СПЛАТ ГЛОБАЛ')
    d_apex = make_row(21, '299029, Севастополь г, Шабалина ул, дом 7А', '299029, Севастополь г, Шабалина ул, дом 7А', 0, dist='АТЛАНТ ЮГ ООО')
    res_apex = OutletsDeduplicator([OutletRecord(0, m_apex, COL_INDICES), OutletRecord(1, d_apex, COL_INDICES)]).run(include_similarity=True)
    assert len(res_apex) == 2
    assert res_apex[0][0] == res_apex[1][0]
    assert res_apex[1][1] == STATUS_SIMILAR

    # 4. City-only clean_name ('Гастроном ООО г. Нальчик' -> 'нальчик') must NOT swallow other companies at same address
    m_gast = make_row(30, 'Гастроном ООО г. Нальчик-ООО "Гастроном"', '360005, КБР,г. Нальчик,ул. Кирова, 5 "Б"', 1)
    d_alfa = make_row(31, 'Альфа-Плюс ООО №503 (Нальчик, ул. Кирова 5 Б)', '360003, Кабардино-Балкарская Респ, Нальчик г, Кирова ул, дом № 5, корпус б', 0)
    res_gast = OutletsDeduplicator([OutletRecord(0, m_gast, COL_INDICES), OutletRecord(1, d_alfa, COL_INDICES)]).run()
    assert len(res_gast) == 1
    assert res_gast[0][1] == STATUS_UNIQUE

    # 5. District-in-name ('Черняховский р-он') must not merge Вербицкий with Кошель
    m_verb = make_row(40, 'Вербицкий В.Л., Черняховский р-он, п Краснополянское, ул Московская, д. 4', 'Калининградская обл.,Черняховский р-он, п Краснополянское, ул Московская, д. 4', 1)
    d_kosh = make_row(41, 'Кошель А.О., Черняховский р-он, п. Краснополянское, ул. Московская, д. 4', 'Кошель А.О., Черняховский р-он, п. Краснополянское, ул. Московская, д. 4', 0)
    res_vk = OutletsDeduplicator([OutletRecord(0, m_verb, COL_INDICES), OutletRecord(1, d_kosh, COL_INDICES)]).run()
    assert len(res_vk) == 1
    assert res_vk[0][1] == STATUS_UNIQUE


def test_novikov_old286_restored_and_village_named_llc_osoka_vs_sonkovo():
    """
    - Old 286: multi-digit 'д. 64, Новые ряды' cutoff restores coverage point 281475652562791 (Новиков С.Н. ФЛП) as SIMILAR (85%).
    - Old 2948: 'Осока ООО' in village 'Синяя Осока' matches 'Осока ООО маг.Малинка № 562' as IDENTICAL (100%).
    - Old 3893: 'СОНКОВО ООО' must still NOT merge with 'РАССВЕТ ООО, Магазин в Сонково'.
    """
    # 1. Old 286 (Новиков С.Н. ФЛП, 64г vs 64 -> SIMILAR 85%)
    m_nov = make_row(281475652562791, 'Новиков С.Н. ФЛП', 'ДНР, г. Макеевка, м-н Зеленый, 64 Г', 1, dist='АТЛАНТ ЮГ ООО; СПЛАТ ГЛОБАЛ')
    d_nov = make_row(83035118164925655, 'Новиков Сергей Николаевич (Донецк)', '286156, Донецкая Народная респ., г. Макеевка, мкр Зелёный, д. 64, Новые ряды маг Бытовая Химия', 0, dist='АТЛАНТ ЮГ ООО')
    res_nov = OutletsDeduplicator([OutletRecord(0, m_nov, COL_INDICES), OutletRecord(1, d_nov, COL_INDICES)]).run(include_similarity=True)
    assert len(res_nov) == 2
    assert res_nov[0][0] == res_nov[1][0]
    assert res_nov[1][1] == STATUS_SIMILAR
    assert res_nov[1][3] == 85.0

    # 2. Old 2948: shared corporate entity word 'Осока ООО' matches despite village 'Синяя Осока'
    m_osoka = make_row(100, 'Осока ООО маг.Малинка № 562', '155034, Ивановская обл, Тейковский р-н, Синяя Осока д, Школьная ул, дом № 4а', 1)
    d_osoka = make_row(101, 'Осока ООО', '155034, Ивановская обл, Тейковский р-н, Синяя Осока д, Школьная ул, дом № 4а', 0)
    res_osoka = OutletsDeduplicator([OutletRecord(0, m_osoka, COL_INDICES), OutletRecord(1, d_osoka, COL_INDICES)]).run(include_similarity=True)
    assert len(res_osoka) == 2
    assert res_osoka[0][0] == res_osoka[1][0]
    assert res_osoka[0][1] == STATUS_IDENTICAL
    assert res_osoka[1][1] == STATUS_IDENTICAL
    assert res_osoka[1][3] == 100.0

    # 3. Old 3893: 'СОНКОВО ООО' must NOT merge with different LLC 'РАССВЕТ ООО, Магазин в Сонково'
    m_sonk = make_row(200, 'СОНКОВО ООО', '171450, Россия, пгт.Сонково, ул. Красноармейская, д. 48', 1)
    d_rass = make_row(201, 'РАССВЕТ ООО, Магазин в Сонково', 'Тверская обл., Сонковский р-н, пгт. Сонково, ул.Красноармейская д.48', 0)
    res_sr = OutletsDeduplicator([OutletRecord(0, m_sonk, COL_INDICES), OutletRecord(1, d_rass, COL_INDICES)]).run()
    assert len(res_sr) == 1
    assert res_sr[0][1] == STATUS_UNIQUE


def make_row_legal(id_val, name, legal, addr, is_vendor, dist="Сладкая жизнь плюс ООО", subnetwork="Ru_Test", street=None):
    return (
        str(id_val),
        name,
        legal,
        addr,
        street if street is not None else ("Россия, " + addr),
        str(is_vendor),
        subnetwork,
        "MD",
        "food",
        dist,
        "2020-01-01",
    )


def test_p0_fio_patronymic_guard_and_store_code_cleanup():
    """
    P0 Precision + Recall:
    - Different surnames sharing a patronymic at the same address must NOT merge.
    - Minor surname typo (Хейрхабаров vs Хеирхабаров) and shared shop brand (м-н Людмила) or leading ID (2309) MUST still merge.
    - Different leading accounting IDs (31305 vs 58781) must NOT block matching.
    - '100% п/о', 'дог№7', 'Гастроном №1'/'Оптовик №1' must NOT cause false code merges.
    """
    # 1. Different surnames sharing patronymic -> reject
    for n1, n2, addr in [
        ("ИП КЯМАЛОВА НАТАЛЬЯ ВИКТОРОВНА", "ИП СТЕПАНОВА ТАТЬЯНА ВИКТОРОВНА", "109341, Москва г, Братиславская ул, дом № 8"),
        ("Калоев Хетаг Радионович", "Гобаев Хетаг Русланович", "362013, Северная Осетия - Алания Респ, Владикавказ г, Промышленная 6-я ул, дом № 6"),
    ]:
        r1 = make_row_legal(1, n1, n1, addr, 0)
        r2 = make_row_legal(2, n2, n2, addr, 0)
        res = OutletsDeduplicator([OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]).run()
        assert len(res) == 2 and res[0][0] != res[1][0]

    # 2. Surname typo (Хейрхабаров vs Хеирхабаров) -> IDENTICAL
    r_kh1 = make_row_legal(10, "Хейрхабаров Галиб Шахали оглы -Адрес доставки_225", "", "г. Москва, ул. Ленина, д. 10", 1)
    r_kh2 = make_row_legal(11, "ИП Хеирхабаров Галиб Шахали Оглы", "ИП Хеирхабаров Галиб Шахали Оглы", "г. Москва, ул. Ленина, д. 10", 0)
    res_kh = OutletsDeduplicator([OutletRecord(0, r_kh1, COL_INDICES), OutletRecord(1, r_kh2, COL_INDICES)]).run()
    assert len(res_kh) == 2 and res_kh[0][0] == res_kh[1][0] and res_kh[1][1] == STATUS_IDENTICAL

    # 3. Different IPs sharing explicit shop signboard (м-н Людмила) -> SIMILAR
    r_l1 = make_row_legal(20, "ИП Осокина Надежда Леонидовна М-н Людмила Кикнур пгт, Просвещения ул, дом № 3", "", "612300, Кировская обл, пгт Кикнур, ул Просвещения, д. 3", 1)
    r_l2 = make_row_legal(21, "ИП Мосунова Ольга Ивановна м-н Людмила пгт Кикнур, ул Просвещения, д. 3", "ИП Мосунова Ольга Ивановна", "612300, Кировская обл, пгт Кикнур, ул Просвещения, д. 3", 0)
    res_l = OutletsDeduplicator([OutletRecord(0, r_l1, COL_INDICES), OutletRecord(1, r_l2, COL_INDICES)]).run()
    assert len(res_l) == 2 and res_l[0][0] == res_l[1][0] and res_l[1][1] == STATUS_SIMILAR

    # 4. Different leading IDs (31305 vs 58781) on same outlet -> IDENTICAL
    r_sp1 = make_row_legal(30, '58781 Спринчук Е.И. ФЛ маг. "Домик"', "", 'г. Макеевка пос Шахта 21 ул. 40 лет Октября 7 РТТ маг. "Домик"', 1)
    r_sp2 = make_row_legal(31, '31305.маг. Домик Спринчук Е.И. ФЛ', "", '286144, ДНР, г. Макеевка, ул. 40 лет Октября, д. 7', 0)
    res_sp = OutletsDeduplicator([OutletRecord(0, r_sp1, COL_INDICES), OutletRecord(1, r_sp2, COL_INDICES)]).run()
    assert len(res_sp) == 2 and res_sp[0][0] == res_sp[1][0] and res_sp[1][1] == STATUS_IDENTICAL

    # 5. '100% п/о', 'Гастроном №1'/'Оптовик №1', 'дог№7' must NOT merge unrelated outlets
    bad_pairs = [
        (
            make_row_legal(40, "ИП Исламова Ильмира Миргазияновна 100% п/о", "", "452757, Башкортостан Респ, Туймазы г, Чапаева ул, дом № 28", 1),
            make_row_legal(41, "ИП Мишаков Алексей Викторович 100% п/о", "ИП Мишаков Алексей Викторович", "452750, Башкортостан Респ, Туймазы г", 0),
        ),
        (
            make_row_legal(42, "Башкирская Гастроном №1", "", "Дагестан респ, Махачкала г", 1),
            make_row_legal(43, 'Магазин "Оптовик №1" Нахимова 11', "", "367003, Дагестан Респ, г Махачкала, ул Нахимова, д. 11", 0),
        ),
        (
            make_row_legal(44, "Федотов Сергей Васильевич (дог№7/69/13)-г.Кяхта ул.Ленина м-н Ника", "", "г.Кяхта ул.Ленина м-н Ника", 1),
            make_row_legal(45, "Гончарова Э.Ф.ИП №7 (ст-ца Незлобная, ул.Ленина, зд. 224в)", "ИП Гончарова Эльмира Фахраддиновна", "357808, Ставропольский край, Незлобная ст-ца, Ленина ул, дом № 224, корпус в", 0),
        ),
    ]
    for m_r, d_r in bad_pairs:
        res_b = OutletsDeduplicator([OutletRecord(0, m_r, COL_INDICES), OutletRecord(1, d_r, COL_INDICES)]).run()
        assert len(res_b) == 1 and res_b[0][1] == STATUS_UNIQUE


def test_p1_precision_hyphen_city_short_prefix_and_market_units():
    """
    P1 Precision:
    - Hyphenated city 'Ростов-на-Дону' must not bypass address-in-name guard (Камелия vs Легион).
    - Leading abbreviated city prefixes ('Вл', 'Моз') must not merge different shops at same address.
    - Conflicting market stall/warehouse numbers ('склад 38' vs 'склад 22') must NOT merge.
    """
    neg_pairs = [
        (
            make_row_legal(1, "Легион ООО г. Ростов-на-Дону, ул. Липовая, д. 2", "", "344065, Ростовская обл, Ростов-на-Дону г, Липовая ул, дом № 2", 1),
            make_row_legal(2, "Камелия ООО г. Ростов-на-Дону, ул. Липовая, зд. 2", 'ООО "Камелия"', "344065, Ростовская обл, Ростов-на-Дону г, Липовая ул, зд. № 2", 0),
        ),
        (
            make_row_legal(3, "Вл Бородинский (Бородинская 1)", "ИП Алехина Наталья Владимировна", "362025, Северная Осетия - Алания Респ, Владикавказ г, Бородинская ул, дом № 1", 0, dist="ФРЕГАТ. ООО"),
            make_row_legal(4, "Вл Анечка (Бородинская 1)", "ИП Элканишкили В.И.", "362025, Северная Осетия - Алания Респ, Владикавказ г, Бородинская ул, дом № 1", 0, dist="ФРЕГАТ. ООО"),
        ),
        (
            make_row_legal(5, "ТОМАЕВ АСЛАН викалина ряд 3 склад 22", "", "Владикавказская ул., 44, Владикавказ, Респ. Северная Осетия-Алания", 1),
            make_row_legal(6, "Вл Викалина 3 ряд 38 склад (Азиева)", 'ООО "ФРЕГАТ"', "362043, Северная Осетия - Алания Респ, Владикавказ г, Владикавказская ул, дом № 44", 0, dist="ФРЕГАТ. ООО"),
        ),
    ]
    for r1, r2 in neg_pairs:
        res = OutletsDeduplicator([OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]).run()
        if r1[COL_INDICES['IsVendor']] == '1':
            assert len(res) == 1 and res[0][1] == STATUS_UNIQUE
        else:
            assert len(res) == 2 and res[0][0] != res[1][0]


def test_p2_legal_name_recall_precision_downgrade_and_filters():
    """
    P2 Юридическое название + Row & National Master Filtering:
    - Recall: Name='Офис' (Legal='ООО Рассмед-сервис') matches 'Россмед-сервис ООО' at same address.
    - Recall: Name='Договор реализации' (Legal='ИП Килинкарова С.В.') matches 'Килинкарова С.В. ИП'.
    - Precision reject: address-only Names with conflicting Legal ('Транспортная 17а' Байсунгурова vs Дьяченко) do NOT merge;
      instead Байсунгурова merges with her own record 'Байсунгурова Е.Ю., Моздок'.
    - Precision downgrade: shared shop signboard ('Вл Гастроном Халва') with different Legal ('ИП Дзапаров' vs 'ИП Плиева') -> STATUS_SIMILAR.
    - Corrupted IsVendor rows are filtered out; inactive national masters skipped only when 0 distrib rows of that network exist.
    """
    from deduplicator import filter_valid_rows, filter_inactive_national_masters

    # 1. Legal recall boost: Офис -> Россмед-сервис
    m_ros = make_row_legal(1, "Россмед-сервис ООО", "Россмед-сервис ООО", "610014, Кировская обл, Киров г, Пугачева ул, 1, Б,", 1)
    d_ros = make_row_legal(2, "Офис", 'ООО "Рассмед-сервис"', ",610035, Кировская обл, Киров г, Пугачева ул, 1, б,", 0)
    res_ros = OutletsDeduplicator([OutletRecord(0, m_ros, COL_INDICES), OutletRecord(1, d_ros, COL_INDICES)]).run()
    assert len(res_ros) == 2 and res_ros[0][0] == res_ros[1][0]

    # 2. Legal recall boost: Договор реализации -> Килинкарова
    m_kil = make_row_legal(10, "Килинкарова Светлана Васильевна ИП", "", "309516, Белгородская обл, Старый Оскол г, Лесной мкр, дом № 9", 1)
    d_kil = make_row_legal(11, "Договор реализации", "ИП Килинкарова Светлана Васильевна", "309516, Белгородская обл, Старый Оскол г, Лесной мкр, дом № 9", 0)
    res_kil = OutletsDeduplicator([OutletRecord(0, m_kil, COL_INDICES), OutletRecord(1, d_kil, COL_INDICES)]).run()
    assert len(res_kil) == 2 and res_kil[0][0] == res_kil[1][0]

    # 3. Address-only Name conflict reject + Legal recall match to own record
    d_bay1 = make_row_legal(20, "Транспортная, 17 а", "ИП Байсунгурова Елена Юрьевна", "!!ИНДЕКС!!, РСО-А, Моздокский р-н, г. Моздок, Транспортная, 17 а", 0, dist="МЕДЧЕСТА-М ООО")
    d_dya = make_row_legal(21, "Транспортная,  17а", "ИП Дьяченко Диана Юрьевна", "!!ИНДЕКС!!, РСО-А, Моздокский р-н, г. Моздок, Транспортная,  17а", 0, dist="МЕДЧЕСТА-М ООО")
    d_bay2 = make_row_legal(22, "Байсунгурова Е.Ю., Моздок", "ИП Байсунгурова Елена Юрьевна", "363758, Северная Осетия - Алания Респ, Моздокский р-н, Моздок г, Транспортная ул, дом № 17, корпус А", 0, dist="РЕНЕССАНС ООО")
    res_bd = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([d_bay1, d_dya, d_bay2])]).run()
    by_id = {r[2][COL_INDICES['id']]: r for r in res_bd}
    assert by_id['20'][0] == by_id['22'][0]
    assert by_id['21'][0] != by_id['20'][0] and by_id['21'][1] == STATUS_UNIQUE

    # 4. Shared shop signboard + different Legal -> downgraded from IDENTICAL to SIMILAR
    d_h1 = make_row_legal(30, "Вл Гастроном Халва Дзапаров (Васо Абаева 87)", "ИП Дзапаров Х. М.", "362007, Северная Осетия - Алания Респ, Владикавказ г, Васо Абаева ул, дом № 87", 0, dist="ФРЕГАТ. ООО")
    d_h2 = make_row_legal(31, "Вл Гастроном Халва (Васо Абаева 87)", "ИП Плиева Софья Павловна", "362007, Северная Осетия - Алания Респ, Владикавказ г, Васо Абаева ул, дом № 87", 0, dist="ФРЕГАТ. ООО")
    res_h = OutletsDeduplicator([OutletRecord(0, d_h1, COL_INDICES), OutletRecord(1, d_h2, COL_INDICES)]).run(include_similarity=True)
    assert len(res_h) == 2 and res_h[0][0] == res_h[1][0]
    assert res_h[1][1] == STATUS_SIMILAR and res_h[1][3] <= 85.0

    # 5. filter_valid_rows & filter_inactive_national_masters
    r_ok0 = make_row(100, "Маг 1", "г. Москва, ул. Ленина, д. 1", 0, dist="Сладкая жизнь плюс ООО")
    r_ok1 = make_row(101, "Маг 1", "г. Москва, ул. Ленина, д. 1", 1, dist="СПЛАТ ГЛОБАЛ")
    r_nat1 = make_row(102, "X5 H085", "г. Москва, ул. Ленина, д. 2", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ")
    r_nat0 = make_row(103, "Дискаунтер_H085", "г. Москва, ул. Ленина, д. 2", 0, dist="ПЯТЁРОЧКА")
    r_bad = make_row(104, "Bad", "г. Москва", "Ru_Санвей", dist="1900-01-01")

    valid, skipped = filter_valid_rows([r_ok0, r_ok1, r_nat1, r_bad], COL_INDICES)
    assert len(valid) == 3 and skipped == [('104', 'Ru_Санвей')]

    # Without any ПЯТЁРОЧКА in IsVendor=0 -> r_nat1 is skipped
    kept_no_nat, n_skip = filter_inactive_national_masters([r_ok0, r_ok1, r_nat1], COL_INDICES)
    assert n_skip == 1 and len(kept_no_nat) == 2

    # With even 1 ПЯТЁРОЧКА in IsVendor=0 -> r_nat1 is KEPT automatically
    kept_with_nat, n_skip2 = filter_inactive_national_masters([r_ok0, r_ok1, r_nat1, r_nat0], COL_INDICES)
    assert n_skip2 == 0 and len(kept_with_nat) == 4


def test_audit_regression_guards_settlements_corp_bridges_legal_abbreviations():
    """
    Regression guards discovered during full Capitals deduplication diff audit:
    - Comma-less district + prefix settlement ('р-н Шенкурский с Ровдино', 'р-н Вожегодский рп Вожега',
      'ул. Коммунаров д. 30, г. Донецк') must not misparse district/street as city.
    - Parent city + subordinate settlement ('г. Макеевка, пос. Угольщик' vs 'с. Угольщик') must match identically.
    - 'ТД'/'ТК' bridges ('Усть-Люга ТД ООО', 'АСА ТД ООО' vs 'ТД АСА ООО') must not trigger false legal conflicts.
    - Copied non-entity legal names ('Прошка №19 Гидротех., 27 А', 'Продукты') and abbreviated FIOs/LLC acronyms
      ('Павлова Н.С.' vs 'ИП Павлова Наталья Сергеевна', 'Мир косметики ООО' vs 'МК') must not downgrade IDENTICAL.
    - Abbreviated FIO legal recall ('Договор реализации' [ИП Лепихина Лариса Петровна] vs 'Лепихина Л.П. ИП') matches.
    - 'Советская 19 Магазин 42' vs 'Советская 19 Аптека 19' must NOT merge.
    - 'ул. Привокзальная, 1 склад №33' parses house=1 and market_units={'склад': {'33'}}.
    """
    # 1. Comma-less district + settlement, street + д. 30 + г. Донецк, parent+sub-settlement
    ident_pairs = [
        (
            make_row_legal(1, "ИП Сафонова Ольга Александровна", "ИП Сафонова Ольга Александровна", "Архангельская область р-н Шенкурский с Ровдино ул Ленина д. 46", 0),
            make_row_legal(2, "Сафонова Ольга Александровна (3 УПД)", "ИП Сафонова Ольга Александровна", "165170, Архангельская область, р-н Шенкурский, с Ровдино, ул Ленина, д. 46", 0),
        ),
        (
            make_row_legal(3, 'ООО "Контакт"', 'ООО "Контакт"', "Вологодская область р-н Вожегодский рп Вожега ул Октябрьская д. 52Б", 0),
            make_row_legal(4, 'ООО "Контакт"', 'ООО "Контакт"', "162160, Вологодская область, р-н Вожегодский, рп Вожега, ул Октябрьская, д. 52б", 0),
        ),
        (
            make_row_legal(5, "Слава ЧП", "", "ул. Коммунаров д. 30, Кировский район, г. Донецк", 1),
            make_row_legal(6, "6203.маг. Слава СЛАВА ООО", 'ООО "СЛАВА"', "283095, Донецкая Народная Республика, г.о. Донецк, г. Донецк, ул. Коммунаров, д. 30", 0),
        ),
        (
            make_row_legal(7, '31418 Повалюхина Татьяна Петровна ФЛП маг."Продукты"', "", 'Обл р-н. Макеевский с. Угольщик ул. Садовая 1 РТТ маг."Продукты"', 1),
            make_row_legal(8, "ПОВАЛЮХИНА Т.П. ИП", "ФИЗИЧЕСКОЕ ЛИЦО-ПРЕДПРИНИМАТЕЛЬ ПОВАЛЮХИНА ТАТЬЯНА ПЕТРОВНА", "ДНР, г. Макеевка, Горняцкий р-н, пос. Угольщик, ул. Садовая, д.1", 0),
        ),
        (
            make_row_legal(9, "Усть-Люга ТД ООО", "", "Кировская обл, Вятскополянский р-н, Усть-Люга д, Советская ул, д. 26а", 1),
            make_row_legal(10, "Усть-Люга ТД ООО", 'ООО "ТД УСТЬ-ЛЮГА"', "Кировская обл, Вятскополянский р-н, Усть-Люга д, Советская ул, д. 26а", 0),
        ),
        (
            make_row_legal(11, "АСА ТД ООО", "", "Краснодарский край, Новороссийск г, Осоавиахима ул, дом 212", 1),
            make_row_legal(12, "ТД АСА ООО", 'ООО "ТД "АСА"', "353900, Краснодарский край, Новороссийск г, Осоавиахима ул, дом № 212", 0),
        ),
        (
            make_row_legal(13, "Павлова Н.С. договор (п. Сотнур)", "Павлова Н.С. договор (п. Сотнур)", "РМЭ, п. Сотнур, ул.Центральная, д. 29", 1),
            make_row_legal(14, "Павлова Н.С.", "ИП Павлова Наталья Сергеевна", "Республика Марий Эл, р-н Волжский, п Сотнур, ул. Центральная, д. 29", 0),
        ),
        (
            make_row_legal(15, "Мир косметики ООО", "", "г. Краснодар, ул. Красная, д. 6", 1),
            make_row_legal(16, 'ООО "Мир косметики" 21 дн', 'ООО "МК"', "г. Краснодар, ул. Красная, д. 6", 0),
        ),
    ]
    for r1, r2 in ident_pairs:
        res = OutletsDeduplicator([OutletRecord(0, r1, COL_INDICES), OutletRecord(1, r2, COL_INDICES)]).run(include_similarity=True)
        assert len(res) == 2 and res[0][0] == res[1][0], f"Failed merge for {r1[1]} vs {r2[1]}"
        assert res[1][1] == STATUS_IDENTICAL, f"Expected IDENTICAL for {r1[1]} vs {r2[1]}, got {res[1][1]} ({res[1][3]})"

    # 2. Abbreviated FIO legal recall: Лепихина Л.П. ИП vs Договор реализации [ИП Лепихина Лариса Петровна]
    m_lep = make_row_legal(20, "Лепихина Л.П. ИП Народный бульвар 101", "", "308009, Белгородская обл, Белгород г, Народный б-р, дом 101", 1)
    d_lep = make_row_legal(21, "Договор реализации Народный бульвар, 101", "ИП Лепихина Лариса Петровна", "308000, Белгородская обл, Белгород г, Народный б-р, дом № 101", 0)
    res_lep = OutletsDeduplicator([OutletRecord(0, m_lep, COL_INDICES), OutletRecord(1, d_lep, COL_INDICES)]).run()
    assert len(res_lep) == 2 and res_lep[0][0] == res_lep[1][0]

    # 3. Советская 19 Магазин 42 vs Советская 19 Аптека 19 must NOT merge
    d_m42 = make_row_legal(30, "Советская 19  Магазин 42", "Советская 19  Магазин 42", "Советская 19  Магазин 42 г. Каспийск", 0)
    d_a19 = make_row_legal(31, "Советская 19 Аптека 19", "Советская 19 Аптека 19", "Советская 19 Аптека 19 г. Каспийск", 0)
    res_sa = OutletsDeduplicator([OutletRecord(0, d_m42, COL_INDICES), OutletRecord(1, d_a19, COL_INDICES)]).run()
    assert len(res_sa) == 2 and res_sa[0][0] != res_sa[1][0]

    # 4. '1 склад №33' house & market unit parsing
    rec_sk = OutletRecord(0, make_row_legal(40, "г. Черкесск, ул. Привокзальная, 1 склад №33", 'ООО "ОПУС"', "г. Черкесск, ул. Привокзальная, 1 склад №33", 0), COL_INDICES)
    assert rec_sk.base_house == "1"
    assert rec_sk.market_units == {"склад": {"33"}}

    # 5. Guarded exact-twin attachment (Step 2b & Step 3b):
    # Truncated Name twin with cleared umbrella legal attaches to same master group as its identical twin,
    # while a conflicting surname at the same address never piggybacks.
    m_zap = make_row_legal(50, "Запорожцева И.Н. ФЛП", "", "ДНР, г. Донецк, Киевский район, ул. Аристова, д. 20/3", 1)
    d_zap1 = make_row_legal(51, "39061. маг. Товары для дома (напротив рынка) Запор", "ИП Запорожцева Инна Николаевна", "283054, ДНР, г. Донецк, ул. Аристова, д. 20/3", 0, dist="ДИСТРИБЬЮТОР ООО")
    d_zap2 = make_row_legal(52, "39061. маг. Товары для дома (напротив рынка) Запор", "", "283054, ДНР, г. Донецк, ул. Аристова, д. 20/3", 0, dist="ДИСТРИБЬЮТОР ООО")
    d_other = make_row_legal(53, "Петрова Анна Сергеевна", "ИП Петрова Анна Сергеевна", "283054, ДНР, г. Донецк, ул. Аристова, д. 20/3", 0, dist="ДИСТРИБЬЮТОР ООО")
    res_zap = OutletsDeduplicator([
        OutletRecord(i, r, COL_INDICES) for i, r in enumerate([m_zap, d_zap1, d_zap2, d_other])
    ]).run(include_similarity=True)
    by_id_z = {r[2][COL_INDICES['id']]: r for r in res_zap}
    assert by_id_z['50'][0] == by_id_z['51'][0] == by_id_z['52'][0]
    assert by_id_z['53'][0] != by_id_z['50'][0] and by_id_z['53'][1] == STATUS_UNIQUE


def test_tander_unset_filter_globus_routing_and_p0_national_fixes():
    """
    All-outlets audit P0 + filters + routing:
    - Tander IsVendor=0 rows with Подсеть='[not set]' or '' are filtered out by filter_tander_unset_subnetwork.
    - ОКЕЙ ООО (take off) rows with Подсеть='Ru_Globus' route to ГИПЕРГЛОБУС, activate Globus masters,
      match semicolon-joined Globus IsVendor=1 masters, and keep original raw_row distributor.
    - МЕТРО masters with city before 1-2 digit code ('МЕТРО Уфа 27') match v0 ('27').
    - ПЯТЁРОЧКА pure-alpha 4-letter codes ('Дискаунтер_HAOK') match 'X5 HAOK'.
    - Cross-region reused-code collisions ('4852-Пятерочка' МО vs Челябинск; 'Лента 3640' СПб vs Карелия) are blocked,
      while same-city oblast typos ('Дикси 50732' Звенигород) and placeholders ('Лента 4025') still merge.
    """
    from deduplicator import filter_tander_unset_subnetwork, filter_inactive_national_masters

    # 1. filter_tander_unset_subnetwork
    t_unset = make_row(1, "Обдукция", "г. Москва, ул. Ленина 1", 0, dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="[not set]")
    t_empty = make_row(2, "Линден", "г. Москва, ул. Ленина 2", 0, dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="")
    t_valid = make_row(3, "Природа", "г. Москва, ул. Ленина 3", 0, dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит")
    t_v1 = make_row(4, "Обдукция", "г. Москва, ул. Ленина 1", 1, dist="ТАНДЕР АО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ", subnetwork="[not set]")
    reg_unset = make_row(5, "Маг", "г. Москва, ул. Ленина 5", 0, dist="АГУР ООО", subnetwork="[not set]")
    kept, n_filt = filter_tander_unset_subnetwork([t_unset, t_empty, t_valid, t_v1, reg_unset], COL_INDICES)
    assert n_filt == 2
    assert {r[COL_INDICES['id']] for r in kept} == {'3', '4', '5'}

    # 2. Globus v1 master fix + ОКЕЙ (Ru_Globus) routing
    gl_m = make_row(10, "Гипер Глобус  Красногорск 1", "Красногорск, Новорижское ш., 22-й км, вл. 1, стр. 1", 1,
                    dist="ГИПЕРГЛОБУС ООО (take-off); СПЛАТ ГЛОБАЛ", subnetwork="Ru_Globus")
    gl_v0 = make_row(11, "КРС", "КРС", 0, dist="ГИПЕРГЛОБУС ООО (take-off)", subnetwork="Ru_Globus", street=" ")
    ok_gl = make_row(12, "КРС", "КРС", 0, dist="ОКЕЙ ООО (take off)", subnetwork="Ru_Globus", street=" ")
    # Even if ONLY ОКЕЙ (Ru_Globus) is present in IsVendor=0, Globus master must NOT be skipped
    kept_nat, n_skip = filter_inactive_national_masters([gl_m, ok_gl], COL_INDICES)
    assert n_skip == 0 and len(kept_nat) == 2

    res_gl = OutletsDeduplicator([
        OutletRecord(0, gl_m, COL_INDICES),
        OutletRecord(1, gl_v0, COL_INDICES),
        OutletRecord(2, ok_gl, COL_INDICES),
    ]).run(include_similarity=True)
    by_id_gl = {r[2][COL_INDICES['id']]: r for r in res_gl}
    assert by_id_gl['10'][0] == by_id_gl['11'][0] == by_id_gl['12'][0]
    assert by_id_gl['12'][2][COL_INDICES['Дистрибьютор']] == "ОКЕЙ ООО (take off)"

    # 3. Metro 1-2 digit master codes ('МЕТРО Уфа 27')
    m_met = make_row(20, "МЕТРО Уфа 27", "Уфа, Кировский район, ул. Рубежная, д. 170", 1,
                     dist="МЕТРО КЭШ ЭНД КЕРРИ ООО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ", subnetwork="Ru_Metro")
    d_met = make_row(21, "27", "Башкортостан Респ, Уфа г, Рубежная ул, 170", 0,
                     dist="МЕТРО КЭШ ЭНД КЕРРИ ООО (take-off) с 01.04.2018", subnetwork="Ru_Metro")
    res_met = OutletsDeduplicator([OutletRecord(0, m_met, COL_INDICES), OutletRecord(1, d_met, COL_INDICES)]).run()
    assert len(res_met) == 2 and res_met[0][0] == res_met[1][0] and res_met[1][1] == STATUS_IDENTICAL

    # 4. Pyaterochka 4-letter pure-alpha code ('Дискаунтер_HAOK')
    m_p5a = make_row(30, "X5 HAOK", "Нижегородская обл, Нижний Новгород г, Генерала Ивлиева ул, 1", 1,
                     dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", subnetwork="Ru_Пятерочка")
    d_p5a = make_row(31, "Дискаунтер_HAOK", "Нижегородская обл, Нижний Новгород г, Генерала Ивлиева ул, 1", 0,
                     dist="ПЯТЁРОЧКА", subnetwork="Ru_Пятерочка")
    res_p5a = OutletsDeduplicator([OutletRecord(0, m_p5a, COL_INDICES), OutletRecord(1, d_p5a, COL_INDICES)]).run()
    assert len(res_p5a) == 2 and res_p5a[0][0] == res_p5a[1][0] and res_p5a[1][1] == STATUS_IDENTICAL

    # 5. Pyaterochka & Lenta cross-region collision guard (and safety on same-city oblast typo & placeholder)
    m_col = make_row(40, "4852-Пятерочка", "Московская обл. п.Елизаветино Центральная ул. 1", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ")
    d_col = make_row(41, "Пятёрочка 4852", "Челябинская обл., Троицк, Гагарина улица, 16в", 0, dist="ПЯТЁРОЧКА")
    res_col = OutletsDeduplicator([OutletRecord(0, m_col, COL_INDICES), OutletRecord(1, d_col, COL_INDICES)]).run()
    assert len(res_col) == 1 and res_col[0][1] == STATUS_UNIQUE

    m_lcol = make_row(42, "Лента 3640", "Санкт-Петербург г, Гражданский пр-кт, 39", 1, dist="Лента ООО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ")
    d_lcol = make_row(43, "Лента 3640", "Карелия, Сортавала г, Победы ул, 21", 0, dist="Лента ООО (take-off) с 01.04.2018")
    res_lcol = OutletsDeduplicator([OutletRecord(0, m_lcol, COL_INDICES), OutletRecord(1, d_lcol, COL_INDICES)]).run()
    assert len(res_lcol) == 1 and res_lcol[0][1] == STATUS_UNIQUE

    # Oblast typo on SAME city+street ('Звенигород, Строителей') MUST STILL MERGE
    m_dx = make_row(44, "50732 Дикси", ", Мурманская обл., Звенигород, Строителей проезд, 2", 1, dist="Дикси Юг АО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ")
    d_dx = make_row(45, "ДИКСИ-50732", "Московская область, г. Звенигород, Строителей проезд, 2", 0, dist="Дикси Юг АО (take-off) с 01.04.2018")
    res_dx = OutletsDeduplicator([OutletRecord(0, m_dx, COL_INDICES), OutletRecord(1, d_dx, COL_INDICES)]).run()
    assert len(res_dx) == 2 and res_dx[0][0] == res_dx[1][0] and res_dx[1][1] == STATUS_IDENTICAL

    # Placeholder address containing store code ('Москва г, Лента/4025') MUST STILL MERGE
    m_lph = make_row(46, "Лента 4025", "Москва г, Лента/4025", 1, dist="Лента ООО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ")
    d_lph = make_row(47, "Лента 4025", "Томская обл, Томский р-н, Зональная Станция п, Тихая 1", 0, dist="Лента ООО (take-off) с 01.04.2018")
    res_lph = OutletsDeduplicator([OutletRecord(0, m_lph, COL_INDICES), OutletRecord(1, d_lph, COL_INDICES)]).run()
    assert len(res_lph) == 2 and res_lph[0][0] == res_lph[1][0]


def test_p1_p2_optprom_address_in_name_market_units_auchan_and_new_nationals():
    """
    All-outlets audit P1 (5, 7-list, 8) + P2 (9, 10, 11):
    - ОПТПРОМ glued postal/address suffix ('физ. лицо454139...', 'ИПСвердловская обл...'): matches clean master
      and blocks different IPs ('Бурхонова ИП628606' vs 'Ахмедов ИП628606').
    - Address-in-name: secondary settlement ('Витязево') and single-word rhyming surnames ('Макарьева' vs 'Лазарева') rejected.
    - Conflicting market pavilions ('пав. 34' vs 'пав. 50') rejected even for same entrepreneur.
    - Auchan code-less v1 master ('Ашан Ижевск') matches v0 '(057) IZHEVSK' AND same-code twin '57'.
    - Дикси ОНЛАЙН isolated in Step 3, shares coverage master when both listed (GID 3048).
    - Minor parsing: 'Ответственносью', CSV ', 97, 1,', 'Советская ул маг.Ландыш', 'РЦ для ГИП50' vs 'ГИП60'.
    """
    # 1. ОПТПРОМ recall & precision
    m_br = make_row_legal(1, "Брылкина М.А. физ. лицо", "", "454139, Челябинская обл, Челябинск г, Дербентская ул, д. 45, кор. 1", 1, dist="ОПТПРОМ ООО (Урал); СПЛАТ ГЛОБАЛ")
    d_br = make_row_legal(2, "Брылкина М.А. физ. лицо454139, Челябинская обл, Че", "ИП Брылкина Марина Анатольевна", "454139, Челябинская обл, Челябинск г, Дербентская ул, д. 45, кор. 1", 0, dist="ОПТПРОМ ООО (Урал)")
    res_br = OutletsDeduplicator([OutletRecord(0, m_br, COL_INDICES), OutletRecord(1, d_br, COL_INDICES)]).run()
    assert len(res_br) == 2 and res_br[0][0] == res_br[1][0] and res_br[1][1] == STATUS_IDENTICAL

    m_kr = make_row_legal(3, "Корюкова Н.В ИП", "", "Свердловская обл, Екатеринбург г, Космонавтов пр-кт, д. 10", 1, dist="ОПТПРОМ ООО (Урал); СПЛАТ ГЛОБАЛ")
    d_kr = make_row_legal(4, "Корюкова Н.В ИПСвердловская обл, Екатеринбург г, К", "ИП Корюкова Наталья Владимировна", "Свердловская обл, Екатеринбург г, Космонавтов пр-кт, д. 10", 0, dist="ОПТПРОМ ООО (Урал)")
    res_kr = OutletsDeduplicator([OutletRecord(0, m_kr, COL_INDICES), OutletRecord(1, d_kr, COL_INDICES)]).run()
    assert len(res_kr) == 2 and res_kr[0][0] == res_kr[1][0] and res_kr[1][1] == STATUS_IDENTICAL

    d_bu = make_row_legal(5, "Бурхонова Ш.М. ИП628606, ХМАО - Югра АО, Нижневарт", "ИП Бурхонова Шоира Мирзокурбоновна", "628606, Ханты-Мансийский Автономный округ - Югра АО, Нижневартовск г, Победы пр-кт, д. 10", 0, dist="ОПТПРОМ ООО (Урал)")
    d_ah = make_row_legal(6, "Ахмедов В.Э.ИП628606, ХМАО - Югра АО, Нижневартовс", "ИП Ахмедов Вугар Элчин Оглы", "628606, Ханты-Мансийский Автономный округ - Югра АО, Нижневартовск г, Победы пр-кт, д. 10", 0, dist="ОПТПРОМ ООО (Урал)")
    res_ba = OutletsDeduplicator([OutletRecord(0, d_bu, COL_INDICES), OutletRecord(1, d_ah, COL_INDICES)]).run()
    assert len(res_ba) == 2 and res_ba[0][0] != res_ba[1][0]

    # 2. Address-in-name: Витязево settlement & Макарьева vs Лазарева rhyming surnames
    m_ar = make_row_legal(10, "Арутюнян Ш.Л. ИП////// п. Витязево, ул. Скифская, д. 14, магазин Копеечка", "", "353417, Краснодарский край, Анапский р-н, Анапа г, Витязево с, Скифская ул, дом № 14", 1)
    d_bl = make_row_legal(11, "Бламбирус К.А. ИП//////п. Витязево, ул. Скифская, д. 14", "ИП Бламбирус Ксения Андреевна", "353417, Краснодарский край, Анапский р-н, Анапа г, Витязево с, Скифская ул, дом № 14", 0)
    res_ab = OutletsDeduplicator([OutletRecord(0, m_ar, COL_INDICES), OutletRecord(1, d_bl, COL_INDICES)]).run()
    assert len(res_ab) == 1 and res_ab[0][1] == STATUS_UNIQUE

    m_mk = make_row_legal(12, "Макарьева Е.И. ИП п. Янтарный, ул. Индустриальная, д. 24 А", "", "346715, Ростовская обл, Аксайский р-н, Янтарный п, Индустриальная ул, дом № 24, корпус А", 1)
    d_lz = make_row_legal(13, "Лазарева Л.И. ИП п. Янтарный, ул. Индустриальная, д. 24 А", "ИП Лазарева Лидия Ивановна", "346715, Ростовская обл, Аксайский р-н, Янтарный п, Индустриальная ул, дом № 24, корпус А", 0)
    res_ml = OutletsDeduplicator([OutletRecord(0, m_mk, COL_INDICES), OutletRecord(1, d_lz, COL_INDICES)]).run()
    assert len(res_ml) == 1 and res_ml[0][1] == STATUS_UNIQUE

    # 3. Conflicting pavilions for SAME owner -> do NOT merge (even with a pavilion-less bridging record in Step 2b!)
    m_rd = make_row_legal(20, "ИП Радченко Роман Анатольевич", "", "г. Владивосток, Адмирала Юмашева, д. 2, пав. 34", 1)
    d_rd_bridge = make_row_legal(210, "ИП Радченко Роман Анатольевич", "ИП Радченко Роман Анатольевич", "г. Владивосток, Адмирала Юмашева, д. 2", 0)
    d_rd = make_row_legal(21, "ИП Радченко Роман Анатольевич", "ИП Радченко Роман Анатольевич", "г. Владивосток, Адмирала Юмашева, д. 2, пав. 50", 0)
    res_rd = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([m_rd, d_rd_bridge, d_rd])]).run()
    by_rd = {r[2][0]: r for r in res_rd}
    assert by_rd["20"][0] == by_rd["210"][0]
    assert by_rd["21"][0] != by_rd["20"][0] and by_rd["21"][1] == STATUS_UNIQUE

    # 4. Auchan code-less v1 geo fallback + Step 2b same-code twin attachment
    m_au = make_row(30, "Ашан Ижевск", "г. Ижевск, г. Ижевск, ул. Ленина, д. 136", 1,
                    dist="АШАН ООО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ", subnetwork="Ru_Ашан")
    d_au1 = make_row(31, "(057) IZHEVSK", "Удмуртия, гИжевск, ул. Ленина, 136", 0,
                     dist="АШАН ООО (take-off) с 01.04.2018", subnetwork="Ru_Ашан")
    d_au2 = make_row(32, "57", "(057) IZHEVSK", 0,
                     dist="АШАН ООО (take-off) с 01.04.2018", subnetwork="Ru_Ашан", street=" ")
    res_au = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([m_au, d_au1, d_au2])]).run()
    assert len(res_au) == 3 and res_au[0][0] == res_au[1][0] == res_au[2][0]

    # 5. Дикси ОНЛАЙН: isolated in Step 3 when no shared master, shares master when both listed (GID 3048)
    d_do = make_row(40, "ДИКСИ-47280", "г.Луга, пр-кт Урицкого, д.39", 0, dist="Дикси ОНЛАЙН")
    d_dy = make_row(41, "ДИКСИ-47280", "г.Луга, пр-кт Урицкого, д.39", 0, dist="Дикси Юг АО (take-off) с 01.04.2018")
    res_iso = OutletsDeduplicator([OutletRecord(0, d_do, COL_INDICES), OutletRecord(1, d_dy, COL_INDICES)]).run()
    assert len(res_iso) == 2 and res_iso[0][0] != res_iso[1][0]

    m_sh = make_row(42, "71058 Дикси", "Тульская обл., Тула, Михеева улица, 15", 1,
                    dist="Дикси ОНЛАЙН; Дикси Юг АО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ")
    d_sh1 = make_row(43, "ДИКСИ-71058", "г.Тула, ул. Михеева, д.15", 0, dist="Дикси Юг АО (take-off) с 01.04.2018")
    d_sh2 = make_row(44, "71058", "г.Тула, ул.Михеева, д.15", 0, dist="Дикси ОНЛАЙН")
    res_sh = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([m_sh, d_sh1, d_sh2])]).run()
    assert len(res_sh) == 3 and res_sh[0][0] == res_sh[1][0] == res_sh[2][0]

    # 6. Minor parsing P2.11: 'Ответственносью', 'Советская ул маг.Ландыш', 'РЦ для ГИП50' vs 'ГИП60'
    m_g50 = make_row_legal(50, "РЦ для ГИП50", "", "142184, Московская обл, Подольск г, Коммунальная ул, дом 30, корп. 1", 1)
    d_g60 = make_row_legal(51, "РЦ для ГИП60", 'АО "УК "СТАРТ"', "142184, Московская обл, Подольск г, Коммунальная ул, дом 30, корп. 1", 0)
    res_g = OutletsDeduplicator([OutletRecord(0, m_g50, COL_INDICES), OutletRecord(1, d_g60, COL_INDICES)]).run()
    assert len(res_g) == 1 and res_g[0][1] == STATUS_UNIQUE

    m_ya = make_row_legal(52, 'Общество с Ограниченной Ответственносью  "Янта-Чита-Розница"', "", "672014, Забайкальский край, Чита г, Набережная ул, дом № 86", 1)
    d_ya = make_row_legal(53, 'ООО "Янта-Чита-Розница" (г.Чита  ул. Набережная, 86  Янта)', 'ООО "Янта-Чита-Розница"', "672014, Забайкальский край, Чита г, Набережная ул, дом 86", 0)
    res_ya = OutletsDeduplicator([OutletRecord(0, m_ya, COL_INDICES), OutletRecord(1, d_ya, COL_INDICES)]).run()
    assert len(res_ya) == 2 and res_ya[0][0] == res_ya[1][0]

    m_bn = make_row_legal(54, "Бондарь Марина Сергеевна ИП(Рубцовск)", "", "659714, Алтайский край, Поспелихинский р-н, Николаевка с, Советская ул, дом № 6", 1)
    d_bn = make_row_legal(55, "Бондарь М.С.", "ИП Бондарь Марина Сергеевна", "659714, Алтайский край, Поспелихинский р-н, Николаевка с, Советская ул маг.Ландыш, дом № 6", 0)
    res_bn = OutletsDeduplicator([OutletRecord(0, m_bn, COL_INDICES), OutletRecord(1, d_bn, COL_INDICES)]).run()
    assert len(res_bn) == 2 and res_bn[0][0] == res_bn[1][0]


def test_drogeri_retail_hybrid_rule():
    """
    Hybrid matching rule for ДРОГЕРИ РИТЕЙЛ ООО (Улыбка Радуги / Альпари):
    - Pass 1: integer code without leading zeros ('улыбка радуги0369' <-> 'Улыбка Радуги 369',
      'улыбка радуги0983' <-> 'ЭРА take off 983') -> IDENTICAL (100%).
    - Pass 1 blocks conflicting explicit codes ('улыбка радуги4117' vs 'ЭРА take off 1906').
    - Pass 2: strict address fallback for uncoded 'Улыбка Радуги СПБ' / legacy 'Альпари - Москва - 1045'
      -> SIMILAR (85%) when unique city & unique v0 code, matching full street stems + street type + exact full_house.
    - Pass 2 blocks street-type mismatch ('Московский пр.' vs 'Московская ул.'), partial street mismatch
      ('Большая Советская' vs 'Советская'), and multi-code/multi-city ambiguity ('Кирова ул. 5').
    """
    dist_v0 = "ДРОГЕРИ РИТЕЙЛ ООО"
    dist_v1 = "ДРОГЕРИ РИТЕЙЛ ООО; СПЛАТ ГЛОБАЛ"

    rows = [
        # Pass 1: code 369 beats wrong-city SPb master on Lenina 57
        make_row(1, "Улыбка Радуги 369", "198320, Санкт-Петербург, Красное Село, Ленина пр д57", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(2, "Улыбка Радуги СПБ", "184670, Мурманская обл., Гаджиево, Ленина ул 57/1", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(3, "улыбка радуги0369", "Ленина пр д57", 0, dist=dist_v0, subnetwork="[not set]"),
        # Pass 1: ЭРА take off 983
        make_row(4, "ЭРА take off 983", "Архангельск, Тимме ул., 4, к5", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(5, "улыбка радуги0983", "Тимме ул. 4 корп. 5", 0, dist=dist_v0, subnetwork="[not set]"),
        # Pass 1 conflict: 4117 vs 1906 on same street -> must NOT merge
        make_row(6, "ЭРА take off 1906", "г Москва, ул Поляны, д 5", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(7, "улыбка радуги4117", "Поляны ул. 5", 0, dist=dist_v0, subnetwork="[not set]"),
        # Pass 2 clean hits: uncoded Улыбка Радуги СПБ and legacy Alpari
        make_row(8, "Улыбка Радуги СПБ", "198096, г. Санкт-Петербург, Санкт-Петербург, Автовская ул., д4", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(9, "улыбка радуги0001", "Автовская ул д4", 0, dist=dist_v0, subnetwork="[not set]"),
        make_row(10, "Альпари - Москва - 1045", "г.Москва, Проспект Мира д.78А", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(11, "улыбка радуги0769", "Мира пр. 78А", 0, dist=dist_v0, subnetwork="[not set]"),
        # Pass 2 street type guard: Московский пр. 10 != Московская ул. 10
        make_row(12, "Улыбка Радуги СПБ", "173014, Новгородская обл., Великий Новгород, Московская ул., д. 10", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(13, "улыбка радуги4447", "Московский пр. 10", 0, dist=dist_v0, subnetwork="[not set]"),
        # Pass 2 full street set guard: Большая Советская 28 != Советская 28
        make_row(14, "Альпари Казань", "г.Болгары, ул.Советская, 28", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(15, "улыбка радуги5526", "Большая Советская ул. 28", 0, dist=dist_v0, subnetwork="[not set]"),
        # Pass 2 multi-code v0 ambiguity guard: 4058 and 0102 both on Кирова ул. 5 -> neither merges with Ковдор!
        make_row(16, "Улыбка Радуги СПБ", "184141, Мурманская обл., Ковдор, Кирова ул., д5", 1, dist=dist_v1, subnetwork="Ru_Улыбка Радуги"),
        make_row(17, "улыбка радуги4058", "Кирова ул. 5", 0, dist=dist_v0, subnetwork="[not set]"),
        make_row(18, "улыбка радуги0102", "Кирова ул. д5", 0, dist=dist_v0, subnetwork="[not set]"),
    ]

    recs = [OutletRecord(i, r, COL_INDICES) for i, r in enumerate(rows)]
    res = OutletsDeduplicator(recs).run(include_similarity=True)
    by_id = {r[2][0]: r for r in res}

    # Pass 1: 369 and 983 -> IDENTICAL 100%
    assert by_id["3"][0] == by_id["1"][0] and by_id["3"][1] == STATUS_IDENTICAL and by_id["3"][3] == 100.0
    assert "2" not in by_id
    assert by_id["5"][0] == by_id["4"][0] and by_id["5"][1] == STATUS_IDENTICAL and by_id["5"][3] == 100.0
    # Pass 1 code conflict: 4117 stays UNIQUE
    assert "6" not in by_id and by_id["7"][1] == STATUS_UNIQUE
    # Pass 2 clean hits: Улыбка Радуги СПБ -> IDENTICAL 100%, legacy Альпари -> SIMILAR 85%
    assert by_id["9"][0] == by_id["8"][0] and by_id["9"][1] == STATUS_IDENTICAL and by_id["9"][3] == 100.0
    assert by_id["11"][0] == by_id["10"][0] and by_id["11"][1] == STATUS_SIMILAR and by_id["11"][3] == 85.0
    # Pass 2 guards: street type, full street set, multi-code ambiguity all rejected
    assert "12" not in by_id and by_id["13"][1] == STATUS_UNIQUE
    assert "14" not in by_id and by_id["15"][1] == STATUS_UNIQUE
    assert "16" not in by_id and by_id["17"][1] == STATUS_UNIQUE and by_id["18"][1] == STATUS_UNIQUE
    assert by_id["17"][0] != by_id["18"][0]


def test_audit_v3_pyaterochka_ssiv_tander_komandor_step2b_and_region_guard():
    """
    Audit v3 fixes:
    1. Pyaterochka cross-region ('Брянск' vs 'Москва, Москва', 'МО' vs 'Ханты-Мансийский АО') and
       same-region ('Ногинск' vs 'Климовск') code collisions blocked using AccountingSystemAddress ONLY,
       while genuine same-suburb ('Крутая Горка') stays merged.
    2. SSIV (Верный) extracts trailing code from 'СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018 2231'.
    3. Tander cross-region homonym ('Алексей' Краснодар vs Тамбов) blocked, while 'Северная Осетия' == 'РСО-Алания' stays merged.
    4. Regular distributors:
       - Brand-subset legal cross-match ('ООО "Торговая сеть Командор"' / 'ООО "ТС КОМАНДОР"' <-> 'Командор208/ТС Командор/...').
       - Step 2b exact-FIO bridge pulls unmatched v0 into v1 group when same FIO + exact full house.
       - 'аул'/'ст-ца' settlement extraction + cross-region guard prevents 'Адыгея Хатукай аул Крюков' <-> 'Алтай Залесово Карнаков'
         and 'Дагестан Каспийск' <-> 'Осетия Змейская ст-ца'.
    """
    # 1. Pyaterochka collisions (no Street column needed!)
    p5_m1 = make_row(1, "4141-Пятерочка г. Почеп", "Брянская обл. г.Почеп Мира ул. 64 А", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_d1 = make_row(2, "Пятёрочка 4141", "Москва, Москва, Чертановская улица, 47к1", 0, dist="ПЯТЁРОЧКА", street="")
    p5_m2 = make_row(3, "4810-Пятерочка г. Щелково", "Московская обл. г.Щелково Фряновское ш. 72", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_d2 = make_row(4, "Дискаунтер_4810", "Ханты-Мансийский АО, Сургут г, Григория Кукуевицкого ул, 15", 0, dist="ПЯТЁРОЧКА", street="")
    p5_m3 = make_row(5, "5409-Пятерочка", "Московская обл. г.Ногинск 3-го Интернационала ул. 236А", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_d3 = make_row(6, "Пятёрочка 5409", "Московская обл., Климовск, Симферопольская улица, 11", 0, dist="ПЯТЁРОЧКА", street="")
    p5_m4 = make_row(7, "X5 E211", "Омская обл., Крутая Горка п., Российская улица, 7А", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_d4 = make_row(8, "Гипермаркет_E211", "Омская обл. г.Омск, мкр.Крутая Горка Российская ул 7А", 0, dist="ПЯТЁРОЧКА", street="")
    res_p5 = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([p5_m1, p5_d1, p5_m2, p5_d2, p5_m3, p5_d3, p5_m4, p5_d4])]).run()
    by_p5 = {r[2][0]: r for r in res_p5}
    assert "1" not in by_p5 and by_p5["2"][1] == STATUS_UNIQUE
    assert "3" not in by_p5 and by_p5["4"][1] == STATUS_UNIQUE
    assert "5" not in by_p5 and by_p5["6"][1] == STATUS_UNIQUE
    assert by_p5["7"][0] == by_p5["8"][0] and by_p5["8"][1] == STATUS_IDENTICAL

    # 2. SSIV trailing code after date
    ss_m = make_row(10, "СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018 2231", "Санкт-Петербург, Среднерогатская улица, 11стр1", 1,
                    dist="СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ", subnetwork="Ru_Верный")
    ss_d = make_row(11, "2231", "Санкт-Петербург, Среднерогатская улица, 11стр1", 0,
                    dist="СОЮЗ СВ. ИОАННА ВОИНА ООО (take-off) с 01.04.2018", subnetwork="Ru_Верный")
    res_ss = OutletsDeduplicator([OutletRecord(0, ss_m, COL_INDICES), OutletRecord(1, ss_d, COL_INDICES)]).run()
    assert len(res_ss) == 2 and res_ss[0][0] == res_ss[1][0] and res_ss[1][1] == STATUS_IDENTICAL

    # 3. Tander cross-region guard (AccountingSystemAddress only)
    tn_m1 = make_row(20, "Алексей", "Краснодарский край, Щербиновский р-н, Ейское Укрепление с, Советов ул, 10", 1,
                     dist="ТАНДЕР АО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ", subnetwork="Ru_Магнит")
    tn_d1 = make_row(21, "Алексей", "Тамбовская обл, Тамбов г, Воронежская ул, 18", 0,
                     dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит")
    tn_m2 = make_row(22, "Гугкаевский", "Северная Осетия - Алания Респ, Владикавказ г, Гугкаева ул, 61", 1,
                     dist="ТАНДЕР АО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ", subnetwork="Ru_Магнит")
    tn_d2 = make_row(23, "Гугкаевский", "РСО-Алания, Владикавказ г, Гугкаева ул, 61", 0,
                     dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит")
    res_tn = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([tn_m1, tn_d1, tn_m2, tn_d2])]).run()
    by_tn = {r[2][0]: r for r in res_tn}
    assert "20" not in by_tn and by_tn["21"][1] == STATUS_UNIQUE
    assert by_tn["22"][0] == by_tn["23"][0] and by_tn["23"][1] == STATUS_IDENTICAL

    # 4a. Regular: Командор legal subset & glued brand+digits ('Командор121') cross-match
    km_m = make_row_legal(30, "Командор208/ТС Командор/Лес.Горького,110,стр.2", "", "662541, Красноярский край, Лесосибирск г, Горького ул, 110, стр 2", 1, dist="Алмакор и К ООО; СПЛАТ ГЛОБАЛ")
    km_d = make_row_legal(31, 'ООО "Торговая сеть  Командор"', 'ООО "ТС КОМАНДОР"', "(Хороший К-208) 662541, Красноярский край, Лесосибирск г, Горького ул, 110, стр 2", 0, dist="Алмакор и К ООО")
    km_m2 = make_row_legal(32, "Командор122/Зеленогорск /ТС Ком/Хороший/ бенк", "", "663694, Красноярский край, Зеленогорск г, Энергетиков ул, дом 2", 1, dist="Алмакор и К ООО; СПЛАТ ГЛОБАЛ")
    km_d2 = make_row_legal(33, 'ООО "Торговая сеть Командор"', 'ООО "ТС КОМАНДОР"', "(Хороший К-122) 663690, Красноярский край, Зеленогорск г, Энергетиков ул, дом 2", 0, dist="Алмакор и К ООО")
    res_km = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([km_m, km_d, km_m2, km_d2])]).run()
    by_km = {r[2][0]: r for r in res_km}
    assert by_km["30"][0] == by_km["31"][0] and by_km["32"][0] == by_km["33"][0]

    # 4b. Regular: Step 2b exact-FIO bridge (address-only v1 master + matched v0_A + unmatched v0_B with same FIO)
    fr_m = make_row_legal(40, "Вилючинск г, Крашенинникова ул, дом 32", "", "684090, Камчатский край, Вилючинск г, Крашенинникова ул, дом 32", 1)
    fr_d1 = make_row_legal(41, "Вилючинск г, Крашенинникова ул, дом 32", "ИП Фролов Александр Евгеньевич", "684090, Камчатский край, Вилючинск г, Крашенинникова ул, дом 32", 0, dist="Дист 1")
    fr_d2 = make_row_legal(42, "Индивидуальный предприниматель Фролов Александр Евгеньевич", "ИП Фролов Александр Евгеньевич", "684090, Камчатский край, Вилючинск г, Крашенинникова ул, дом 32", 0, dist="Дист 2")
    res_fr = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([fr_m, fr_d1, fr_d2])]).run()
    assert len(res_fr) == 3 and res_fr[0][0] == res_fr[1][0] == res_fr[2][0]

    # 4c. Regular: Хатукай аул (Адыгея) != Залесово (Алтай) and Каспийск (Дагестан) != Змейская ст-ца (Осетия)
    kr_m = make_row_legal(50, "Крюков Д.В. ИП", "", "Адыгея Респ, Красногвардейский р-н, Хатукай аул, Комсомольская ул, дом 4А", 1)
    kr_d = make_row_legal(51, "Карнаков С.В. ИП", "ИП Карнаков Семён Владимирович", "659220, Алтайский край, р-н Залесовский, с Залесово, ул Комсомольская, влд. 4а", 0)
    res_kr = OutletsDeduplicator([OutletRecord(0, kr_m, COL_INDICES), OutletRecord(1, kr_d, COL_INDICES)]).run()
    assert len(res_kr) == 1 and res_kr[0][1] == STATUS_UNIQUE

    bn_m = make_row_legal(52, 'Магазин "Baby Ням " №2 Аджиниязова Т.Т.', "", "Республика Дагестан, г. Каспийск, ул.Ленина, д. 37", 1)
    bn_d = make_row_legal(53, "Зм Школа №2 (Ленина 37)", "", "363621, Северная Осетия - Алания Респ, Кировский р-н, Змейская ст-ца, Ленина ул, дом № 37", 0)
    res_bn = OutletsDeduplicator([OutletRecord(0, bn_m, COL_INDICES), OutletRecord(1, bn_d, COL_INDICES)]).run()
    assert len(res_bn) == 1 and res_bn[0][1] == STATUS_UNIQUE


def test_audit_v4_auchan_year_comma_city_p5_moskovskaya_and_street_typo_blocking():
    """
    Audit v4 fixes:
    1. Auchan 'Ашан Краснодар 2007' ignores 4-digit year '2007' -> matches '(021) KRASNODAR' via geo fallback.
    2. Comma-city fallback preserves 'Россия, Томская обл, Томский, Кисловка' and 'Якутск, Чайковского, д. 16'
       and 'Россия, Томская область, Томкс' (transposition typo).
    3. Pyaterochka cross-region guard does NOT let 'Московская ул.' in Чувашия/Ростов match 'Московская обл.'
       or 'Тульское ш.' match 'Тульская обл.'.
    4. Street-typo blocking key (city + FIO surname + base_house) catches 1-letter street typos
       ('Севастьянова' vs 'Севостьянова', 'Революционная' vs 'Революциоонная', 'Кафаевых' vs 'Кафоевых').
    """
    # 1. Auchan 2007 year ignored -> matches (021) KRASNODAR
    au_m = make_row(1, "Ашан Краснодар 2007", "г. Краснодар, г. Краснодар, ул. Уральская, 79, Краснодарский край", 1,
                    dist="АШАН ООО (take-off) с 01.04.2018; СПЛАТ ГЛОБАЛ", subnetwork="Ru_Ашан")
    au_d = make_row(2, "(021) KRASNODAR", "Краснодарский край,гКраснодар,ул. Уральская, д. 79", 0,
                    dist="АШАН ООО (take-off) с 01.04.2018", subnetwork="Ru_Ашан")
    res_au = OutletsDeduplicator([OutletRecord(0, au_m, COL_INDICES), OutletRecord(1, au_d, COL_INDICES)]).run()
    assert len(res_au) == 2 and res_au[0][0] == res_au[1][0]

    # 2. Comma-city fallback regression checks
    ka_m = make_row_legal(10, "ИП Калошин А.А.-Кисловка, ул. Строителей", "", "634508, Томская обл, Томский р-н, Кисловка д, Строителей ул, дом № 12", 1)
    ka_d = make_row_legal(11, "Калошин Антон Алексеевич ИП", "ИП Калошин Антон Алексеевич", "Россия, 634508, Томская обл, Томский, Кисловка, ул Строителей, дом 12", 0)
    res_ka = OutletsDeduplicator([OutletRecord(0, ka_m, COL_INDICES), OutletRecord(1, ka_d, COL_INDICES)]).run()
    assert len(res_ka) == 2 and res_ka[0][0] == res_ka[1][0]

    zh_m = make_row_legal(12, "ООО Жалмаус (безнал)", "", "Якутск, Чайковского, д. 16", 1)
    zh_d = make_row_legal(13, "ЖАЛМАУС ООО", 'ООО "ЖАЛМАУС"', '677008, Саха /Якутия/ Респ, Якутск г, Чайковского ул, дом № 16', 0)
    res_zh = OutletsDeduplicator([OutletRecord(0, zh_m, COL_INDICES), OutletRecord(1, zh_d, COL_INDICES)]).run()
    assert len(res_zh) == 2 and res_zh[0][0] == res_zh[1][0]

    de_m = make_row_legal(14, "Дернин Денис Андреевич ИП", "", "Россия. 634040. Томская обл. г. Томск Иркутский Тракт 44", 1)
    de_d = make_row_legal(15, "Дернин Д.А. (р)", "ИП Дернин Денис Андреевич", "Россия, Томская область, Томкс, Иркутский тракт, 44", 0)
    res_de = OutletsDeduplicator([OutletRecord(0, de_m, COL_INDICES), OutletRecord(1, de_d, COL_INDICES)]).run()
    assert len(res_de) == 2 and res_de[0][0] == res_de[1][0]

    # 3. Pyaterochka: 'Московская ул.' in Чувашия, postal code '424039' containing '4039',
    #    and border-agglomeration distinct-city + distinct-street + distinct-house (Москва vs Подольск) must all stay separate
    p5_m = make_row(20, "3543-Пятерочка г. Ивантеевка", "Московская обл. г.Ивантеевка Новоселки ул. 8 магазин", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_d = make_row(21, "Дискаунтер_3543", "Чувашия, Алатырь г, Московская ул, 106А", 0, dist="ПЯТЁРОЧКА", street="")
    res_p5 = OutletsDeduplicator([OutletRecord(0, p5_m, COL_INDICES), OutletRecord(1, p5_d, COL_INDICES)]).run()
    assert len(res_p5) == 1 and res_p5[0][1] == STATUS_UNIQUE

    p5_m2 = make_row(22, "4039-Пятерочка д. Степанщино", "Московская обл. д.Степанщино Центральная ул. 55", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_d2 = make_row(23, "Дискаунтер_4039", "424039, Республика Марий Эл, г.Йошкар-Ола, Красноармейская ул., 116, А", 0, dist="ПЯТЁРОЧКА", street="")
    res_p5_2 = OutletsDeduplicator([OutletRecord(0, p5_m2, COL_INDICES), OutletRecord(1, p5_d2, COL_INDICES)]).run()
    assert len(res_p5_2) == 1 and res_p5_2[0][1] == STATUS_UNIQUE

    p5_m3 = make_row(24, "3825-Пятерочка г. Москва", "г. Москва г.Москва Гурьянова ул. 55 А", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_d3 = make_row(25, "Дискаунтер_3825", "142111, Московская обл., г.Подольск, Рязановское ш., 13", 0, dist="ПЯТЁРОЧКА", street="")
    res_p5_3 = OutletsDeduplicator([OutletRecord(0, p5_m3, COL_INDICES), OutletRecord(1, p5_d3, COL_INDICES)]).run()
    assert len(res_p5_3) == 1 and res_p5_3[0][1] == STATUS_UNIQUE

    # 4. Street-typo blocking key: 'Севастьянова' vs 'Севостьянова', 'Революционная' vs 'Революциоонная',
    #    dotless initials 'Черемисина С И' ('Велинградская' vs 'Велинградскся'), hyphenated city 'кош-хабль' vs 'кошхабль'
    vs_m = make_row_legal(30, "Восканян Фрунзе Варданович - Омега", "", "694051, Сахалинская обл, Долинский р-н, Долинск г, Севастьянова ул, д. 8", 1)
    vs_d = make_row_legal(31, "ИП Восканян Фрунзе Варданович", "ИП Восканян Фрунзе Варданович", "694051, Сахалинская обл, Долинский р-н, Долинск г, Севостьянова ул, д. 8", 0)
    res_vs = OutletsDeduplicator([OutletRecord(0, vs_m, COL_INDICES), OutletRecord(1, vs_d, COL_INDICES)]).run()
    assert len(res_vs) == 2 and res_vs[0][0] == res_vs[1][0]

    br_m = make_row_legal(32, "Бороздина Н.Г. ИП", "", "658540, Алтайский край, Ребрихинский р-н, Ребриха с, Революционная ул, дом № 3", 1)
    br_d = make_row_legal(33, "Бороздина Н.Г. ИП", "ИП Бороздина Наталья Геннадьевна", "658540, Алтайский край, Ребрихинский р-н, Ребриха с, Революциоонная ул, дом № 3", 0)
    res_br = OutletsDeduplicator([OutletRecord(0, br_m, COL_INDICES), OutletRecord(1, br_d, COL_INDICES)]).run()
    assert len(res_br) == 2 and res_br[0][0] == res_br[1][0]

    ch_m = make_row_legal(34, "Черемисина С И", "", "Ставропольский край, г. Кисловодск, ул. Велинградская, д. 32", 1)
    ch_d = make_row_legal(35, "ИП Черемисина С И. г. Кисловодск", "", "Ставропольский край, г. Кисловодск, ул. Велинградскся, д. 32", 0)
    res_ch = OutletsDeduplicator([OutletRecord(0, ch_m, COL_INDICES), OutletRecord(1, ch_d, COL_INDICES)]).run()
    assert len(res_ch) == 2 and res_ch[0][0] == res_ch[1][0]

    kh_m = make_row_legal(36, "ИП Камова М.Б  а.Кош-Хабль ул.Пилорамная 2", "", "а. Кош-Хабль, Пилорамная, дом № 2", 1)
    kh_d = make_row_legal(37, "Камова М.Б., КЧР  (БАГИРА)", "ИП Камова М.Б.", "КЧР, с.Кошхабль, ул. Пилорамная, 2", 0)
    res_kh = OutletsDeduplicator([OutletRecord(0, kh_m, COL_INDICES), OutletRecord(1, kh_d, COL_INDICES)]).run()
    assert len(res_kh) == 2 and res_kh[0][0] == res_kh[1][0]


def test_audit_v5_dadata_cross_audit_p0_and_p1_fixes():
    """
    Audit v5 fixes (from DaData cross-audit):
    P0.1: Glued alpha-start Pyaterochka codes ('ПятёрочкаD326' <-> 'Дискаунтер_D326').
    P0.2: Cross-region guard blocks common-street collisions ('Тавда Ленина 100' vs 'Лямбирь Ленина 40',
          'ст-ца Советская' vs 'Советская ул.', 'Адмирала Макарова' vs 'Адмирала Старикова', Tander 'Поющий'),
          while preserving genuine oblast geocoder typos ('Троицк Сони Кривой 34', 'Зеленогорск Набережная 75А').
    P1.3: 'АДД №...' / 'ТДБ №...' contract numbers do not conflict as store_codes.
    P1.4: 'улМира', 'улС оветская', 'ул Макаренко18/1', and '(бывш. Ленина)' merge cleanly without false positives.
    P1.5: 'пав' unit cutoff, '23/1-2,', ',,,,Якутск,,Курашова,29,2,', 'пер. Школьный 3, 1', and corner addresses
          ('Свободы, 226/Строителей, 12' matches both Свободы 226 and Строителей 12, never Свободы 12).
    P1.6: Compound brands ('ФудЭкспорт' <-> 'Фуд Экспорт', 'СБЕРКОРЗИНА' <-> 'Сбер Корзина') merge;
          Step 2b initials guard blocks 'Багирова Х.С.К.' from absorbing 'ИП Садыгов'.
    """
    # P0.1: Glued PyaterochkaD326
    p5_gm = make_row(1, "ПятёрочкаD326", "Московская обл., Чехов, Вокзальная улица, 1а", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street="")
    p5_gd = make_row(2, "Дискаунтер_D326", "Московская обл, Чехов г, Столбовая пгт, Вокзальная ул, стр 1А", 0, dist="ПЯТЁРОЧКА", street="")
    res_p5g = OutletsDeduplicator([OutletRecord(0, p5_gm, COL_INDICES), OutletRecord(1, p5_gd, COL_INDICES)]).run()
    assert len(res_p5g) == 2 and res_p5g[0][0] == res_p5g[1][0] and res_p5g[1][1] == STATUS_IDENTICAL

    # P0.2: Cross-region common-street collisions blocked; oblast typos on same house preserved
    col_pairs = [
        (
            make_row(10, "4831-Пятерочка", "Свердловская обл. г.Тавда Ленина ул. 100 пом.1", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street=""),
            make_row(11, "Дискаунтер_4831", "Мордовия, Лямбирский р-н, Лямбирь с, Ленина ул, 40", 0, dist="ПЯТЁРОЧКА", street=""),
        ),
        (
            make_row(12, "4480-Пятерочка ст. Советская", "Краснодарский край ст-ца Советская Ленина ул. 276", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street=""),
            make_row(13, "Дискаунтер_4480", "Смоленская обл. г.Рославль, Советская ул. 82", 0, dist="ПЯТЁРОЧКА", street=""),
        ),
        (
            make_row(14, "Дискаунтер_3BVD", "Краснодарский край, Краснодар г, им. Адмирала Макарова ул, 5, к 2", 0, dist="ПЯТЁРОЧКА", street=""),
            make_row(15, "Дискаунтер_3BVD", "Пермский край, Пермь г, Адмирала Старикова ул, 17", 0, dist="ПЯТЁРОЧКА", street=""),
        ),
        (
            make_row(16, "Поющий", "Адыгея, Красногвардейский р-н, Красногвардейское с, Молодежная ул, 4", 0, dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит", street=""),
            make_row(17, "Поющий", "Московская обл, Красногорск г, Молодежная ул, 6", 0, dist="ТАНДЕР АО (take-off) с 01.04.2018", subnetwork="Ru_Магнит", street=""),
        ),
    ]
    for r_a, r_b in col_pairs:
        res_c = OutletsDeduplicator([OutletRecord(0, r_a, COL_INDICES), OutletRecord(1, r_b, COL_INDICES)]).run()
        if r_a[COL_INDICES['IsVendor']] == '1':
            assert len(res_c) == 1 and res_c[0][1] == STATUS_UNIQUE
        else:
            assert len(res_c) == 2 and res_c[0][0] != res_c[1][0]

    # Genuine oblast geocoder typos on identical street + house MUST still merge
    keep_pairs = [
        (
            make_row(20, "Пятёрочка336W", "Москва, Троицк, Сони Кривой улица, 34", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street=""),
            make_row(21, "Дискаунтер_336W", "Челябинская обл. г.Троицк, Сони Кривой ул 34", 0, dist="ПЯТЁРОЧКА", street=""),
        ),
        (
            make_row(22, "Пятерочка 34PN", "663692 Красноярский край,г.Зеленогорск ,Набережная ул 75А", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street=""),
            make_row(23, "Дискаунтер_34PN", "663692, г.Санкт-Петербург, г.Зеленогорск, Набережная ул, 75А", 0, dist="ПЯТЁРОЧКА", street=""),
        ),
        (
            make_row(24, "Дискаунтер_36W0", "Челябинская обл, Сосновский р-н, Северный п, Энтузиастов ул, 1", 1, dist="ПЯТЁРОЧКА; СПЛАТ ГЛОБАЛ", street=""),
            make_row(25, "Дискаунтер_36W0", "Челябинская обл, Сосновский р-н, Кременкуль с, Северный пер, территория ТК Северный, 1", 0, dist="ПЯТЁРОЧКА", street=""),
        ),
    ]
    for r_a, r_b in keep_pairs:
        res_k = OutletsDeduplicator([OutletRecord(0, r_a, COL_INDICES), OutletRecord(1, r_b, COL_INDICES)]).run()
        assert len(res_k) == 2 and res_k[0][0] == res_k[1][0]

    # P1.3: Baris TD АДД contract numbers no longer conflict
    ba_m = make_row_legal(30, "Эрдынеева Д.О.(дог№1/1-18, АДД №205/12-17)", "", "673005, Забайкальский край, Петровск-Забайкальский г, Ленина ул, дом 23, кв. 15", 1)
    ba_d = make_row_legal(31, "Эрдынеева Д.О.(дог№1/19-24, АДД №57/19-19)", "ИП Эрдынеева Диана Олеговна", ",673005,Забайкальский край,,Петровск-Забайкальский г,,Ленина ул,23,,15", 0)
    res_ba = OutletsDeduplicator([OutletRecord(0, ba_m, COL_INDICES), OutletRecord(1, ba_d, COL_INDICES)]).run()
    assert len(res_ba) == 2 and res_ba[0][0] == res_ba[1][0]

    # P1.4: 'улМира', 'улС оветская', 'Макаренко18/1', '(бывш. Ленина)'
    p14_pairs = [
        (
            make_row_legal(40, "Красритейл", "", "Новосибирск улМира 61", 1, street=""),
            make_row_legal(41, "Красритейл ООО", 'ООО "КРАСРИТЕЙЛ"', "630024, Новосибирская обл., г.Новосибирск, ул.Мира 61", 0, street=""),
        ),
        (
            make_row_legal(42, "Кропотов Дмитрий Васильевич ИП", "ИП Кропотов Дмитрий Васильевич", "Куженерский р-н, пгт Куженер,улС оветская, Дом 25", 0, street=""),
            make_row_legal(43, "Кропотов Дмитрий Васильевич ИП", "ИП Кропотов Дмитрий Васильевич", "425550, Марий Эл Респ, р-н Куженерский, пгт Куженер, ул Советская, д. 25", 0, street=""),
        ),
        (
            make_row_legal(44, "Яхонт ООО (Макаренко)", "", "354000, Краснодарский край, Сочи г, Макаренко ул, дом № 18", 1, street=""),
            make_row_legal(45, "ЯХОНТ ООО", 'ООО "ЯХОНТ"', "Краснодарский край, г Сочи, р-н Центральный, ул Макаренко18/1", 0, street=""),
        ),
        (
            make_row_legal(46, "38515.маг. Универсал Калиниченко Эдуард Эдуардович", "", "285700, Донецкая Народная Республика, м.о. Волновахский, г. Волноваха, ул. Центральная (бывш.Ленина), д. 94", 1, street=""),
            make_row_legal(47, "Калиниченко Эдуард Эдуардович", "ИП Калиниченко Эдуард Эдуардович", "285700, Донецкая Народная респ., р-н Волновахский, г. Волноваха, ул. Ленина, д. 94", 0, street=""),
        ),
    ]
    for r_a, r_b in p14_pairs:
        res_14 = OutletsDeduplicator([OutletRecord(0, r_a, COL_INDICES), OutletRecord(1, r_b, COL_INDICES)]).run()
        assert len(res_14) == 2 and res_14[0][0] == res_14[1][0], f"Failed P1.4 pair: {r_a[1]} vs {r_b[1]}"

    # Negative '(бывш. Ленина)' vs unrelated 'ул. Кирова'
    bv_m = make_row_legal(48, "Калиниченко Эдуард Эдуардович", "", "285700, ДНР, г. Волноваха, ул. Центральная (бывш.Ленина), д. 94", 1, street="")
    bv_d = make_row_legal(49, "Калиниченко Эдуард Эдуардович", "ИП Калиниченко Эдуард Эдуардович", "285700, ДНР, г. Волноваха, ул. Кирова, д. 94", 0, street="")
    res_bv_neg = OutletsDeduplicator([OutletRecord(0, bv_m, COL_INDICES), OutletRecord(1, bv_d, COL_INDICES)]).run()
    assert len(res_bv_neg) == 1 and res_bv_neg[0][1] == STATUS_UNIQUE

    # P1.5: 'пав', '23/1-2,', ',,,,Якутск,,Курашова,29,2,', 'Школьный 3, 1', and corner addresses
    p15_pairs = [
        (
            make_row_legal(50, "ИП Колесникова Елена Владимировна", "", "г.Владивосток, ул.Героев Хасана 4 пав 3", 1, street=""),
            make_row_legal(51, "ИП Колесникова Елена Владимировна", "ИП Колесникова Елена Владимировна", "г. Владивосток, Героев Хасана, д. 4", 0, street=""),
        ),
        (
            make_row_legal(52, "Сецко Сергей Егорович", "", "663181, Россия, Красноярский край, Енисейск г, Промышленная ул, 23/1-2,", 1, street=""),
            make_row_legal(53, "ИП Сецко Сергей Егорович", "ИП Сецко Сергей Егорович", "(Продукты) 663181, Красноярский край, Енисейск г, Промышленная ул, дом № 23/1-2", 0, street=""),
        ),
        (
            make_row_legal(54, "ИП Шаталова Юлия Олеговна", "", ",,,,Якутск,,Курашова,29,2,", 1, street=""),
            make_row_legal(55, "Шаталова Юлия Олеговна", "ИП Шаталова Юлия Олеговна", "677000, Саха /Якутия/ Респ, Якутск г, Курашова ул, дом № 29/2 маг. Домашний", 0, street=""),
        ),
        (
            make_row_legal(56, "м-н Солнечный парус", "", "Тымовский р-н, с. Красная-Тымь, пер. Школьный 3, 1", 1, street=""),
            make_row_legal(57, "м-н Солнечный парус", "ИП Азимов Усмон Одилович", "694406, Сахалинская обл, Тымовский р-н, Красная Тымь с, Школьный пер, д. 3", 0, street=""),
        ),
        # Corner Type A: matches side 1 (Свободы 226) AND side 2 (Строителей 12)
        (
            make_row_legal(58, "ИП Попов Д. С./003 Св-Строителей", "", "443051, г Самара, ул Свободы, д 226", 1, street=""),
            make_row_legal(59, "ИП Попов Д. С./003 Св-Строителей", "ИП Попов Дмитрий Сергеевич", "Самарская обл., г.Самара, ул.Свободы, 226/Строителей, 12", 0, street=""),
        ),
        (
            make_row_legal(60, 'ООО "Горторг плюс 1"/ул. Октябрьская, д. 21/ул. Рожкова, д. 25 магазин', "", "г. Бузулук, ул. Октябрьская, д. 21/ул. Рожкова, д. 25", 1, street=""),
            make_row_legal(61, 'ООО "Горторг плюс 1"/ул. Октябрьская, д. 21/ул. Рожкова, д. 25 маг 39', 'ООО "Горторг плюс 1"', "461040, г. Бузулук, ул. Рожкова, стр. №25", 0, street=""),
        ),
        # Corner Type B: Комсомольская/Пушкина 106 Б/1 А <-> Комсомольская 106Б
        (
            make_row_legal(62, "Автайкина О.А. ИП Бузулук", "", "461040, Оренбургская обл, г Бузулук, ул Комсомольская, стр 106Б", 1, street=""),
            make_row_legal(63, "Автайкина О.А. ИП Бузулук", "ИП Автайкина О.А.", "г. Бузулук, ул. Комсомольская/ул. Пушкина 106 Б/1 А", 0, street=""),
        ),
    ]
    for r_a, r_b in p15_pairs:
        res_15 = OutletsDeduplicator([OutletRecord(0, r_a, COL_INDICES), OutletRecord(1, r_b, COL_INDICES)]).run()
        assert len(res_15) == 2 and res_15[0][0] == res_15[1][0], f"Failed P1.5 pair: {r_a[1]} vs {r_b[1]}"

    # Negative corner cross-pairing: 'Свободы, 226/Строителей, 12' must NEVER match 'Свободы, 12'!
    cn_m = make_row_legal(64, "ИП Попов Д. С.", "", "443051, г Самара, ул Свободы, д 12", 1, street="")
    cn_d = make_row_legal(65, "ИП Попов Д. С.", "", "Самарская обл., г.Самара, ул.Свободы, 226/Строителей, 12", 0, street="")
    res_cn_neg = OutletsDeduplicator([OutletRecord(0, cn_m, COL_INDICES), OutletRecord(1, cn_d, COL_INDICES)]).run()
    assert len(res_cn_neg) == 1 and res_cn_neg[0][1] == STATUS_UNIQUE

    # P1.6: Compound brand spacing & Step 2b initials surname guard
    cb_pairs = [
        (
            make_row_legal(70, "Фуд Экспорт ООО", "", "Новый п Молодежная ул 19А м-н \"Продукты\"", 1, street=""),
            make_row_legal(71, 'ФудЭкспорт ООО (п. Новый, ул. Молодежная, д. 19А, м-н "Домашний")', 'ООО "ФУД ЭКСПОРТ"', "684016, Камчатский край, р-н Елизовский, п Новый, ул Молодежная, влд. 19а", 0, street=""),
        ),
        (
            make_row_legal(72, "ООО Сбер Корзина", "", "297240, Респ Крым, Советский р-н, с Пруды, ул Керченская, д 15А", 1, street=""),
            make_row_legal(73, "СБЕРКОРЗИНА ООО р-н Советский, с Пруды, ул Керченская, д. 15А", 'ООО "СБЕРКОРЗИНА"', "Республика Крым, р-н Советский, с Пруды, ул Керченская, д. 15А", 0, street=""),
        ),
    ]
    for r_a, r_b in cb_pairs:
        res_cb = OutletsDeduplicator([OutletRecord(0, r_a, COL_INDICES), OutletRecord(1, r_b, COL_INDICES)]).run()
        assert len(res_cb) == 2 and res_cb[0][0] == res_cb[1][0], f"Failed P1.6 compound brand: {r_a[1]} vs {r_b[1]}"

    # Step 2b initials guard: 'Багирова Х.С.К., ИП' must NOT pull in 'ИП Садыгов Сахиль Сеймур Оглы' via an address-only bridge
    m_bag = make_row_legal(80, "Багирова Х.С.К., ИП, Владивосток, ул. Набережная 5в", "", "Приморский край, Владивосток г, Набережная ул, дом № 5 В", 1, street="")
    d_bridge = make_row_legal(81, "г. Владивосток, Набережная, д. 5В", "ИП Садыгов Сахиль Сеймур Оглы", "г. Владивосток, Набережная, д. 5В", 0, dist="Дист А", street="")
    d_sad = make_row_legal(82, "ИП Садыгов Сахиль Сеймур Оглы", "ИП Садыгов Сахиль Сеймур Оглы", "г. Владивосток, Набережная, д. 5В", 0, dist="Дист Б", street="")
    res_bag = OutletsDeduplicator([OutletRecord(i, r, COL_INDICES) for i, r in enumerate([m_bag, d_bridge, d_sad])]).run()
    by_bag = {r[2][0]: r for r in res_bag}
    assert ("80" not in by_bag) or (by_bag["82"][0] != by_bag["80"][0])















