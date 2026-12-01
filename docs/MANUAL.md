# Synrise tFUS Agent Skill（`synrise-tfus` v3.1）使用说明书与实战场景手册

> **版本**：v3.1.0｜**适用平台**：Windows / macOS / Linux｜**兼容 AI 客户端**：Antigravity、Codex、Claude Code、Cursor  
> **服务端依赖**：Synrise tFUS Workbench v3.0+（默认 `https://tfus.synrise-tech.com`）  
> **本地环境要求**：Python 3.9+（零重依赖；仅模型提交 `submit-model` 需 `numpy`），**无需本地 GPU，无需服务器 SSH 权限**。

---

## 一、这份 Skill 是什么？给谁用？

### 1. 一句话定位
`synrise-tfus` 是一套面向**公司内部研发与技术支持团队**的轻量 CLI + 通用 Agent Skill 工具包。装好之后，团队成员在自己的普通办公电脑上，只需用**自然语言**对 AI 助手说话，就能安全调用公司服务器集群的 4× RTX PRO 5000 GPU 完成声学仿真、医院 CT 脱敏、相控阵优化、3D k-Wave 物理精算、模型评测提交和合规包导出，并自动把结果文件拉回本地。

### 2. 调用链路（无需 SSH、全程走现有鉴权与审计）

```
[你的办公电脑]                                     [公司 GPU 服务器集群]
Antigravity / Codex / Claude Code / Cursor         Synrise tFUS Workbench (HTTPS)
   │  自然语言需求                                    ├── /api/v1/accounts/login (Cookie + X-TFUS-CSRF)
   ▼                                                  ├── /api/v2/clinical/dicom/ingest (PHI 脱敏)
synrise-tfus Skill (SKILL.md)                         ├── /api/v2/clinical/v2/pipeline (H3 + 相控阵 + k-Wave)
   │  自动组装参数并调用                               ├── /api/v2/clinical/diff-cbs/* (128ch 驱动 CSV/JSON)
   ▼                                                  ├── /api/v2/models/submissions/* (FP16 预检/上榜)
synrise_tfus_cli.py (单文件 Python) ──── HTTPS ────▶  └── /api/v2/clinical/samd/dhf-bundle.zip (SaMD DHF)
   │                                                        └── 4× RTX PRO 5000 GPU + 服务端审计日志
   ▼
本地自动落盘：报告 .html / 驱动 .csv / 切片 .png / DHF .zip
```

### 3. 适用人群分工

| 角色 | 是否使用本 Skill | 日常主要用它做什么 |
| :--- | :---: | :--- |
| **AI / 算法工程师** | **主力使用** | 本地跑完新模型后，自动 FP16 压缩打包 → `/inspect` 格式与 NaN 预检 → 关联 MLflow Run ID → 对比排行榜 → 确认后一键上榜 |
| **声学物理 / 硬件工程师** | **主力使用** | 快速扫参测试 64 / 128 / 256 阵元单/双靶点相控阵优化，一键导出带 SHA-256 校验头的硬件驱动 `.csv` 和对比图 |
| **临床应用工程师（FAE）** | **主力使用** | 拿到合作医院 CT DICOM 压缩包，一句话完成脱敏入库、500/650 kHz 规划、3D k-Wave 精算，拉回可打印医院报告 `.html` |
| **注册 / 质量合规（RA / QA）** | **按需使用** | 定期一键拉取 IEC 62304 / YY/T 0664 SaMD DHF 合规归档包并自动核验包内全部文件 SHA-256；查询案例库签核状态 |
| **医院临床医生** | **不需要** | 直接用浏览器打开 Workbench 网页版（3D 颅骨交互、靶点选择、诊室浅色模式、医生/物理师双签核） |

---

## 二、安装与首次登录（3 分钟完成）

### 第 1 步：拉取仓库并运行一键安装脚本

- **Windows（PowerShell）**：
  ```powershell
  git clone https://github.com/b55585wy/synrise-tfus-skill.git
  cd synrise-tfus-skill
  .\install.ps1
  ```
- **macOS / Linux**：
  ```bash
  git clone https://github.com/b55585wy/synrise-tfus-skill.git
  cd synrise-tfus-skill
  chmod +x install.sh && ./install.sh
  ```

安装脚本会自动完成 3 件事：
1. 将 `SKILL.md` 和 `synrise_tfus_cli.py` 安装到 `~/.agents/skills/synrise-tfus`（Antigravity / Codex 通用目录）；
2. 同步安装到 `~/.claude/skills/synrise-tfus`（Claude Code 目录）；
3. 在 `~/.local/bin/` 生成 `synrise-tfus` 命令快捷入口（Windows 自动加入用户 PATH，新开一个终端窗口生效）。

### 第 2 步：验证安装

```bash
synrise-tfus --version
# 预期输出：synrise-tfus 3.1.0
```

### 第 3 步：交互登录一次（密码不落盘）

```bash
synrise-tfus login --server https://tfus.synrise-tech.com
```

按提示输入你的公司 Workbench 账号和密码即可。登录成功后：
- 本地仅在 `~/.synrise-tfus/` 保存会话 Cookie（`session.cookies`）和 `X-TFUS-CSRF` 令牌（`config.json`），**明文密码永远不会写入磁盘**；
- 后续在 AI 助手中对话时，AI 会直接复用这份登录态，直到会话过期或你执行 `synrise-tfus logout`。

> **网络提示**：如果公司电脑开启了 Clash / Meta 等代理软件导致内网域名 `tfus.synrise-tech.com` TLS 握手失败，先将 `tfus.synrise-tech.com` 加入代理直连规则，或在登录时加上 `--no-proxy`（会自动记入本地配置）：
> ```bash
> synrise-tfus login --server https://tfus.synrise-tech.com --no-proxy
> ```

---

## 三、六大核心实战使用场景

装好 Skill 后，**平时不用记命令**，直接在 Antigravity / Codex / Claude Code / Cursor 的对话框里像下面这样自然地提需求即可。

---

### 场景 1：算法工程师 —— 新模型压缩打包、安全预检与上榜

- **典型痛点**：三维声场预测 `.npy` 动辄几百 MB，直接上传容易超 512 MiB 限制；手写 `submission.json` 容易漏字段或把 NaN 传上去污染公共排行榜。
- **你怎么跟 AI 说**：
  > 「把我 `D:\exp\resunet3d_v4_preds` 里的 3D 预测结果，按 `babelbrain-local` 队列打包做一次预检，模型名叫 `ResUNet3D-v4`，作者填 `zhangsan`，关联 MLflow run `7f3c9a...`。**先不要正式上榜**，帮我检查有没有报错、压缩了多少倍。」
- **AI 背后自动执行**：
  ```bash
  synrise-tfus submit-model \
    --dir D:\exp\resunet3d_v4_preds \
    --cohort babelbrain-local \
    --name "ResUNet3D-v4" \
    --author zhangsan \
    --paradigm dl_pure \
    --mlflow-run-id 7f3c9a... \
    --json
  ```
- **你会收到什么回报**：
  - 本地自动将 `float32` 转为带峰值缩放因子的 **FP16 压缩 `.npz`**（通常缩小 4~150 倍）；
  - 服务端返回 `staging_id`、`strict_ready: true`、张量维度/最值统计；
  - 确认无误后，你再说一句「确认正式提交上榜」，AI 才会带上 `--commit` 写入排行榜。
- **护栏机制**：默认只做 `/inspect` 干跑预检，未经你明确确认绝不写入共享排行榜；若数据涉及非商许可（如 SynthRAD2023 `CC-BY-NC`），服务端会拦截并明确标注 `NC` 标签。

---

### 场景 2：声学 / 硬件工程师 —— 128 阵元相控阵热点抑制与硬件驱动 CSV 导出

- **典型痛点**：调换能器阵元数（64/128/256）、颅骨权重或单/双靶点聚焦时，每次都要去网页手工改参数、等算完再分别点下载 JSON、CSV 和截图。
- **你怎么跟 AI 说**：
  > 「帮我用 128 阵元、500 kHz、双靶点模式跑一次 GPU 相控阵优化，颅骨抑制权重设 0.85，把优化结果、硬件驱动 CSV 和对比图都保存到 `D:\work\pa_dual_500k`。」
- **AI 背后自动执行**：
  ```bash
  synrise-tfus phased-array \
    --n-elements 128 \
    --freq-khz 500 \
    --skull-weight 0.85 \
    --dual-target \
    --out-dir D:\work\pa_dual_500k \
    --json
  ```
- **实测耗时与本地产物（约 4.6 秒完成）**：
  - `dcbs-xxxxxxxxxx_drive_table.csv`：128 通道硬件驱动表（含 `channel_idx, z/y/x, phase_rad, phase_deg, amplitude_norm, delay_us` 及首行 SHA-256 校验码）
  - `dcbs-xxxxxxxxxx_transducer_lps_v1.json`：LPS 坐标系换能器完整定义
  - `dcbs-xxxxxxxxxx_comparison.png`：优化前后颅骨热点与靶点声压对比图
  - `dcbs-xxxxxxxxxx_summary.json`：完整指标（如实测：颅骨热点 **-67.1%**，靶点声压 **+107.5%**，焦颅比 FSR **3.04×**）

---

### 场景 3：临床应用工程师（FAE）—— 医院 CT DICOM 脱敏到 3D k-Wave 物理精算一条龙

- **典型痛点**：合作医院发来一个患者颅骨 CT DICOM 压缩包，需要「先脱敏 → 再规划靶点 → 再开 128 阵元相控阵 → 再跑 3D k-Wave 物理精算 → 最后导出医院报告和硬件 CSV」，网页上要跨 3 个页面点七八次。
- **你怎么跟 AI 说**：
  > 「把 `D:\hospital\case_20261201.zip` 上传做 PHI 脱敏，然后用脱敏后的 CT 对准 `vim_thalamus` 靶点、500 kHz 跑一套**带 128 阵元相控阵 + 3D k-Wave 物理精算**的完整方案，病例代号写 `HospitalA-01`，所有报告、CSV 和验证图放到 `D:\out\HospitalA-01`。」
- **AI 背后自动串联两步**：
  1. `synrise-tfus dicom-ingest --zip D:\hospital\case_20261201.zip --json` → 获取 `intake_id`（例如 `dcm-118905bdea`），核验已剥离 `PatientName / PatientID / InstitutionName` 等 PHI 标签；
  2. `synrise-tfus plan --dicom-id dcm-118905bdea --target vim_thalamus --freq-khz 500 --alias HospitalA-01 --phased-array --physics-exact --out-dir D:\out\HospitalA-01 --json`
- **实测耗时与本地产物（约 12 秒全流程完成）**：
  - `dossier_cb-xxxxxxxxxx.html`：可直接浏览器打开打印/转 PDF 的医院完整评估报告
  - `phased_array_drive_dcbs-xxxxxxxxxx.csv`：对应 128 阵元驱动参数表
  - `kwave_verify_kwv-xxxxxxxxxx.png`：服务器 3D `k-Wave CUDA v1.3` 实时独立物理验证切片图
  - `plan_result.json`：FDA/ITRUSST 安全指标（MI、Ispta、颅骨/脑组织温升 ΔT）与完整链路 ID

> 如果只是想先做功能演练、手头没有医院真 CT，可以直接对 AI 说：「用内置样本 DICOM 走一遍上面的全流程」，AI 会自动传 `--sample`。

---

### 场景 4：日常研发巡检与多模型摸底

- **典型痛点**：早上开会前或发版后，想快速确认线上服务健康度、35/35 自动化 CI 门禁、v3.0 650 kHz 与外中心 3 院基准数据以及排行榜最新状态。
- **你怎么跟 AI 说**：
  > 「帮我巡检一下 tFUS 工作台现在的状态、35/35 CI、v3.0 基准数据和所有已入库模型的排行榜。」
- **AI 背后执行**：`synrise-tfus status` + `synrise-tfus leaderboard`
- **真实输出示例**：
  ```text
  === Synrise tFUS Workbench Status (https://tfus.synrise-tech.com) ===
    Health    : ok
    CI Gate   : 35/35 PASS (suite=ci_regression_phase19)
    v3.0 Blind 650 kHz (n=8): Dice 0.3171 -> 0.8585 | Focus 3.29 mm | 14.79s vs FDTD 117.1s (7.9x)
    v3.0 Ext 3-Center (n=14): Dice 0.4239 -> 0.8004 | Focus 5.58 -> 3.39 mm | 4.19s vs FDTD 48.4s (11.6x)
  === Synrise Model Leaderboard (9 models) ===
    - TUSNet 2D ResUNet (compiled-2d 去泄漏 | tusnet-2d        | Dice=0.8660(pub) | foc=7.36mm  | gate=passed  | COMM
    - H3 · 解析自由场基线 + 3D 颅骨残差网络  | tfuscapes-3d     | Dice=0.6050      | foc=6.67mm  | gate=passed  | NC
    ...
  ```

---

### 场景 5：注册合规与质量归档（RA / QA）

- **典型痛点**：注册申报或内部质量审核时，需要导出 IEC 62304 / YY/T 0664 SaMD Design History File（DHF）证据包，并逐个校验包内文件的完整性，或查询病例双角色签核进度。
- **你怎么跟 AI 说**：
  > 「帮我把最新的 SaMD DHF 合规归档包下载到 `D:\qa\dhf_20261201.zip`，并帮我校验里面每个文件的 SHA-256 是否全部匹配；顺便列出最近 10 条患者档案的签核状态。」
- **AI 背后执行**：
  ```bash
  synrise-tfus samd-export --out D:\qa\dhf_20261201.zip
  synrise-tfus casebooks list --limit 10
  ```
- **你会收到什么回报**：
  - 压缩包内 6 份合规证据（验证汇总 HTML、每日 CI 回执 JSON、物理基准证据 JSON、商业数据溯源证书 JSON、审计追踪 CSV、`MANIFEST_SHA256.json`）；
  - 客户端自动对 5 份证据文件重算 SHA-256 并与 `MANIFEST_SHA256.json` 逐一比对，确认 **5/5 校验通过、0 篡改**。

---

### 场景 6：批量扫参脚本与 CI 自动化集成（无交互模式）

除了自然语言对话，`synrise-tfus` 本身也是一个标准的自动化 CLI。所有子命令都支持 `--json` 输出和环境变量鉴权，可直接嵌入 Python / PowerShell 脚本或定时任务：

```powershell
# PowerShell 批量扫描 250 / 500 / 650 kHz 相控阵性能示例
$env:SYNRISE_TFUS_SERVER = "https://tfus.synrise-tech.com"
$env:SYNRISE_TFUS_USER   = "<your_username>"
$env:SYNRISE_TFUS_PASS   = "<your_password>"   # 或使用 $env:SYNRISE_TFUS_TOKEN

foreach ($f in @(250, 500, 650)) {
    synrise-tfus phased-array --n-elements 128 --freq-khz $f --out-dir ".\sweep_${f}khz" --json | Out-File ".\sweep_${f}khz.json"
}
```

---

## 四、全量命令与参数速查表

所有命令均支持全局参数：`--server <URL>`、`--no-proxy`、`--insecure`、`--json`、`--version`。

| 子命令 | 常用参数 | 功能说明 |
| :--- | :--- | :--- |
| `login` | `--username`, `--password` | 交互或环境变量登录，保存 Cookie 与 `X-TFUS-CSRF` 至 `~/.synrise-tfus/` |
| `whoami` | 无 | 查看当前登录账号、角色与会话过期时间 |
| `logout` | 无 | 调用服务端注销会话并删除本地 Cookie 文件 |
| `status` | 无 | 汇总服务健康、35/35 CI 门禁与 v3.0 物理精修 22 例基准 |
| `leaderboard` | `--cohort <id>` | 查询多模型排行榜（支持按 `babelbrain-local` / `tfuscapes-3d` / `tusnet-2d` 过滤） |
| `dicom-ingest` | `--zip <path>` 或 `--sample`, `--save-sample` | 上传医院 DICOM 压缩包脱敏入库，返回 `intake_id` 与脱敏回执 |
| `plan` | `--target`, `--freq-khz`, `--dicom-id` / `--case-id`, `--alias`, `--phased-array`, `--physics-exact`, `--out-dir` | 一键端到端 GPU 声场规划，自动保存 JSON、医院报告 HTML、驱动 CSV、k-Wave 切片 PNG |
| `phased-array` | `--n-elements 64\|128\|256`, `--freq-khz`, `--skull-weight`, `--iters`, `--dual-target`, `--dicom-id`, `--out-dir` | 独立运行 GPU Diff-CBS 相控阵优化，导出驱动 CSV / JSON / 对比图 |
| `kwave-verify` | `--freq-khz`, `--dicom-id` / `--case-id`, `--casebook-id`, `--out-dir` | 触发服务器 3D `k-Wave CUDA v1.3` 独立验证并保存指标与切片图 |
| `casebooks` | `list` / `dossier --casebook-id --out` / `signoff --casebook-id --role clinician\|physicist --status --notes` | 病例档案列表、报告导出与双角色签核（签核需人工确认） |
| `submit-model` | `--dir`, `--cohort`, `--name`, `--author`, `--paradigm`, `--mlflow-run-id`, `--fp32`, `--out-zip`, `--commit` | FP16 压缩打包 + `/inspect` 预检；加 `--commit` 正式发布上榜 |
| `samd-export` | `--out <file.zip>` | 下载 IEC 62304 / YY/T 0664 SaMD DHF 包并本地自动校验 SHA-256 |

---

## 五、安全、权限与合规守则

1. **零硬编码密钥**：任何脚本、Skill 文档或提交记录中不得写入账号密码或 Token；日常用交互登录，CI 用环境变量。
2. **商业化数据隔离**：严禁将非商数据集（如 SynthRAD2023 / `CC-BY-NC`）混入商业化训练包或生产模型提交，服务端强制执行 `403 COMMERCIAL_LICENSE_BLOCKED` 拦截。
3. **写操作二次确认**：
   - `submit-model` 默认只做 `/inspect` 预检，**不会**自动上榜；
   - `casebooks signoff` 会写入不可逆的临床审计台账，AI 在得到你明确确认前不会执行。
4. **临床声明**：CLI 与 Skill 输出面向内部研发与临床前验证；用于临床决策前须经医院医生与物理师在 Workbench 完成正式双签核。

---

## 六、常见问题排障（FAQ）

| 报错现象 | 原因 | 解决方法 |
| :--- | :--- | :--- |
| `[NETWORK ERROR] SSL: UNEXPECTED_EOF_WHILE_READING` | 本机 Clash / Meta TUN 代理拦截了内网 HTTPS 流量 | 将 `tfus.synrise-tech.com` 加入代理直连规则，或登录时加 `--no-proxy`；内网直连测试时也可临时走 SSH 端口转发 |
| `[AUTH 401] Unauthorized` | 首次未登录，或登录态 Cookie 已过期 | 重新执行一次 `synrise-tfus login --server https://tfus.synrise-tech.com` |
| PowerShell 提示找不到 `synrise-tfus` | 刚跑完 `install.ps1`，当前终端尚未重新加载 PATH | 关闭并新开一个终端，或直接调用 `python "$env:USERPROFILE\.agents\skills\synrise-tfus\scripts\synrise_tfus_cli.py"` |
| 执行 `submit-model` 提示缺少 `numpy` | 只有打包 `.npy/.npz` 需要 `numpy` | 在本机执行 `pip install numpy` 即可（其余 10 个命令均不依赖 `numpy`） |
| AI 助手没有自动识别到 `synrise-tfus` | 刚安装完 Skill，客户端还未刷新 Skill 列表 | 重启或新开一个 AI 对话窗口，检查 `~/.agents/skills/synrise-tfus/SKILL.md` 是否存在 |
| 上传训练集报 `403 COMMERCIAL_LICENSE_BLOCKED` | 触发商业化数据隔离门禁（检测到非商数据混入） | 检查数据来源许可，切勿将 CC-BY-NC 公开数据集打包进商业训练集 |
