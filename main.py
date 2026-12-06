import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from config import (
    PROJECT_ROOT,
    RESULTS_DIR,
    OUTPUT_FILENAME_PATTERN,
    INCLUDE_SIMILARITY_PERCENT,
)
from excel_handler import find_input_excel_file, read_excel_data, write_excel_results
from deduplicator import (
    OutletRecord,
    OutletsDeduplicator,
    filter_valid_rows,
    filter_tander_unset_subnetwork,
    filter_inactive_national_masters,
)


def main():
    parser = argparse.ArgumentParser(description="Outlets Deduplication - Сопоставление торговых точек")
    parser.add_argument(
        "--similarity",
        dest="include_similarity",
        action="store_true",
        default=INCLUDE_SIMILARITY_PERCENT,
        help="Выводить колонку 'Similarity %%' в итоговом файле Excel (по умолчанию из config.py)"
    )
    parser.add_argument(
        "--no-similarity",
        dest="include_similarity",
        action="store_false",
        help="НЕ выводить колонку 'Similarity %%' в итоговом файле Excel"
    )
    args = parser.parse_args()
    include_similarity = args.include_similarity

    start_total_time = time.time()
    print("=" * 70)
    print("      Outlets Deduplication - Сопоставление торговых точек")
    print("=" * 70)
    print(f"Опция 'Similarity %': {'ВКЛЮЧЕНА' if include_similarity else 'ВЫКЛЮЧЕНА'}")

    # 1. Locate input file
    print(f"\n[1/4] Поиск исходного Excel-файла в корне проекта ({PROJECT_ROOT})...")
    try:
        input_file = find_input_excel_file(PROJECT_ROOT)
        print(f" -> Найден файл: {input_file.name} (размер: {input_file.stat().st_size / (1024 * 1024):.1f} MB)")
    except Exception as e:
        print(f" ОШИБКА поиска файла: {e}")
        sys.exit(1)

    # 2. Read Excel data
    print("\n[2/4] Чтение данных из Excel...")
    t0 = time.time()
    try:
        headers, rows, col_indices = read_excel_data(input_file)
        print(f" -> Загружено строк: {len(rows):,} за {time.time() - t0:.2f} сек.")
    except Exception as e:
        print(f" ОШИБКА при чтении файла: {e}")
        sys.exit(1)

    # 3. Preprocessing and Deduplication
    print("\n[3/4] Нормализация адресов и дедупликация...")
    t0 = time.time()
    rows, skipped_bad = filter_valid_rows(rows, col_indices)
    if skipped_bad:
        preview = ", ".join(f"id={rid} (IsVendor={iv!r})" for rid, iv in skipped_bad[:10])
        print(f" [ВНИМАНИЕ] Отфильтровано битых строк с некорректным IsVendor: {len(skipped_bad)} ({preview})")
    rows, skipped_tander = filter_tander_unset_subnetwork(rows, col_indices)
    if skipped_tander:
        print(f" [ВНИМАНИЕ] Отфильтровано ТТ дистрибьютора ТАНДЕР с Подсеть = '[not set]': {skipped_tander:,}")
    rows, skipped_nat = filter_inactive_national_masters(rows, col_indices)
    if skipped_nat:
        print(f" -> Пропущено неактивных строк покрытия федеральных сетей (отсутствуют среди IsVendor=0): {skipped_nat:,}")
    records = [OutletRecord(i, r, col_indices) for i, r in enumerate(rows)]
    prep_time = time.time() - t0
    print(f" -> Подготовка и нормализация {len(records):,} записей: {prep_time:.2f} сек.")

    t0 = time.time()
    dedup = OutletsDeduplicator(records)
    results = dedup.run(include_similarity=include_similarity)
    dedup_time = time.time() - t0
    print(f" -> Сопоставление и группировка: {dedup_time:.2f} сек.")
    print(f" -> Сформировано итоговых строк: {len(results):,}")

    # Statistics
    status_counts = {}
    group_ids = set()
    for item in results:
        final_id = item[0]
        status = item[1]
        status_counts[status] = status_counts.get(status, 0) + 1
        group_ids.add(final_id)

    print("\nСтатистика сопоставления:")
    print(f"  - Всего уникальных групп (Итоговый ID): {len(group_ids):,}")
    for st, cnt in sorted(status_counts.items()):
        print(f"  - Статус '{st}': {cnt:,} строк")

    # 4. Save results
    print("\n[4/4] Запись результатов в Excel...")
    t0 = time.time()
    completion_dt = datetime.now()
    output_filename = completion_dt.strftime(OUTPUT_FILENAME_PATTERN)
    output_path = RESULTS_DIR / output_filename

    try:
        write_excel_results(output_path, headers, results, include_similarity=include_similarity)
        write_time = time.time() - t0
        print(f" -> Файл успешно сохранен: {output_path}")
        print(f" -> Время записи: {write_time:.2f} сек.")
    except Exception as e:
        print(f" ОШИБКА при записи файла: {e}")
        sys.exit(1)

    total_time = time.time() - start_total_time
    print("\n" + "=" * 70)
    print(f" Работа завершена за {total_time:.2f} сек. ({total_time / 60:.1f} мин.)")
    print("=" * 70)


if __name__ == "__main__":
    main()
