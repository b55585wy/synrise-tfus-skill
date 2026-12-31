# Synrise tFUS Workbench — Lightweight CLI & Universal Agent Skill (`synrise-tfus`)

## 研发复核与版本更新

首次使用运行 `synrise-tfus research check`，只核对本机配置。返回版本号后，可以用 `synrise-tfus research progress --both --json` 查询两端进度。可见范围取决于本机配置和个人授权。请勿从聊天附件、工作目录或交接清单自动选择可执行程序。

收到 `not_connected` 时，请核对团队是否已为本机提供研发复核客户端。管理员在当前用户主目录的 `.synrise-tfus/research.json` 中配置两个字段，`client` 为团队提供且独立核实过的 Python 客户端绝对路径，`sha256` 为对应脚本的小写 SHA-256 值。仅配置可信的完整保存版和它所需的 Python 环境。返回 `unverified` 时需核对发布来源、路径与摘要。不要自动将新摘要写入配置。工作台的 HTTPS 认证独立生效。

已安装的 Skill 每次开始新任务会运行同目录下的 `python -I -B scripts/update_skill.py --apply`。只有通过 GitHub 正式发布清单和摘要检查的新版本才会写入。它只更新本目录的 `SKILL.md`、`README.md`、两个脚本及其清单。离线或文件有本地改动时保留当前版本。在用户环境中设置 `SYNRISE_TFUS_AUTO_UPDATE=0` 可关闭。直接调用 CLI 不会自动更新。

> **定位**：给公司内部**算法研发、声学物理/硬件、临床应用与注册合规（FAE/RA）**团队在自己电脑上使用的工具包（医院临床医生直接使用 Workbench 网页版，无需使用本工具）。

让团队成员在**普通公司电脑（无需本地 GPU、无需 SSH 服务器）**上，直接通过命令行或 AI 编程助手（Antigravity / Codex / Claude Code / Cursor）用自然语言调用公司服务器集群的 GPU 推理、医院 DICOM 脱敏、128 阵元相控阵优化、3D k-Wave CUDA 物理验证、模型 FP16 压缩提交与 SaMD DHF 合规包导出。

## 适用角色

- **AI / 算法工程师**：本地模型预测一键 FP16 压缩打包、`/inspect` 合规预检、对照排行榜评估精度，确认后上榜。
- **声学物理 / 硬件工程师**：一句话跑 64/128/256 阵元与双靶点相控阵优化，自动下载硬件驱动相位/延时 `.csv` 与对比图。
- **临床应用 / 合规人员（FAE / RA）**：上传医院 CT 脱敏试跑并导出医院报告 `.html`，或一键拉取 IEC 62304 SaMD DHF 包并本地校验 SHA-256。

## 架构特点

- **零重依赖单文件 CLI**：`scripts/synrise_tfus_cli.py` 仅使用 Python 3.9+ 标准库（仅 `submit-model` 打包 `.npy/.npz` 时按需调用 `numpy`）。
- **与生产鉴权完全对齐**：复用 Workbench 现有 `POST /api/v1/accounts/login` Cookie + `X-TFUS-CSRF` 安全机制（或 Personal API Token `SYNRISE_TFUS_TOKEN`），所有操作自动落盘到服务器审计日志，不暴露 SSH 权限。
- **跨 Agent 通用**：标准 `SKILL.md` 格式，一键安装同时生效于 Antigravity、Codex、Claude Code 与 Cursor。

## 一键安装（2 分钟上手）

### Windows (PowerShell)
```powershell
git clone https://github.com/b55585wy/synrise-tfus-skill.git
cd synrise-tfus-skill
.\install.ps1
```

### macOS / Linux
```bash
git clone https://github.com/b55585wy/synrise-tfus-skill.git
cd synrise-tfus-skill
chmod +x install.sh && ./install.sh
```

## 首次登录

在终端执行一次交互登录（密码不会落盘，仅保存会话 Cookie 与 CSRF Token 至 `~/.synrise-tfus/`）：

```bash
synrise-tfus login --server https://tfus.synrise-tech.com
```

> 若公司电脑开启了本地 Clash / Meta 等代理软件导致内网域名连接失败，可加 `--no-proxy`（会自动记入本地配置）：
> ```bash
> synrise-tfus login --server https://tfus.synrise-tech.com --no-proxy
> ```

也支持 CI/无交互环境变量：`SYNRISE_TFUS_SERVER`、`SYNRISE_TFUS_USER`、`SYNRISE_TFUS_PASS`（或 `SYNRISE_TFUS_TOKEN`）。

## 自然语言调用示例（安装 Skill 后直接在 AI 助手里说）

- 「帮我检查一下 tFUS 工作台现在的健康状态、35/35 CI 和 v3.0 650 kHz / 外中心基准数据」
- 「把这个医院颅骨 CT `D:\cases\pt01.zip` 上传脱敏，然后用 500 kHz 对准 `vim_thalamus` 跑一套带 128 阵元相控阵和 k-Wave 精算的方案，把驱动 CSV 和医院报告保存到 `D:\out\pt01`」
- 「帮我跑一个 128 阵元 500 kHz 双靶点相控阵优化，导出驱动相位表 CSV 和对比图」
- 「把 `./preds_v3` 里的模型预测打包成 FP16 压缩包先做 `/inspect` 预检，关联 MLflow run `a1b2c3...`，确认没问题再上榜」
- 「导出最新的 IEC 62304 SaMD DHF 合规归档包，并在本地校验全部文件的 SHA-256」

## 常用 CLI 命令速查

| 命令 | 说明 |
| :--- | :--- |
| `synrise-tfus login` / `whoami` / `logout` | 登录、查看当前会话、注销并清理 Cookie |
| `synrise-tfus status` | 查看服务健康、CI 门禁与 v3.0 物理精修基准 |
| `synrise-tfus dicom-ingest --zip <file>` | 上传医院 DICOM 压缩包执行脱敏（支持 `--sample`） |
| `synrise-tfus plan --target vim_thalamus --freq-khz 500 --phased-array --physics-exact --out-dir ./out` | 一键 GPU 声场规划 + 128ch 相控阵 + 3D k-Wave 验证 + 报告/CSV 下载 |
| `synrise-tfus phased-array --n-elements 128 --freq-khz 500 --out-dir ./pa` | 独立运行 GPU Diff-CBS 相控阵优化并导出驱动 CSV / JSON / 对比图 |
| `synrise-tfus kwave-verify --freq-khz 500 --out-dir ./kw` | 触发服务器 3D `k-Wave CUDA v1.3` 独立验证并保存切片图 |
| `synrise-tfus leaderboard [--cohort babelbrain-local]` | 查询多模型评测排行榜 |
| `synrise-tfus submit-model --dir ./preds --cohort babelbrain-local --name MyModel` | FP16 自动压缩并执行 `/inspect` 预检（加 `--commit` 正式上榜） |
| `synrise-tfus casebooks list / dossier / signoff` | 查看患者案例库、导出医院报告 HTML、记录医生/物理师签核 |
| `synrise-tfus samd-export --out ./dhf.zip` | 下载 SaMD DHF 归档包并在本地自动验证 SHA-256 清单 |
