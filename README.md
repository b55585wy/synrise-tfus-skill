# Synrise tFUS Agent Skill & Lightweight CLI (`synrise-tfus`)

## 从一句话开始

安装后在新会话里说“用 synrise-tfus 查当前训练进度，分开列出本机、服务器和未接入项目”。也可以问“新模型在哪些条件下退步了”或“把这个异常声场保存成同事能重新打开的视图”。Skill 会按任务选择命令。

**已安装 3.4.x 的用户需要先更新一次。** 在已有仓库目录执行 `git pull --ff-only`，再运行下方对应的安装脚本。新版 Skill 在每次新任务开始时检查 GitHub 正式发布，有新版本时下载并核对发布清单及四个受管文件的 SHA-256。更新成功后重新读入说明。直接执行普通 CLI 命令不会自动下载代码。断网沿用本机版本，检测到本地修改时跳过覆盖。设置环境变量 `SYNRISE_TFUS_AUTO_UPDATE=0` 可关闭这项检查。更新不涉及登录信息、工作站配置或实验数据。

**检查研发权限**　运行 `synrise-tfus research check`。公共安装包只提供调用入口，单独的研发复核客户端由所在团队配置。未接入时仍可使用原有 HTTPS 工作台。研发接入不授予计算资源或数据权限。

[研发客户端配置与更新说明](skills/synrise-tfus/README.md) · [复核命令与交接](skills/synrise-tfus/SKILL.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-Antigravity%20%7C%20Codex%20%7C%20Claude%20Code%20%7C%20Cursor-22c55e.svg)](skills/synrise-tfus/SKILL.md)

A **zero-heavy-dependency, single-file HTTPS CLI (v3.5)** and **universal Agent Skill (`SKILL.md`)** for operating a **Synrise tFUS Clinical & Simulation Workbench (v3.4+)** via natural language or command line — **no local GPU and no server SSH access required**, with **automatic Clash/Mihomo TUN Fake-IP bypass**.

面向经颅聚焦超声（tFUS）**算法研发、多模态实验、声学/硬件工程、临床应用支持（FAE）与注册合规（RA/QA）团队**的轻量 CLI 与通用 Agent Skill 工具包。在普通办公电脑上即可通过 Antigravity / Codex / Claude Code / Cursor 用自然语言调用远端 GPU 集群完成：

- **自定义多模态数据集 + 模型代码/权重远端 GPU 沙箱实跑与自动定量评测（v3.4 `run-custom`）**：上传本地多模态文件夹/`.zip`/`.npz`（CT + MRI + 声场真值 + EEG/fMRI/热像 CSV）与模型代码包（`infer.py`/`train.py` + 权重）或独立 TorchScript（`.ts`/`.pt`），经 AST 安全门禁与商业合规隔离检查后在远端 Blackwell GPU 自动执行并下载 `outputs.zip`
- **本地数据集与模型规范检验（`validate-dataset` / `validate-model` / `download-template`）**：一键校验字段、商业许可、`infer.py` 语法与 `tfus-io-v2` 评测规范
- **多模态深度学习训练与非声学信号对齐分析（`train` / `signal-analyze` / `mri-sct`）**：托管式 PyTorch GPU 训练（MRI→sCT、多模态声场融合、神经调控响应）及 EEG/LFP、fMRI BOLD、红外测温、CT-MRI 配准分析
- **医院 CT DICOM 脱敏入库、端到端声场规划与 3D `k-Wave CUDA v1.3` 实时物理验证（外中心 `-6 dB` 焦偏 1.58 mm / Dice 0.9108）**
- **64 / 128 / 256 阵元 GPU 可微相控阵优化、多厂商硬件协议导出（FPGA / Verasonics / Sonic TPO）与水听器实测校准闭环**
- **AI 模型 FP16 自动压缩打包、`/inspect` 安全预检、MLflow 溯源、排行榜评测与 IEC 62304 / YY/T 0664 SaMD DHF 合规包导出**

> **适用范围说明**：本工具包面向研发、声学与技术支持团队；医院临床医生请直接使用 Workbench 网页端进行交互式 3D 规划与签核。

---

## 快速安装（Quick Install）

### 方式 A：通过 `skills` CLI 一键安装（支持 Antigravity / Codex / Claude Code / Cursor）

```bash
npx skills add b55585wy/synrise-tfus-skill
```

### 方式 B：Git Clone + 本地一键脚本（同时注册 `synrise-tfus` 命令行）

**Windows (PowerShell)**
```powershell
git clone https://github.com/b55585wy/synrise-tfus-skill.git
cd synrise-tfus-skill
.\install.ps1
```

**macOS / Linux**
```bash
git clone https://github.com/b55585wy/synrise-tfus-skill.git
cd synrise-tfus-skill
chmod +x install.sh && ./install.sh
```

---

## 首次登录（Sign In Once）

```bash
synrise-tfus login --server https://tfus.synrise-tech.com
```

- 密码**不会**落盘，仅在 `~/.synrise-tfus/` 保存会话 Cookie 与 `X-TFUS-CSRF` 令牌（POSIX 权限 `0600`）。
- 支持自建或私有部署地址（通过 `--server <URL>` 或环境变量 `SYNRISE_TFUS_SERVER` 指定）。
- 无交互/CI 场景支持环境变量：`SYNRISE_TFUS_USER`、`SYNRISE_TFUS_PASS` 或 Personal API Token `SYNRISE_TFUS_TOKEN`。
- 若本机开启了 Clash / Meta 等代理工具拦截内网 HTTPS 握手，可将目标域名加入直连规则，或登录时追加 `--no-proxy`。

---

## 自然语言调用示例

安装完成后，直接在 AI 编程助手里说话即可：

- **巡检与摸底**：「检查一下 tFUS 工作台现在的健康状态、CI 门禁、v3.0 物理精修基准和排行榜。」
- **模型评测预检**：「把我 `./preds_v4` 里的预测结果按 `babelbrain-local` 打包做 FP16 压缩与 `/inspect` 预检，先别上榜。」
- **128 阵元相控阵调参**：「跑一个 128 阵元、500 kHz、双靶点的 GPU 相控阵优化，把驱动 CSV、JSON 和对比图保存到 `./pa_out`。」
- **医院 CT 端到端试跑**：「把 `./hospital_ct.zip` 上传脱敏，对准 `vim_thalamus` 用 500 kHz 跑一套带 128 阵元相控阵和 3D k-Wave 物理精算的方案，报告和 CSV 保存到 `./case_out`。」
- **合规包导出与核验**：「导出最新的 SaMD DHF 合规包到 `./samd_dhf.zip` 并在本地校验全部文件的 SHA-256。」

---

## 仓库结构与详细文档

```text
synrise-tfus-skill/
├── skills/synrise-tfus/
│   ├── SKILL.md                      # 通用 Agent Skill 规范清单
│   ├── scripts/synrise_tfus_cli.py   # 零重依赖单文件 Python 3.9+ CLI
│   ├── install.ps1 / install.sh      # 独立安装脚本
│   └── README.md
├── docs/
│   ├── MANUAL.md                     # 完整使用说明书、6 大实战场景、全量命令速查与 FAQ
│   └── QUICK_GUIDE.md                # 1 页角色分工与快速上手指南
├── install.ps1 / install.sh          # 仓库根目录快捷安装入口
└── LICENSE                           # MIT License
```

- 完整中文说明书与 6 大场景手册：[`docs/MANUAL.md`](docs/MANUAL.md)
- 1 页团队角色快速指南：[`docs/QUICK_GUIDE.md`](docs/QUICK_GUIDE.md)
- Agent Skill 定义文件：[`skills/synrise-tfus/SKILL.md`](skills/synrise-tfus/SKILL.md)

---

## 安全与合规声明

- **0 硬编码密钥**：仓库不包含任何账号密码、Token、私有模型权重、患者数据或内网 IP。
- **写操作安全护栏**：`submit-model` 默认只执行 `/inspect` 预检不上榜；`casebooks signoff` 必须经操作人显式确认。
- **商业化数据隔离**：严禁将非商数据集（如 `CC-BY-NC`）混入商业训练包或生产提交。
- **研究与临床前声明**：本客户端用于研发、算法评测与临床前声学验证；临床使用须在 Workbench 经授权医生与物理师完成正式双签核。
