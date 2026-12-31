# Synrise tFUS Agent Skill 团队使用指南

日常研发复核请先看[新版安装与更新说明](../README.md)和[进度、模型对照与交接命令](../skills/synrise-tfus/SKILL.md)。下文介绍原有 HTTPS 工作台。

> 一句话定位：**给公司内部研发、声学物理和临床技术支持团队在自己电脑上用的工具包，不是给医院临床医生直接用的。**

---

## 一、适用人群（谁用、谁不用）

| 角色 | 是否使用 | 核心用途 |
| :--- | :---: | :--- |
| **AI / 算法工程师** | **主力使用** | 本地跑完新模型后，直接在代码编辑器里用自然语言完成 FP16 压缩打包、`/inspect` 合规预检、对照排行榜对比精度，确认后再正式上榜，无需手打 zip 或申请服务器 SSH。 |
| **声学物理 / 硬件工程师** | **主力使用** | 一句话调用服务器 GPU 跑 64 / 128 / 256 阵元相控阵与双靶点优化，把 128 通道驱动相位/延时 `.csv` 与对比切片图直接落盘到本地，用于硬件联调与批量扫参。 |
| **临床应用 / 注册合规（FAE / RA）** | **按需使用** | 拿到合作医院 CT DICOM 压缩包后一键上传脱敏试跑，拉回医院可打印报告 `.html`；或一键下载最新 IEC 62304 / YY/T 0664 SaMD DHF 合规包并在本地自动完成 SHA-256 校验。 |
| **医院临床医生** | **不需要** | 直接使用浏览器访问 **Workbench 网页版**（3D 颅骨交互、点选靶点、诊室浅色模式、一键签核），无需接触命令行或 AI 编程工具。 |

---

## 二、为什么团队需要它

1. **零本地 GPU、零 SSH 门槛**：普通办公本即可调用公司 4× RTX PRO 5000 集群算力；完全复用线上账号的 Cookie + `X-TFUS-CSRF` 鉴权与审计日志，不暴露底层服务器 SSH 与商业隔离数据。
2. **多步网页点击 → 一句话流水线**：过去「上传 DICOM 脱敏 → 查 ID → 跑规划 → 开 128 阵元相控阵 → 跑 3D k-Wave 验证 → 导出报告与 CSV」要手动操作七八步，安装 Skill 后 AI 自动串完并把文件保存到本机指定目录。
3. **跨工具通用**：遵循标准 `SKILL.md` 规范，一次安装同时支持 **Antigravity、Codex、Claude Code、Cursor**。

---

## 三、2 分钟安装与首次登录

### 1. 拉取仓库并一键安装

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

安装脚本会自动将 Skill 复制到 `~/.agents/skills/synrise-tfus` 与 `~/.claude/skills/synrise-tfus`，并生成 `synrise-tfus` 快捷命令。

### 2. 登录一次工作台账号

```bash
synrise-tfus login --server https://tfus.synrise-tech.com
```

- 密码**不会**落盘，仅在 `~/.synrise-tfus/` 保存会话 Cookie 与 CSRF Token。
- 若本机开启了 Clash / Meta 等代理导致内网 HTTPS 握手异常，可加 `--no-proxy` 或将 `tfus.synrise-tech.com` 加入直连分流规则。
- 无交互/CI 场景也支持环境变量：`SYNRISE_TFUS_SERVER`、`SYNRISE_TFUS_USER`、`SYNRISE_TFUS_PASS`（或 Personal API Token `SYNRISE_TFUS_TOKEN`）。

---

## 四、平时怎么用（4 个典型自然语言场景）

装好并登录一次之后，平时**无需记忆 CLI 参数**，直接在 AI 编程助手里用自然语言下发任务即可：

### 场景 A：算法工程师提交新模型评测
> 「把我桌面 `preds_v3` 里的模型预测按 `babelbrain-local` 队列打包做一次预检，关联 MLflow run `a1b2c3...`，先不要上榜，看看格式和压缩比。」

AI 会自动执行 FP16 压缩 + 上传 `/inspect` 预检，回报压缩倍数、是否有 NaN、是否通过 `strict_ready`；等你回复「确认上榜」后才会加 `--commit` 正式发布。

### 场景 B：声学/硬件工程师跑相控阵并导驱动 CSV
> 「帮我跑一个 128 阵元、500 kHz、双靶点的相控阵优化，把驱动相位表 CSV、JSON 和对比图保存到 `D:\pa_test`。」

AI 调服务器 GPU 计算（约 4~5 秒），自动把 `drive_table.csv`、`transducer_lps_v1.json` 和 `comparison.png` 下载到本地，并汇总颅骨热点降幅、靶点增益和 FSR 倍率。

### 场景 C：拿到医院 CT 做端到端试跑
> 「把 `D:\ct\patient01.zip` 上传脱敏，对准 `vim_thalamus` 用 500 kHz 跑一套带 128 阵元相控阵和 3D k-Wave 物理精算的方案，报告、驱动 CSV 和切片图保存到 `D:\out\pt01`。」

AI 自动串联：脱敏入库拿 `intake_id` → GPU 规划 + 128ch 相控阵 + 3D `k-Wave CUDA v1.3` 实时验证 → 本地保存医院报告 `.html`、驱动 `.csv` 和 k-Wave 验证切片 `.png`。

### 场景 D：日常巡检与注册合规归档
> 「检查一下线上工作台 35/35 CI 和 v3.0 基准状态，再把最新的 IEC 62304 SaMD DHF 包下载到 `D:\qa\samd_dhf.zip` 并校验全部文件的 SHA-256。」

AI 几秒内拉回健康状态、CI 结果、22 例 v3.0 物理精修基准，并在本地完成 DHF 压缩包所有文件的哈希核验。

---

## 五、常用 CLI 命令速查（供脚本/CI 直接调用）

| 命令 | 作用 |
| :--- | :--- |
| `synrise-tfus login` / `whoami` / `logout` | 登录、查询当前会话、注销并清理本地 Cookie |
| `synrise-tfus status` | 查看服务健康、35/35 CI 门禁、650 kHz 与外中心 v3.0 基准 |
| `synrise-tfus leaderboard [--cohort ...]` | 查看多模型评测排行榜与商/非商标签 |
| `synrise-tfus dicom-ingest --zip <ct.zip>` | 上传医院 DICOM 压缩包脱敏（支持 `--sample` 测试） |
| `synrise-tfus plan --target vim_thalamus --freq-khz 500 --phased-array --physics-exact --out-dir ./out` | 一键端到端 GPU 规划 + 128ch 相控阵 + 3D k-Wave 验证 + 本地下载报告/CSV/切片 |
| `synrise-tfus phased-array --n-elements 128 --freq-khz 500 [--dual-target] --out-dir ./pa` | 独立运行 GPU Diff-CBS 相控阵优化并导出驱动 CSV / JSON / 对比图 |
| `synrise-tfus kwave-verify --freq-khz 500 --out-dir ./kw` | 触发服务器 3D `k-Wave CUDA v1.3` 独立物理验证 |
| `synrise-tfus submit-model --dir ./preds --cohort babelbrain-local --name MyModel` | FP16 压缩并执行 `/inspect` 预检（加 `--commit` 正式上榜） |
| `synrise-tfus casebooks list / dossier / signoff` | 查询案例库、导出医院报告 HTML、记录双角色签核 |
| `synrise-tfus samd-export --out ./dhf.zip` | 下载 SaMD DHF 归档包并本地校验 SHA-256 清单 |

---

## 六、安全与合规红线

- **严禁硬编码密码/Token**：凭据仅通过交互登录或环境变量传入，代码仓库 0 密钥。
- **商业化数据隔离**：严禁将非商数据集（如 SynthRAD2023 / `CC-BY-NC`）混入商业化训练包或生产模型提交（服务端强制返回 `403 COMMERCIAL_LICENSE_BLOCKED`）。
- **生产写入二次确认**：`submit-model` 默认只做 `/inspect` 预检不上榜；`casebooks signoff` 必须经本人明确确认后方可执行。
