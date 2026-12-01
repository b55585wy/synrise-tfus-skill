---
name: synrise-tfus
description: >
  Operate the Synrise tFUS Clinical & Simulation Workbench (v3.0+) via its lightweight HTTPS CLI.
  Use when the user asks to run transcranial focused ultrasound (tFUS) acoustic simulation,
  de-identify and ingest hospital skull CT DICOM archives, optimize 64/128/256-element phased-array
  transducer phases/delays to suppress skull hotspots, run live 3D k-Wave CUDA physics verification,
  check platform health/CI/benchmarks/leaderboards, pack and submit FP16 .npz model predictions with
  MLflow lineage, sign off clinical casebooks, or export IEC 62304 / YY/T 0664 SaMD DHF bundles.
---

# Synrise tFUS Workbench Skill (`synrise-tfus`)

Use this skill to control Synrise's remote GPU tFUS Workbench (`https://tfus.synrise-tech.com` by default) from any developer laptop via natural language — **no local GPU or SSH access required**.

## CLI Entrypoint

Locate the bundled single-file Python 3.9+ CLI next to this `SKILL.md`:

- **Windows (PowerShell)**: `python "$env:USERPROFILE\.agents\skills\synrise-tfus\scripts\synrise_tfus_cli.py" ...`
- **macOS / Linux**: `python3 ~/.agents/skills/synrise-tfus/scripts/synrise_tfus_cli.py ...`
- If the user installed the PATH shim (`synrise-tfus`), you can invoke `synrise-tfus ...` directly.
- Always prefer `--json` when you need to inspect or chain fields (`intake_id`, `casebook_id`, `job_id`, `verify_id`) across multiple steps.

## Authentication & Network Rules

1. **Never hardcode or print passwords/tokens** in commands, logs, or files.
2. First check if a valid session already exists:
   ```bash
   python <cli> whoami --json
   ```
3. If `401 Unauthorized`:
   - Prefer environment variables (`SYNRISE_TFUS_USER` + `SYNRISE_TFUS_PASS`, or `SYNRISE_TFUS_TOKEN` for Personal API Tokens), OR ask the user to run `python <cli> login` interactively once (session cookie + `X-TFUS-CSRF` token are persisted under `~/.synrise-tfus/`).
4. **Corporate VPN / Local Proxy Tip**: If requests fail with proxy/TLS errors while connected to internal VPN or TUN proxy (e.g., Clash/Meta), add `--no-proxy` (or set `SYNRISE_TFUS_NO_PROXY=1`).

## Natural-Language Workflow Recipes

### 1. Check Platform Health, CI Gate & v3.0 Physics Benchmarks
```bash
python <cli> status --json
python <cli> leaderboard --cohort babelbrain-local
```
Reports `/api/health`, `35/35` CI gate status, and the 22-case v3.0 Physics-Exact `k-Wave CUDA v1.3` benchmark (blind 650 kHz & external 3-center).

### 2. Hospital CT DICOM De-Identification & Acoustic Window Intake
When the user provides a hospital CT DICOM `.zip` (or asks for a sample test):
```bash
python <cli> dicom-ingest --zip /path/to/hospital_ct.zip --json
# Or built-in synthetic test DICOM:
python <cli> dicom-ingest --sample --json
```
Capture `intake_id` (format `dcm-...`) and report the PHI tags stripped and skull CT summary.

### 3. End-to-End Clinical Planning (Fast Surrogate, 128-Ch Phased Array, or v3.0 Physics-Exact)
```bash
python <cli> plan \
  --dicom-id <dcm-...> \
  --target vim_thalamus \
  --freq-khz 500 \
  --alias "Case-01" \
  --phased-array \
  --physics-exact \
  --out-dir ./tfus_plan_out \
  --json
```
- Omit `--dicom-id` to run on the default reference skull CT (or pass `--case-id`).
- Add `--phased-array` to include 128-element Diff-CBS skull hotspot suppression and automatically download `phased_array_drive_<job_id>.csv`.
- Add `--physics-exact` to trigger live 3D `k-Wave CUDA v1.3` verification (~4–15s on server GPU) and save `kwave_verify_<verify_id>.png`.
- `--out-dir` also saves the printable hospital report `dossier_<casebook_id>.html`.

### 4. Standalone 64 / 128 / 256-Element Phased-Array Optimization
When an engineer asks to suppress skull hotspots or run dual-target steering and export hardware channel phases/delays:
```bash
python <cli> phased-array \
  --n-elements 128 \
  --freq-khz 500 \
  --skull-weight 0.85 \
  --out-dir ./pa_out \
  --json
```
Add `--dual-target` for simultaneous dual-target focusing. Outputs `*_drive_table.csv` (hardware phase/delay/amplitude per channel with SHA-256 header), `*_transducer_lps_v1.json`, and `*_comparison.png`.

### 5. Standalone Live 3D k-Wave CUDA Verification
```bash
python <cli> kwave-verify --freq-khz 500 --dicom-id <dcm-...> --out-dir ./kwave_out --json
```

### 6. Model Evaluation & Leaderboard Submission (FP16 `.npz` + MLflow Lineage)
When an algorithm engineer wants to evaluate a newly trained model on the Workbench:
1. **Always run `/inspect` dry-run first** (omit `--commit`):
   ```bash
   python <cli> submit-model \
     --dir ./my_predictions \
     --cohort babelbrain-local \
     --name "ResUNet3D-v3" \
     --author "<engineer>" \
     --paradigm dl_pure \
     --mlflow-run-id "<optional-32-hex>" \
     --json
   ```
2. Verify `strict_ready == true`, zero NaN/Inf, and reasonable compression ratio.
3. Only pass `--commit` after the user explicitly confirms publishing to the shared leaderboard.

### 7. Patient Casebooks & Dual-Role Sign-Off
```bash
python <cli> casebooks list --limit 10
python <cli> casebooks dossier --casebook-id <cb-...> --out ./dossier.html
python <cli> casebooks signoff --casebook-id <cb-...> --role physicist --status SIGNED_OFF --notes "Verified k-Wave focus & thermal margin"
```
Never execute `signoff` without explicit user confirmation (it writes to the clinical audit ledger).

### 8. Hardware 128-Ch Protocol Export & Water-Tank Hydrophone Closed-Loop Calibration (v3.2)
Export phased-array phases/delays to physical hardware controllers (Synrise 128-ch FPGA register table with CRC-16, Verasonics Vantage TX JSON + MATLAB snippet, or Sonic Concepts TPO):
```bash
python <cli> hardware-export --job-id <dcbs-...> --vendor synrise_fpga --out ./fpga_regs.csv
python <cli> hardware-export --job-id <dcbs-...> --vendor verasonics --out ./verasonics_tx.json
```
Close the water-tank hydrophone measurement loop (analytical 3D steering phase compensation + FDA-clamped amplitude gain back-fill + printable bench certificate):
```bash
python <cli> hydrophone-calibrate \
  --job-id <dcbs-...> \
  --scan-csv ./water_tank_scan.csv \
  --target-mpa 0.65 \
  --water-temp-c 22.0 \
  --out-dir ./calibrated_hw \
  --json
```

### 9. Export IEC 62304 / YY/T 0664 SaMD DHF Bundle
```bash
python <cli> samd-export --out ./synrise_samd_dhf.zip --json
```
Automatically downloads the ZIP bundle and verifies every enclosed file's SHA-256 against `MANIFEST_SHA256.json`.

## Hard Safety & Compliance Guardrails

- **Commercial License Isolation**: Never mix non-commercial datasets (e.g., SynthRAD2023 / `CC-BY-NC`) into commercial training packs or production model submissions; the server enforces `403 COMMERCIAL_LICENSE_BLOCKED`, and you must warn the user proactively.
- **No Unconfirmed Production Mutations**: Always dry-run `submit-model` (without `--commit`) first, and always ask before executing `casebooks signoff` or publishing to the production leaderboard.
- **Clinical Disclaimer**: Present FDA/ITRUSST safety metrics (MI, Ispta, ΔT skull/brain) clearly, and remind users that outputs are for R&D / pre-clinical planning verification unless clinically signed off.
