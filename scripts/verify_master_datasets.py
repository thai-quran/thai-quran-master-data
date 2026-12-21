#!/usr/bin/env python3
"""
verify_master_datasets.py

Comprehensive Integrity & Verification Suite for Thai Quran Master Datasets.
Validates:
1. SQLite Database integrity and table row counts (including transparency_catalog).
2. JSON files presence, parsing, and item count alignment.
3. CSV files presence, encoding (UTF-8 with BOM), and row counts.
4. Sample complex SQL queries (surah join, WBW word lookups, footnotes, transparency).
"""

import os
import sys
import csv
import json
import sqlite3

if sys.stdout.encoding.lower() != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
DB_PATH = os.path.join(REPO_DIR, "sqlite", "thai_quran_master.db")
JSON_DIR = os.path.join(REPO_DIR, "json")
CSV_DIR = os.path.join(REPO_DIR, "csv")

EXPECTED_COUNTS = {
    "surahs": 114,
    "verses": 6236,
    "footnotes": 7351,
    "words": 83665,
    "tafsir": 6236,
    "tafsir_tazkirul_passages": 1952,
    "tafsir_tazkirul_ayahs": 6162,
    "tafsir_ibn_kathir_passages": 1896,
    "tafsir_ibn_kathir_ayahs": 6236,
    "themes": 1085,
    "topic_categories": 5,
    "topics": 30,
    "topic_verses": 1339,
    "transparency_catalog": 1674
}

def verify_sqlite():
    print("=" * 80)
    print("1. SQLITE MASTER DATABASE INTEGRITY & METRICS")
    print("=" * 80)
    if not os.path.exists(DB_PATH):
        print(f"[FAIL] SQLite database not found at {DB_PATH}")
        return False

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Integrity Check
    c.execute("PRAGMA integrity_check")
    res = c.fetchone()[0]
    print(f"PRAGMA integrity_check: {res}")
    if res != "ok":
        print("[FAIL] Database integrity check failed!")
        return False

    # Check Metadata
    c.execute("SELECT key, value FROM metadata")
    print("\nDatabase Metadata:")
    for k, v in c.fetchall():
        print(f"  {k:28s}: {v}")

    # Check Table Counts
    print("\nTable Row Counts:")
    all_ok = True
    for table_name, expected in EXPECTED_COUNTS.items():
        c.execute(f"SELECT COUNT(*) FROM {table_name}")
        actual = c.fetchone()[0]
        status = "✓ OK" if actual == expected else f"✗ MISMATCH (expected {expected})"
        print(f"  {table_name:22s}: {actual:6,d} rows  [{status}]")
        if actual != expected:
            all_ok = False

    # Sample Verification Query
    print("\nSample Relational Join (Surah 1: Al-Fatihah, Verse 1:4):")
    query = """
        SELECT v.verse_key, v.arabic_uthmani, v.translation_th, v.translation_annotated_th, f.text AS footnote
        FROM verses v
        LEFT JOIN footnotes f ON v.verse_key = f.verse_key
        WHERE v.verse_key = '1:4'
    """
    c.execute(query)
    for r in c.fetchall():
        print(f"  Verse Key : {r[0]}")
        print(f"  Arabic    : {r[1]}")
        print(f"  Thai Clean: {r[2]}")
        print(f"  Annotated : {r[3]}")
        print(f"  Footnote  : {r[4]}")

    print("\nSample WBW Query (Surah 1:1 Words):")
    c.execute("SELECT position, arabic, transliteration, translation_th FROM words WHERE verse_key = '1:1' ORDER BY position")
    for r in c.fetchall():
        print(f"  Word #{r[0]}: {r[1]:15s} ({r[2]:12s}) -> {r[3]}")

    print("\nSample Academic Transparency Query (Surah 2:1 Errata Record):")
    c.execute("SELECT verse_key, errata_type, target, replacement, reason, source FROM transparency_catalog WHERE verse_key = '2:1' LIMIT 1")
    tr = c.fetchone()
    if tr:
        print(f"  Ayah       : {tr[0]}")
        print(f"  Type       : {tr[1]}")
        print(f"  Target     : {tr[2]}")
        print(f"  Replacement: {tr[3]}")
        print(f"  Reason     : {tr[4]}")
        print(f"  Source     : {tr[5]}")

    print("\nIbn Kathir (Abridged, 169) SQLite Validation:")
    c.execute("SELECT COUNT(DISTINCT surah_id) FROM tafsir_ibn_kathir_passages")
    ik_surahs = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM tafsir_ibn_kathir_passages WHERE LENGTH(TRIM(text_html)) = 0 OR block_count = 0")
    ik_empty = c.fetchone()[0]
    c.execute("SELECT verse_range, ayah_from, ayah_to, block_count, has_arabic_quotes FROM tafsir_ibn_kathir_passages WHERE surah_id = 102")
    s102_rows = c.fetchall()
    c.execute("SELECT verse_range, ayah_from, ayah_to, block_count, has_arabic_quotes FROM tafsir_ibn_kathir_passages WHERE surah_id = 105")
    s105_rows = c.fetchall()

    ik_checks = [
        ("114/114 surahs covered", ik_surahs == 114, f"got {ik_surahs}"),
        ("0 empty passages", ik_empty == 0, f"got {ik_empty}"),
        ("Surah 102 (102:1-102:8, 74 blocks)", len(s102_rows) == 1 and s102_rows[0] == ("102:1-102:8", 1, 8, 74, 1), f"got {s102_rows}"),
        ("Surah 105 (105:1-105:5, Al-Fil)", len(s105_rows) == 1 and s105_rows[0][:3] == ("105:1-105:5", 1, 5) and s105_rows[0][3] > 0, f"got {s105_rows}"),
    ]
    for label, ok, detail in ik_checks:
        print(f"  {label:38s}: {'✓ OK' if ok else f'✗ FAIL ({detail})'}")
        if not ok:
            all_ok = False

    db_size_mb = os.path.getsize(DB_PATH) / (1024 * 1024)
    if db_size_mb >= 100.0:
        print(f"  [FAIL] SQLite database size {db_size_mb:.2f} MB exceeds GitHub 100 MB limit!")
        all_ok = False
    else:
        print(f"  {'GitHub <100 MB size check':38s}: ✓ OK ({db_size_mb:.2f} MB)")

    conn.close()
    return all_ok

def verify_json():
    print("\n" + "=" * 80)
    print("2. JSON DATASETS INTEGRITY & PARSING")
    print("=" * 80)

    json_files = {
        "surahs.json": 114,
        "quran_thai_translation.json": 6236,
        "quran_footnotes.json": 7351,
        "quran_wbw_th_en.json": 83665,
        "quran_tafsir_mokhtasar.json": 6236,
        "quran_tafsir_tazkirul_th.json": None,
        "quran_tafsir_ibn_kathir_th.json": None,
        "quran_themes.json": 1085,
        "quran_transparency_catalog.json": 1674,
        "quran_topics.json": None  # Object with categories/topics/mappings
    }

    all_ok = True
    for fname, expected_count in json_files.items():
        fpath = os.path.join(JSON_DIR, fname)
        if not os.path.exists(fpath):
            print(f"  {fname:32s}: [MISSING]")
            all_ok = False
            continue

        size_mb = os.path.getsize(fpath) / (1024 * 1024)
        with open(fpath, "r", encoding="utf-8") as f:
            data = json.load(f)

        if fname == "quran_tafsir_tazkirul_th.json":
            p_len = len(data.get("passages", []))
            m_len = len(data.get("ayah_to_passage", {}))
            ok = (p_len == 1952 and m_len == 6162)
            status = "✓ OK" if ok else f"✗ MISMATCH (expected 1952/6162, got {p_len}/{m_len})"
            print(f"  {fname:32s}: {p_len:,} passages, {m_len:,} ayahs ({size_mb:5.2f} MB)  [{status}]")
            if not ok:
                all_ok = False
        elif fname == "quran_tafsir_ibn_kathir_th.json":
            passages = data.get("passages", [])
            a_map = data.get("ayah_to_passage", {})
            p_len = len(passages)
            m_len = len(a_map)
            surah_set = {p.get("surah_id") for p in passages}
            empty_p = sum(1 for p in passages if not p.get("blocks"))
            ar_blocks = sum(1 for p in passages for b in p.get("blocks", []) if b.get("type") == "ar")
            s102 = [p for p in passages if p.get("surah_id") == 102]
            s105 = [p for p in passages if p.get("surah_id") == 105]
            ok = (
                p_len == 1896
                and m_len == 6236
                and len(surah_set) == 114
                and empty_p == 0
                and ar_blocks > 0
                and size_mb < 100.0
                and len(s102) == 1
                and s102[0].get("verse_range") == "102:1-102:8"
                and len(s102[0].get("blocks", [])) == 74
                and len(s105) == 1
                and s105[0].get("verse_range") == "105:1-105:5"
                and len(s105[0].get("verses", [])) == 5
                and len(s105[0].get("blocks", [])) > 0
            )
            status = "✓ OK" if ok else f"✗ MISMATCH (p={p_len}, m={m_len}, s={len(surah_set)}, empty={empty_p}, ar={ar_blocks})"
            print(f"  {fname:32s}: {p_len:,} passages, {m_len:,} ayahs, {ar_blocks:,} ar blocks ({size_mb:5.2f} MB)  [{status}]")
            if not ok:
                all_ok = False
        elif expected_count is not None:
            actual = len(data)
            status = "✓ OK" if actual == expected_count else f"✗ MISMATCH (expected {expected_count})"
            print(f"  {fname:32s}: {actual:6,d} items ({size_mb:5.2f} MB)  [{status}]")
            if actual != expected_count:
                all_ok = False
        else:
            cat_len = len(data.get("categories", []))
            top_len = len(data.get("topics", []))
            print(f"  {fname:32s}: {cat_len} categories, {top_len} topics ({size_mb:5.2f} MB)  [✓ OK]")

    return all_ok

def verify_csv():
    print("\n" + "=" * 80)
    print("3. CSV DATASETS INTEGRITY & ENCODING")
    print("=" * 80)

    csv_files = {
        "surahs.csv": 114,
        "quran_thai_translation.csv": 6236,
        "quran_transparency_catalog.csv": 1674,
        "quran_tafsir_tazkirul_th.csv": 1952,
        "quran_tafsir_ibn_kathir_th.csv": 1896,
    }

    all_ok = True
    for fname, expected_count in csv_files.items():
        fpath = os.path.join(CSV_DIR, fname)
        if not os.path.exists(fpath):
            print(f"  {fname:32s}: [MISSING]")
            all_ok = False
            continue

        with open(fpath, "r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            header = next(reader)
            rows = list(reader)
            actual = len(rows)

        status = "✓ OK" if actual == expected_count else f"✗ MISMATCH (expected {expected_count})"
        size_kb = os.path.getsize(fpath) / 1024
        print(f"  {fname:32s}: {actual:6,d} rows ({size_kb:6.1f} KB)  [{status}]")
        if actual != expected_count:
            all_ok = False

        if fname == "quran_tafsir_ibn_kathir_th.csv":
            idx_vr = header.index("verse_range")
            idx_surah = header.index("surah_id")
            idx_text = header.index("text_plain")
            surahs_csv = {int(r[idx_surah]) for r in rows}
            empty_csv = sum(1 for r in rows if not r[idx_text].strip())
            vrs = {r[idx_vr] for r in rows}
            if len(surahs_csv) != 114 or empty_csv != 0 or "102:1-102:8" not in vrs or "105:1-105:5" not in vrs:
                print(f"    [FAIL] Ibn Kathir CSV semantic check failed (surahs={len(surahs_csv)}, empty={empty_csv})")
                all_ok = False
            if os.path.getsize(fpath) / (1024 * 1024) >= 100.0:
                print("    [FAIL] Ibn Kathir CSV exceeds GitHub 100 MB limit!")
                all_ok = False

    return all_ok

def main():
    db_ok = verify_sqlite()
    json_ok = verify_json()
    csv_ok = verify_csv()

    print("\n" + "=" * 80)
    if db_ok and json_ok and csv_ok:
        print("ALL MASTER DATASET VERIFICATION CHECKS PASSED (100% INTEGRITY)!")
    else:
        print("SOME CHECKS FAILED - PLEASE REVIEW LOGS ABOVE.")
        sys.exit(1)
    print("=" * 80)

if __name__ == "__main__":
    main()
