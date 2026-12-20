#!/usr/bin/env python3
"""
build_ota_patch.py

Generates tiny, versioned delta patches + manifest.json for zero-Supabase OTA
content updates in thai-quran-app via Cloudflare R2
(https://thai-quran-assets.doxman13.workers.dev/ota/manifest.json).

Workflow:
  1. When shipping a new App Store / Play Store build with fresh bundled data
     (matching OfflineQuranDatabaseService._targetDbVersion, e.g. 52):
       python3 scripts/build_ota_patch.py --init-baseline 52

  2. Whenever you fix typos/translations/tafsir/WBW/footnotes later:
       python3 scripts/build_master_datasets.py
       python3 scripts/verify_master_datasets.py
       python3 scripts/build_ota_patch.py --generate-patch --summary "Fix Surah 5 typos"

  3. Upload ota/manifest.json and ota/patches/patch_<N>.json to Cloudflare R2
     under the `ota/` prefix. Users receive the fix silently (~5-30 KB) with
     zero Supabase queries and zero app store review!
"""

import argparse
import gzip
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
JSON_DIR = os.path.join(REPO_DIR, "json")
OTA_DIR = os.path.join(REPO_DIR, "ota")
PATCHES_DIR = os.path.join(OTA_DIR, "patches")
MANIFEST_PATH = os.path.join(OTA_DIR, "manifest.json")
BASELINE_PATH = os.path.join(OTA_DIR, ".baseline_snapshot.json.gz")

SCHEMA_VERSION = 1


def load_current_snapshot() -> dict:
    """Build a compact canonical dictionary snapshot of all OTA-patchable datasets."""
    with open(os.path.join(JSON_DIR, "quran_thai_translation.json"), "r", encoding="utf-8") as f:
        trans_list = json.load(f)
    verses = {}
    for row in trans_list:
        vk = row["verse_key"]
        verses[vk] = {
            "translation_th": row.get("translation_th", ""),
            "translation_annotated_th": row.get("translation_annotated_th", ""),
            "tafsir_th": row.get("tafsir_th", ""),
        }

    with open(os.path.join(JSON_DIR, "quran_wbw_th_en.json"), "r", encoding="utf-8") as f:
        wbw_list = json.load(f)
    words = {}
    for w in wbw_list:
        key = f"{w['verse_key']}:{w['position']}"
        words[key] = w.get("translation_th", "")

    with open(os.path.join(JSON_DIR, "quran_footnotes.json"), "r", encoding="utf-8") as f:
        fn_list = json.load(f)
    # Group footnotes by verse_key matching assets/footnotes/thai_footnotes.json shape
    fn_by_verse: dict[str, list[dict]] = {}
    for fn in fn_list:
        vk = fn["verse_key"]
        fn_by_verse.setdefault(vk, []).append({
            "id": fn.get("footnote_marker", 0),
            "origId": fn.get("orig_id", 0),
            "text": fn.get("text", ""),
        })
    footnotes = {}
    for vk, items in fn_by_verse.items():
        items.sort(key=lambda x: x["id"])
        annotated = verses.get(vk, {}).get("translation_annotated_th", "")
        footnotes[vk] = {
            "annotated": annotated,
            "footnotes": items,
        }

    with open(os.path.join(JSON_DIR, "quran_tafsir_mokhtasar.json"), "r", encoding="utf-8") as f:
        mokh_list = json.load(f)
    tafsir_mokhtasar = {row["verse_key"]: row.get("text", "") for row in mokh_list}

    with open(os.path.join(JSON_DIR, "quran_tafsir_tazkirul_th.json"), "r", encoding="utf-8") as f:
        taz_raw = json.load(f)
    tafsir_tazkirul: dict[str, dict[str, dict]] = {}
    for p in taz_raw.get("passages", []):
        sid = str(p["surah_id"])
        pid = str(p["id"])
        tafsir_tazkirul.setdefault(sid, {})[pid] = {
            "verse_range": p.get("verse_range", ""),
            "paragraphs": p.get("paragraphs", []),
        }

    with open(os.path.join(JSON_DIR, "quran_themes.json"), "r", encoding="utf-8") as f:
        themes_list = json.load(f)
    themes = {}
    for t in themes_list:
        key = f"{t['surah']}:{t['ayah_from']}-{t['ayah_to']}"
        themes[key] = {
            "surah": t["surah"],
            "ayah_from": t["ayah_from"],
            "ayah_to": t["ayah_to"],
            "title_th": t.get("title_th", ""),
            "theme_th": t.get("theme_th", ""),
        }

    return {
        "verses": verses,
        "words": words,
        "footnotes": footnotes,
        "tafsir_mokhtasar": tafsir_mokhtasar,
        "tafsir_tazkirul": tafsir_tazkirul,
        "themes": themes,
    }


def save_baseline(snapshot: dict) -> None:
    os.makedirs(OTA_DIR, exist_ok=True)
    raw = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(BASELINE_PATH, "wb", compresslevel=6) as f:
        f.write(raw)


def load_baseline() -> dict:
    if not os.path.exists(BASELINE_PATH):
        raise FileNotFoundError(
            f"Baseline snapshot not found at {BASELINE_PATH}. "
            "Run --init-baseline <version> first."
        )
    with gzip.open(BASELINE_PATH, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def compute_delta(old: dict, new: dict) -> dict:
    delta_verses = {}
    for vk, cur in new["verses"].items():
        prev = old["verses"].get(vk, {})
        diff = {}
        if cur.get("translation_th") != prev.get("translation_th"):
            diff["translation_th"] = cur["translation_th"]
        if cur.get("tafsir_th") != prev.get("tafsir_th"):
            diff["tafsir_th"] = cur["tafsir_th"]
        if diff:
            delta_verses[vk] = diff

    delta_words = {}
    for wk, cur_th in new["words"].items():
        if cur_th != old["words"].get(wk):
            delta_words[wk] = {"translation_th": cur_th}

    delta_footnotes = {}
    for vk, cur_fn in new["footnotes"].items():
        if cur_fn != old["footnotes"].get(vk):
            delta_footnotes[vk] = cur_fn

    delta_mokhtasar = {}
    for vk, cur_txt in new["tafsir_mokhtasar"].items():
        if cur_txt != old["tafsir_mokhtasar"].get(vk):
            delta_mokhtasar[vk] = cur_txt

    delta_tazkirul = {}
    for sid, passages in new["tafsir_tazkirul"].items():
        old_passages = old["tafsir_tazkirul"].get(sid, {})
        for pid, cur_p in passages.items():
            if cur_p != old_passages.get(pid):
                delta_tazkirul.setdefault(sid, {})[pid] = cur_p

    delta_themes = {}
    for tk, cur_t in new["themes"].items():
        if cur_t != old["themes"].get(tk):
            delta_themes[tk] = cur_t

    return {
        "verses": delta_verses,
        "words": delta_words,
        "footnotes": delta_footnotes,
        "tafsir_mokhtasar": delta_mokhtasar,
        "tafsir_tazkirul": delta_tazkirul,
        "themes": delta_themes,
    }


def total_changes(delta: dict) -> int:
    taz_count = sum(len(v) for v in delta["tafsir_tazkirul"].values())
    return (
        len(delta["verses"])
        + len(delta["words"])
        + len(delta["footnotes"])
        + len(delta["tafsir_mokhtasar"])
        + taz_count
        + len(delta["themes"])
    )


def init_baseline(version: int) -> None:
    os.makedirs(PATCHES_DIR, exist_ok=True)
    snapshot = load_current_snapshot()
    save_baseline(snapshot)

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "base_version": version,
        "latest_version": version,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "patches": [],
    }
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"✓ Initialized OTA baseline at content version {version}")
    print(f"  Manifest : {MANIFEST_PATH}")
    print(f"  Baseline : {BASELINE_PATH} ({os.path.getsize(BASELINE_PATH) / 1024:.1f} KB)")


def generate_patch(summary: str, dry_run: bool = False) -> None:
    if not os.path.exists(MANIFEST_PATH):
        raise FileNotFoundError(
            f"Manifest not found at {MANIFEST_PATH}. Run --init-baseline <version> first."
        )
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    old_snap = load_baseline()
    new_snap = load_current_snapshot()
    delta = compute_delta(old_snap, new_snap)
    n_changes = total_changes(delta)

    taz_count = sum(len(v) for v in delta["tafsir_tazkirul"].values())
    print("Delta summary:")
    print(f"  verses           : {len(delta['verses'])}")
    print(f"  words (WBW)      : {len(delta['words'])}")
    print(f"  footnotes        : {len(delta['footnotes'])}")
    print(f"  tafsir_mokhtasar : {len(delta['tafsir_mokhtasar'])}")
    print(f"  tafsir_tazkirul  : {taz_count}")
    print(f"  themes           : {len(delta['themes'])}")

    if n_changes == 0:
        print("No content changes detected since baseline. Nothing to emit.")
        return

    next_version = int(manifest["latest_version"]) + 1
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    patch_payload = {
        "schema_version": SCHEMA_VERSION,
        "version": next_version,
        "created_at": now_iso,
        "summary": summary,
        **{k: v for k, v in delta.items() if v},
    }
    patch_bytes = json.dumps(patch_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sha256 = hashlib.sha256(patch_bytes).hexdigest()
    gz_size = len(gzip.compress(patch_bytes, compresslevel=9))

    print(
        f"\nPatch v{next_version}: {len(patch_bytes) / 1024:.2f} KB raw "
        f"(~{gz_size / 1024:.2f} KB gzipped in transit), sha256={sha256[:16]}..."
    )

    if dry_run:
        print("[DRY RUN] No files written.")
        return

    os.makedirs(PATCHES_DIR, exist_ok=True)
    patch_rel_path = f"ota/patches/patch_{next_version}.json"
    patch_abs_path = os.path.join(REPO_DIR, patch_rel_path)
    with open(patch_abs_path, "wb") as f:
        f.write(patch_bytes)

    manifest["latest_version"] = next_version
    manifest["updated_at"] = now_iso
    manifest.setdefault("patches", []).append({
        "version": next_version,
        "path": patch_rel_path,
        "sha256": sha256,
        "size_bytes": len(patch_bytes),
        "summary": summary,
        "created_at": now_iso,
    })

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    save_baseline(new_snap)
    print(f"✓ Wrote {patch_abs_path}")
    print(f"✓ Updated {MANIFEST_PATH} (latest_version = {next_version})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Thai Quran R2 OTA Delta Patch Generator")
    parser.add_argument(
        "--init-baseline",
        type=int,
        metavar="VERSION",
        help="Initialize OTA baseline & manifest at bundled content version (e.g. 52)",
    )
    parser.add_argument(
        "--generate-patch",
        action="store_true",
        help="Diff current master JSONs against baseline and emit next delta patch",
    )
    parser.add_argument(
        "--summary",
        type=str,
        default="Content corrections & refinements",
        help="Human-readable summary for the patch entry in manifest.json",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview delta counts and patch size without writing files",
    )

    args = parser.parse_args()
    if args.init_baseline is not None:
        init_baseline(args.init_baseline)
    elif args.generate_patch:
        generate_patch(summary=args.summary, dry_run=args.dry_run)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
