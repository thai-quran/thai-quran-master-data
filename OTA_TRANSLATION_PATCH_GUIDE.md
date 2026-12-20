# OTA Translation & Content Patch Guide (No App Store Rebuild!)

> [!IMPORTANT]
> ## 🚨 STOP — DO NOT REBUILD THE MOBILE APP FOR TEXT/TYPO FIXES
> Starting from **`thai-quran-app` v1.0.9+32** (content baseline **`v52`**), all Thai Quran content updates ship **over-the-air (OTA)** via **Cloudflare R2 delta patches** (`~2–30 KB` each).
>
> For translation, tafsir, WBW, footnote, or theme fixes:
> - **DO NOT** bump `pubspec.yaml` version/build number
> - **DO NOT** bump `OfflineQuranDatabaseService._targetDbVersion`
> - **DO NOT** run `flutter build ipa` / `flutter build appbundle` or submit to App Store / Play Store
> - **DO NOT** upload content files or version rows to **Supabase** (zero Supabase egress!)

---

## 1. What OTA Delta Patches Cover Automatically

A single `ota/patches/patch_<N>.json` file patches **all 6 content surfaces** in `thai-quran-app` silently in the background (once every 24h) or immediately via **Settings → Check for Updates** — with **zero app restart needed**:

| Dataset | Local Storage Updated in App | Immediate Mid-Session Effect? |
| :--- | :--- | :--- |
| Main Translation (`thai_v3`) | `quran_offline.db` (`verses`) + `ota_overrides.json` + `QuranRepository` RAM hook | Yes |
| Word-by-Word (WBW) | `quran_offline.db` (`words`) | Yes |
| Footnotes (Thai) | `ota_overrides.json` + `FootnoteService.reloadThaiFootnotes()` | Yes |
| Tafsir Al-Mukhtasar | `quran_offline.db` (`verses.tafsir_th`) + `ota_overrides.json` + `QuranRepository` RAM hook | Yes |
| Tafsir Tazkirul Quran | `ota_overrides.json` + `TazkirulTafsirService.clearCache()` | Yes |
| Ayah Themes | `quran_offline.db` (`qul_ayah_themes`) + `ota_overrides.json` | Yes |

* **CDN Origin:** `https://thai-quran-assets.doxman13.workers.dev`
* **Cloudflare R2 Bucket:** `thai-quran-assets`
* **Live Manifest URL:** `https://thai-quran-assets.doxman13.workers.dev/ota/manifest.json`
* **App Client Code:** `thai-quran-app/lib/services/remote_content_service.dart`

---

## 2. Editorial Triage Policy (Before Editing Anything)

Always verify user feedback against the actual JSON text first:
- **✅ Fix:** Objective typos (e.g. `ปิติ` → `ปีติ`, `กฎสภาวะการณ์` → `กฎสภาวการณ์`), missing OCR spaces, clearly unnatural phrasing approved by the owner, and consistent Arabic kunyah/patronymic spelling (`อะบู...`, `อิบนุ...`, while preserving grammatically required Quranic genitives such as `มือทั้งสองของอะบีละฮับ` in `111:1` and `อิบนุ อะบีฏอลิบ`).
- **❌ Skip:** Reader misreads (verify full sentence context first!) and subjective stylistic rewrites of published scholarly translations (King Fahd Complex / QuranEnc Al-Mukhtasar), unless explicitly approved by the owner.

---

## 3. Exact Step-by-Step Workflow for the Next Patch (`v52 → v53 → ...`)

### Step 1 — Apply the fix to canonical sources & web
Update the affected text synchronously across the source repositories read by `build_master_datasets.py` (ignore `hifz-quran-app` unless explicitly asked):
- **Main translation (`thai_v3`):**
  - `thai_quran_translation_v4/deliverables/01_thai_quran_translation_v4_master.json`
  - `thai_quran_translation_v4/deliverables/02_thai_quran_translation_v4_annotated.json`
  - `thai_quran_translation_v4/deliverables/03_thai_quran_translation_v4_master.csv`
  - `thai-quran-web/src/data/thai_v3.json`
  - `wbw-translation-en-th/Quran-data/thai_v3.json`
  - `thai-quran-app/assets/thai_v3.json` + `thai-quran-app/assets/quran_offline.db` *(kept in sync for future store builds, NOT rebuilt right now)*
- **Footnotes:**
  - `thai-quran-web/src/data/thai_footnotes.json` *(source for master builder)*
  - `wbw-translation-en-th/thai_footnotes.json`
  - `thai-quran-app/assets/footnotes/thai_footnotes.json`
- **WBW:**
  - `wbw-translation-en-th/quran_wbw_th_en_MASTER.json` *(source for master builder)*
  - `thai-quran-web/public/data/wbw/<surah>.json`
  - `thai-quran-app/assets/quran_offline.db` (`words` table) + `wbw_thai_gloss_map.json`
- **Tafsir Al-Mukhtasar:**
  - `thai-quran-app/assets/tafsir_thai_mokhtasar.json` *(source for master builder)* + `quran_offline.db` (`verses.tafsir_th`)
  - `thai-quran-web/src/data/tafsirThaiMokhtasar.ts`
- **Tafsir Tazkirul Quran (`817`):**
  - `quran-foundation-tafsirs-en/deliverables/tafsir_tazkirul_817_th.json` *(source for master builder)*
  - `thai-quran-web/public/data/tafsir/tazkirul/<surah>.json`
  - `thai-quran-app/assets/tafsir/tazkirul/<surah>.json`
- **Themes:**
  - `thai-quran-web/src/data/qul_ayah_themes.json` *(source for master builder)*
  - `thai-quran-app/assets/qul_ayah_themes.json` + `quran_offline.db` (`qul_ayah_themes` table)

### Step 2 — Rebuild & verify `thai-quran-master-data`
```bash
cd /Users/admin/Documents/gits/thai-quran-master-data
python3 scripts/build_master_datasets.py
python3 scripts/verify_master_datasets.py
```

### Step 3 — Generate the tiny OTA delta patch
Preview the diff counts and patch size first:
```bash
python3 scripts/build_ota_patch.py --generate-patch --dry-run
```
If the diff counts match your intended edits, emit the patch (`patch_<N>.json`) and update `ota/manifest.json`:
```bash
python3 scripts/build_ota_patch.py --generate-patch --summary "Fix Surah X typos"
```
> [!NOTE]
> `build_ota_patch.py` diffs against `ota/.baseline_snapshot.json.gz` (gitignored locally).
> If you are running on a fresh machine where `ota/.baseline_snapshot.json.gz` does not exist yet:
> 1. Checkout the previous commit of `thai-quran-master-data` (matching `latest_version` in `ota/manifest.json`) and run `python3 scripts/build_ota_patch.py --init-baseline <latest_version>` (restore `ota/manifest.json` afterward so existing `patches` history is preserved).
> 2. Return to the newly built `json/` and run `--generate-patch`.

### Step 4 — Upload ONLY the new patch + manifest to Cloudflare R2
Replace `<N>` with the new version number printed by `build_ota_patch.py` (e.g. `53`):
```bash
cd /Users/admin/Documents/gits/thai-quran-master-data

# 1. Upload immutable patch file (1-year cache)
npx wrangler r2 object put thai-quran-assets/ota/patches/patch_<N>.json \
  --file ota/patches/patch_<N>.json \
  --content-type application/json \
  --cache-control "public, max-age=31536000, immutable" \
  --remote

# 2. Upload manifest last (5-minute cache so apps never see a missing patch)
npx wrangler r2 object put thai-quran-assets/ota/manifest.json \
  --file ota/manifest.json \
  --content-type application/json \
  --cache-control "public, max-age=300" \
  --remote
```

### Step 5 — Verify live on Cloudflare R2
```bash
curl -s https://thai-quran-assets.doxman13.workers.dev/ota/manifest.json
```
Confirm `latest_version` is `<N>` and the patch URL returns HTTP `200`.

### Step 6 — Commit & push `thai-quran-master-data` + deploy web
```bash
cd /Users/admin/Documents/gits/thai-quran-master-data
git add csv/ json/ sqlite/ ota/
git commit -m "fix(data): OTA patch v<N> — <short summary>"
git push origin main
```
Then deploy `thai-quran-web` as normal. Mobile app users on `1.0.9+32` will automatically pick up `patch_<N>.json` with **zero app store update**!

---

## 4. When You *Do* Ship a Future Feature Store Release (Resetting Baseline)

Only when shipping an actual new App Store / Play Store build (e.g. `1.1.0+33` for new UI/features):
1. Set `OfflineQuranDatabaseService._targetDbVersion = <NEW_VER>` (e.g. `latest_version` from `ota/manifest.json`, or `latest_version + 1`).
2. Set `RemoteContentService.bundledContentVersion = <NEW_VER>` and `RemoteContentService.appBuildCode = <NEW_BUILD_CODE>` (matching `pubspec.yaml` `+<BUILD>`).
3. Keep existing `patches` in `ota/manifest.json` so older app installs (`1.0.9+32`) can still receive patches smoothly — or only reset with `--init-baseline <NEW_VER>` once older builds are retired.
