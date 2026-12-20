# Thai Quran R2 OTA Delta Patches

Zero-Supabase over-the-air content patching for `thai-quran-app`, served via Cloudflare R2 (`https://thai-quran-assets.doxman13.workers.dev/ota/`).

## How It Works
- **App baseline:** `thai-quran-app` ships with bundled offline assets stamped at `bundledContentVersion = 52` (matching `OfflineQuranDatabaseService._targetDbVersion = 52`).
- **Tiny delta patches:** Future typo/translation/tafsir/WBW/footnote fixes are emitted as `ota/patches/patch_<N>.json` (typically **2–30 KB**), verified via SHA-256, and applied atomically to local `quran_offline.db` + lightweight JSON overrides.
- **Zero Supabase load:** No Postgres queries and zero Supabase Storage egress.

## Publishing a Future Typo Fix (No App Store Review Needed)

1. Apply your fixes across synced repos and rebuild canonical master data:
   ```bash
   cd /Users/admin/Documents/gits/thai-quran-master-data
   python3 scripts/build_master_datasets.py
   python3 scripts/verify_master_datasets.py
   ```
2. Generate the delta patch (preview first with `--dry-run` if desired):
   ```bash
   python3 scripts/build_ota_patch.py --generate-patch --summary "Fix Surah X typos"
   ```
3. Upload the new patch and updated `manifest.json` to your Cloudflare R2 bucket (replace `<BUCKET_NAME>` with your R2 bucket backing `thai-quran-assets.doxman13.workers.dev`):
   ```bash
   # Upload immutable patch file (long cache)
   npx wrangler r2 object put <BUCKET_NAME>/ota/patches/patch_53.json \
     --file ota/patches/patch_53.json \
     --content-type application/json \
     --cache-control "public, max-age=31536000, immutable" \
     --remote

   # Upload manifest (short cache so apps discover updates quickly)
   npx wrangler r2 object put <BUCKET_NAME>/ota/manifest.json \
     --file ota/manifest.json \
     --content-type application/json \
     --cache-control "public, max-age=300" \
     --remote
   ```
4. Commit and push `thai-quran-master-data` to `main`.

## Resetting Baseline on a New Store Release
When you ship a future App Store / Play Store build with fresh bundled assets (e.g. `_targetDbVersion = 60`):
```bash
python3 scripts/build_ota_patch.py --init-baseline 60
```
Then upload the new `ota/manifest.json` to R2.
