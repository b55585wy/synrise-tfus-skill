---
name: synrise-tfus
description: >-
  通过 Synrise tFUS 工作台查项目三或其他超声仿真研发任务、训练和 GPU 进度、历史版本、DeepTFUS 模型适用范围、三维声场、双网格、异常复核与同事交接。收到任务书需核实现有结果、查实验编号或打开研发网页时使用。
  Also use for Synrise workbench simulation, CT/DICOM, MRI to sCT, phased arrays, hydrophone calibration, bioheat, multimodal training and analysis, model and dataset validation, leaderboard submissions, MLflow and exports.
---

# Synrise tFUS 研发与仿真

## 每次调用的第一步

每次用户调用本 Skill 开始一项任务时，先以本文件所在目录为基准运行一次 `python -I -B scripts/update_skill.py --apply`（macOS/Linux 可用 python3）。使用绝对脚本路径，不改变用户的工作目录。用户明确要求离线或不更新时跳过。单次任务中的后续命令不重复检查。

- 若返回 `updated`，重新读取本目录的 SKILL.md 并使用更新后的脚本继续原任务。本次不再检查更新。
- `offline`、`rejected`、`disabled`、`checkout` 或 `read_only` 时保留当前版本。离线时不要声称已经是最新版。遇到 `modified` 时保留本地改动并提示，勿强制覆盖。
- `busy` 时等另一个更新结束再核对。遇到 `verify_install` 时停止使用可能不完整的安装，请求从正式发布恢复。不向更新服务发送工作台凭据或任务内容。

## 先判断用户要复核已有工作，还是发起新任务

问“现在跑到哪了”“模型能换吗”“打开这个声场”“把视图交给同事”，直接执行下面的复核流程。收到计划书时先提取项目、实验编号、对照、验收条件、交付物及盲评限制，区分计划和已有证据。仅凭任务书不提交训练、仿真或数据。用户只要求解读文档时无需联网。

以下命令以本 Skill 同目录的 `scripts/synrise_tfus_cli.py` 为准。用 Python 逐参数运行，文中的 `synrise-tfus` 是它的快捷方式。先用 `--version` 确认调用了当前安装版本。旧快捷方式缺少 `research` 时直接使用本 Skill 内的脚本。

### 查进度、找证据、复开视图

先运行 `synrise-tfus research check`。它只核对已配置的本机复核客户端，成功也不能据此声称服务器在线。返回 `not_connected` 就说明尚未接入。返回 `unverified` 则停止使用该入口，说明客户端或配置需要核对。不要搜索任意磁盘、猜登录方式、用个人链接或把能力缺失当作零任务。查看 [接入说明](README.md)。

| 用户的问题 | 接入后自动执行 | 回答要点 |
|---|---|---|
| 现在有哪些任务在跑 | `synrise-tfus research progress --both --json` | 分列本机、服务器。逐项目给出完成数和总数、运行数、未见启动、失败或未知、时间和下一项验收。区分训练完成、评分完成和归档。 |
| GPU 是我的吗 | `synrise-tfus research gpu --both --json` | 按机器和卡区分本人、其他账号、归属未知。只报告授权信息，CPU 训练另查。 |
| 这个实验在平台上吗 | `synrise-tfus research workspace "查询词" --kind tasks --json` | 以实际任务编号替换查询词。查模型或数据用 `--kind models` 或 `--kind datasets`。核对 `issues`、`complete`、`next_offset`。 |
| 打开研发网页 | `synrise-tfus research open --project` | 打开受权的个人页面，保留启动会话。不要把会话地址发给别人。 |
| 新模型能替代旧模型吗 | `synrise-tfus research studies --json`，再按下节核对 | 说明哪里改善、哪里退步、哪里证据不足，以及对应版本和范围。 |
| 复开同事给的视图 | `synrise-tfus research verify "view.json" --current --json` | 先核对当前归档。通过后用 `synrise-tfus research open --handoff "view.json"`。 |

- 退出码 2 也要解析可用 JSON。保留 `partial`、`missing`、`unconnected` 和来源时间。只说已接入范围。查不到某项时区分未接入、无权、暂时不可用和已核对但未见运行。不要用过往数字填空。
- 只查本机归档用 `synrise-tfus research --local studies --json` 等，读取 `data`，标明本机来源。仅查服务器用 `synrise-tfus research progress --activity --json`。每次问最新情况都重新查询。
- 核对研究、版本、快照和编号。同名结果保留分组。同一训练多个随机种子不增加独立受试者数。盲评只使用获准的输入，禁止提前读取标签或参考结果。

### 证据怎样交给下一位同事

1. 从 `studies` 返回的对照关系选择研究和模型。运行 `synrise-tfus research compare --study STUDY --baseline BASE --candidate NEW --group all --json`。存在重复评分时，再查 `synrise-tfus research repeats --study STUDY --json`。用已核对的实际编号替换占位符。
2. 按已见或新头模、方向、频率和历史摆位分别说明证据。保留计量单位、分母、差值方向和已有的不确定性。单独报告全场误差、预测峰到仿真峰的距离、仿真峰到目标的距离。不能从单个平均值推断全面替换，也不能把数值仿真说成实测。没有共同标识和坐标定义的研究分开报告。
3. 交接声场前先查 `synrise-tfus research status --json` 和对应编号。优先用页面的“保存视图”。要交接两场主峰所在的 XZ 切面，可用 `synrise-tfus research handoff --job PRIMARY --against REFERENCE --peak --plane xz --out "view.json"`。按用户实际选择保留取点、视角、参考场与筛选，新建文件，不覆盖旧清单。
4. 核对新文件后交回路径及独立复开方法。不加 `--current` 仅核文件。当前归档核验失败时说明差异，停止复开。不要自动外发或把自动检查记为同事已试用。

## 原有 HTTPS 工作台

以下流程适用于工作台登录、平台托管作业、已授权的新计算和导出。查询研发复核记录不需要先调用 HTTPS 登录。提交、发布、上传、签核及设备相关操作按用户明确授权的范围执行。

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

### 6. Validate Local Datasets & Model Code Packages (Upload + Eval Spec Check)
Before submitting any local dataset pack (`.npz` / `.zip` / folder) or model code/weights bundle (`infer.py` + checkpoints + `submission.json` + `requirements.txt`), always validate it in dry-run mode first:
```bash
# Validate local physics training dataset (schema, solver, NaN, split leakage, commercial license gate)
python <cli> validate-dataset --path ./my_dataset_pack.npz --json
python <cli> validate-dataset --list

# Validate local model code/weights folder or .zip (local AST/JSON check + server strict tfus-io-v2 eval spec)
python <cli> validate-model --path ./my_model_code_dir --json
python <cli> validate-model --path ./my_model_bundle.zip --json

# Download official compliant skeleton template
python <cli> download-template --out ./tfus-model-submission-template.zip

# Upload your OWN local multimodal dataset + model code/weights to run & auto-evaluate on server GPU (v3.4)
python <cli> run-custom start \
  --dataset ./my_multimodal_dataset_dir \
  --model ./my_model_code_dir \
  --wait \
  --out-dir ./custom_run_out \
  --json
python <cli> run-custom list
```
Only add `--commit` after validation passes AND the user explicitly confirms publishing/ingesting.

### 6b. Pack Raw Predictions to FP16 `.npz` & Submit to Leaderboard (MLflow Lineage)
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

### 9. Multimodal GPU Model Training & Non-Acoustic Signal Alignment (v3.3)
Launch and monitor managed PyTorch GPU multimodal training jobs (commercial license isolation strictly enforced):
```bash
python <cli> train catalog
python <cli> train start --blueprint multimodal_acoustic_fusion --epochs 8 --wait --json
# Blueprints: mri_to_sct_3d | multimodal_acoustic_fusion | neuromod_response_mlp
python <cli> train list
python <cli> train status --job-id <mmt-...>
```
Analyze non-acoustic multimodal signals aligned against tFUS acoustic/thermal dose and save scientific plots:
```bash
python <cli> signal-analyze --modality eeg --csv ./eeg_pre_post.csv --acoustic-mpa 0.62 --out-dir ./sig_out
python <cli> signal-analyze --modality fmri --fmri-peak-mm "-14.2,-18.5,4.1" --sim-focus-mm "-13.5,-19.2,4.8" --out-dir ./sig_out
python <cli> signal-analyze --modality thermal_ir --csv ./ir_temp.csv --sim-dt-c 0.42 --out-dir ./sig_out
python <cli> signal-analyze --modality ct_mri --json
```

### 10. Full Workbench UI Parity Commands (MRI→sCT, Screening, Bioheat, Navigation, Compiler, MLflow)
```bash
python <cli> mri-sct status
python <cli> mri-sct run --mr-file ./t1.nii.gz --out-dir ./sct_out --json
python <cli> screen-window --case-id <id> --out-html ./window_report.html --json
python <cli> cohort-screen --max-cases 12 --out-dir ./cohort_out --json
python <cli> bioheat --freq-khz 500 --duty-cycle 0.05 --optimize-fda --json
python <cli> nav-export --plan-id <plan_id> --vendor slicer --out ./nav_slicer.json
python <cli> dataset-compiler sources
python <cli> mlflow status
python <cli> cross-solver --out-dir ./vv_out
python <cli> audit-log --out ./clinical_audit.csv
```

### 11. Export IEC 62304 / YY/T 0664 SaMD DHF Bundle
```bash
python <cli> samd-export --out ./synrise_samd_dhf.zip --json
```
Automatically downloads the ZIP bundle and verifies every enclosed file's SHA-256 against `MANIFEST_SHA256.json`.

## Hard Safety & Compliance Guardrails

- **Commercial License Isolation**: Never mix non-commercial datasets (e.g., SynthRAD2023 / `CC-BY-NC`) into commercial training packs or production model submissions; the server enforces `403 COMMERCIAL_LICENSE_BLOCKED`, and you must warn the user proactively.
- **No Unconfirmed Production Mutations**: Always dry-run `submit-model` (without `--commit`) first, and always ask before executing `casebooks signoff` or publishing to the production leaderboard.
- **Clinical Disclaimer**: Present FDA/ITRUSST safety metrics (MI, Ispta, ΔT skull/brain) clearly, and remind users that outputs are for R&D / pre-clinical planning verification unless clinically signed off.
