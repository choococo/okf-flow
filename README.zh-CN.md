# okf-flow

[![CI](https://github.com/choococo/okf-flow/actions/workflows/ci.yml/badge.svg)](https://github.com/choococo/okf-flow/actions/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://docs.astral.sh/ruff/)

[English](./README.md) | **中文**

> **基于 OKF（Open Knowledge Format）理论的零依赖 Agent 研发工作流引擎与 Skills 套件（v0.6.0）** —— 融合多 Flow 模板（标准/轻量/专项 SOP）、L0–L3 风险分级自动选模、5 种细粒度阶段门禁（含按需 SQL 核验）、能力与变量预检（`doctor`）、AC 需求完整度自动核对、跨工具全局看板与本机只读 Web 控制台（`ui`，`127.0.0.1:8765`）、多 Worker Swarm 共享黑板（`swarm`）、多语言预设（Python / Java / Go / TypeScript）、多平台发布流水线与宿主 Hook 硬拦截，把 AI 编程变成可追踪、可审查、可沉淀的规范工程流。

完全遵循开放的 [Agent Skills (`agentskills.io`)](https://agentskills.io) 标准，纯 Python 3 标准库零依赖，支持 **Claude Code、Codex、Antigravity、WorkBuddy、CodeBuddy、ZCode** 开箱即用，并与 `okf-skill` / `okf-memory` / `okf-graph` 原生协议互通。

---

## 架构与双轨工作流

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/architecture-dark.png">
  <img alt="okf-flow 技术架构与双轨工作流图" src="./docs/architecture.png" width="100%">
</picture>

## 本机只读 Web 控制台（`okf-flow ui`）

零 Node.js 运行时依赖，执行 `python3 ~/.agents/skills/okf-flow/scripts/okf_flow.py ui --open` 即可拉起本机只读控制台（`http://127.0.0.1:8765`），一站式聚合 **4 列无横滚流程看板**、**三栏配置总览（项目遥测卡 + 竖向步骤轨道 + 能力实时绿/红点 + 生效变量预览 + TOML/Profile 切换）** 与 **分层变量与能力中心（`[vars]` 优先级叠加 + 严格脱敏）**：

| 配置总览（项目遥测卡 · 多 Flow · 能力实时状态 · 生效变量与风险路由） |
| :---: |
| ![okf-flow 配置总览](./docs/ui-overview.png) |

| 流程看板（4 大阶段零横滚 · 支持列表视图与产物抽屉） | 变量与能力中心（`project > global > builtin + $ENV` 严格脱敏） |
| :---: | :---: |
| ![okf-flow 流程看板](./docs/ui-board.png) | ![okf-flow 变量与能力中心](./docs/ui-capabilities.png) |

## 核心特性

- **双轨确定性状态机**：
  - **开发轨道（`dev`）**：`G1 需求理解 → G2 方案设计 → G3 编码实现 → G4 单测验收 → P5 独立评审 → P6 测试方案 → P7 执行验证 → P8 提测发布 → (P11 上线观察)`
  - **只读排查轨道（`debug`）**：`O1 取证 → O2 结论`（只读不改代码；确认需要修代码时一键 `promote` 升级为 `dev` 轨道并自动双链证据）
- **OKF 原生产物与知识闭环**：
  - 每个阶段 Playbook 和任务产物（`run.md`、`g1-scope.md`、`g2-spec.md`、`p5-review.md` 等）都是标准 OKF v0.3 文档（YAML frontmatter + `[[wiki-links]]` + `code_refs`）。
  - 任务结束后运行 `distill`，将踩坑与决策沉淀回项目 OKF 知识库，下次开发自动反哺 G1 与 P5。
- **三轴正交配置（多语言 × 多形态 × 可插拔钩子）**：
  - 内置 **Python（主力优先）、Java、Go、TypeScript** 四套语言工具链与审查预设；
  - 统一支持 **纯后端（`backend`）、纯前端（`frontend`）、全栈多模块（`fullstack`）**；
  - 项目差异通过 `profile.toml` 管理，流程骨架跨仓库全局一致。
- **个人模式 vs 公司内部模式（必选 / 可选阶段裁剪）**：
  - **`personal`（个人轻量）**：必选 `G1 / G3 / G4 / P5 / P8`；`G2 / P6 / P7 / P11` 可按需 `advance --skip` 或 `--auto-skip-optional` 跳过；支持纯本地（`local`）或 GitHub 发版。
  - **`enterprise`（公司内部严控）**：必选 `G1–P8` 全链路（方案批准、测库取数、测服验证、CI 门禁）；默认适配 `gitlab` / `jenkins` / `custom`，账本可独立存放于 `~/.okf-flow/workspaces/<repo>` 零污染公司仓库。
  - **`custom`（自定义）**：在 `profile.toml` 中自由配置 `required_stages` / `optional_stages` / `approval_stages`。
- **需求完整度自动核对（AC Traceability Matrix）**：
  - 在 `G1`/`G2` 声明 `AC-01`、`AC-02`...，`verify-spec` 与 `P5`/`P7`/`P8` 门禁代码级核查每条需求是否均已映射且无 `GAP`，漏一条直接阻断推进并自动生成 PR/MR 验收矩阵。
- **多平台发布与 CI 流水线（不绑定 GitHub）**：
  - `release plan | tag | watch | pr`（兼容旧命令 `gh-release`）统一支持 **`github`（`gh`）、`gitlab`（`glab`）、`jenkins`、`local`、`custom`**，并在 `assets/ci/` 提供可选的 GitHub Actions / GitLab CI / Jenkins 门禁模板。
- **多 Flow 模板、L0–L3 风险选模、5 态门禁与能力预检（`flows` / `doctor`）**：
  - 内置 `development`（标准交付）、`development-lite`（轻量交付）、`debug`（只读排查）及 `sql-delivery`（统计口径与 SQL 交付 SOP），并支持在 `.okf-flow/flows/*.toml` 扩展自定义 SOP 步骤序列；
  - `start --risk L0|L1|L2|L3` 按风险自动选模（改动命中 `.sql`/migration 时自动升格标准流程并激活按需核验）；
  - 支持 `manual` / `conditional` / `on_demand` / `auto` / `deploy_verify` 5 种阶段门禁态，配合 `doctor` 脱敏预检 CLI 与环境变量就绪度。
- **跨工具全局注册表、看板与本机只读 Web 控制台（`projects` / `board` / `ui` / `finish` / `clean`）**：
  - 自动维护 `~/.okf-flow/registry.toml`，把你在 **Codex / Antigravity / ZCode / Claude Code / Cursor / dsh** 等不同工具与多仓库/多 worktree 中推进的任务自动汇总；
  - `board --open` 生成单文件静态 HTML 快照；**`ui --open`** 启动零 Node.js 依赖的 Python 标准库本地只读 Web 控制台（`http://127.0.0.1:8765`），一站式聚合 **实时流程看板 + Markdown 产物抽屉预览**、**配置总览（项目卡片 + 流程/操作序列/详情与 TOML 源码三栏视图）** 及 **能力与环境预检中心（严格脱敏）**，强制只读（非 `GET`/`HEAD` 一律返回 `405`）。
- **宿主无关多 Worker Swarm 共享黑板与 Brief 协议（`swarm`）**：
  - 不另造多 Agent 调度运行时，而是为 **Antigravity `/swarm`、Claude Code Subagents/Teams、Codex、ZCode** 提供统一的多 Worker 分片台账（`.okf-flow/runs/<run-id>/swarm/`）：`swarm plan`（支持 `--from-spec` 从 `[[modules]]`/`AC-xx` 自动分片及 `--with-reviewer`/`--with-verifier`）、`swarm claim`（`fcntl` 文件锁防重复认领）、`swarm post`（公开交接/决策/阻塞流）、`swarm complete` 与自包含 `briefs/*.md` 生成，并在 `okf-flow ui` 看板卡片与详情抽屉实时展示进度。
- **代码级门禁与宿主 Hook 硬拦截**：
  - `init-hooks --write` 一键生成 `PreToolUse` / `Stop` Hook，调用 `hook-eval` 拦截只读阶段改代码、`--no-verify`、强推/直推受保护分支、非只读 SQL 与未过门禁就提前收工。

---

## 内置斜杠命令（Slash Commands）

| 命令 | Skill 目录 | 核心用途 |
| :--- | :--- | :--- |
| **`/okf-flow`** | `skills/okf-flow` | 总控协议：查看账本状态、阶段门禁、三层规范与工具路由 |
| **`/flow-start`** | `skills/flow-start` | 初始化项目 `profile.toml` 或启动新开发任务（`dev`），自动召回项目 OKF 知识 |
| **`/flow-next`** | `skills/flow-next` | 渐进式加载当前阶段 Playbook 与 DoD、运行自检门禁并安全推进下一阶段 |
| **`/flow-review`** | `skills/flow-review` | **P5 独立评审**：引导使用隔离上下文比对 `g2-spec.md` 与 `git diff <base>..HEAD` |
| **`/flow-release`** | `skills/flow-release` | **P8 提测发布**：执行 GitHub Actions 打 Tag、追踪 CI、自动提 PR 与 OKF 知识蒸馏 |
| **`/flow-debug`** | `skills/flow-debug` | **O1→O2 只读排查**：先取证后给结论，必要时 `promote` 升级为开发任务 |

---

## 快速安装

### 方式一：自带多平台安装脚本（推荐，零 Node 依赖）

```bash
cd okf-flow

# 一键软链安装到本机全部主流 Agent（仅 okf-flow 独立版）
./install.sh --target all --scope global

# 一键安装 okf-flow + 自动检测并补装 okf-skill（完整 OKF 知识闭环版）
./install.sh --target all --scope global --with-okf-skill

# 或安装到指定平台（agents / antigravity / claude / codex / workbuddy / codebuddy / zcode）
./install.sh --target claude --scope global
./install.sh --target antigravity --scope global

# 卸载
./install.sh --target all --scope global --uninstall
```

### 方式二：`npx skills`（需 Node >= 20）

```bash
npx skills add choococo/okf-flow --global
```

---

## 零依赖 CLI 快速上手（`okf_flow.py`）

```bash
FLOW="python3 skills/okf-flow/scripts/okf_flow.py"

# 1. 初始化 profile.toml：
#    - 个人项目（轻量模式，可选跳过 G2/P6/P7，支持 github 或 local）
$FLOW init-profile --mode personal --provider github --stack backend --lang python
#    - 公司内部项目（严控模式，G1-P8 全必选，支持 gitlab / jenkins / custom）
$FLOW init-profile --mode enterprise --provider gitlab --stack backend --lang python --base-branch release

# 2. （可选）一键生成宿主 PreToolUse / Stop Hook 与 Git commit-msg（Conventional Commits）校验钩子
$FLOW init-hooks --write --install-git-hooks

# 3. 启动任务 & 查看当前阶段 Playbook、必选/可选策略与 DoD
$FLOW start order-timeout --title "优化订单超时取消逻辑"
$FLOW next

# 4. 校验阶段产物、安全卫生与 AC 需求完整度矩阵
$FLOW check
$FLOW verify-spec

# 5. 安全推进（个人模式可对可选阶段执行 --skip 或 --auto-skip-optional；必选阶段禁止跳过）
$FLOW advance --approved --auto-skip-optional

# 6. 代码级危险操作守卫（只读 SQL / 防 --no-verify / 防强推受保护分支）
$FLOW guard db_query --sql "SELECT id, status FROM orders LIMIT 5"
$FLOW guard bash --cmd "git commit --no-verify -m wip"

# 7. P8 多平台发布流水线（github / gitlab / jenkins / local / custom；默认 dry-run）
$FLOW release plan
$FLOW release tag --execute
$FLOW release watch --execute
$FLOW release pr --execute

# 8. 任务完成后导出 OKF 知识蒸馏摘要（用于 /okf-update 沉淀到项目大脑）
$FLOW distill

# 9. 启动只读排查任务并在需要修代码时升级为开发任务
$FLOW start pay-502 --track debug --title "排查支付回调 502"
$FLOW promote

# 10. 多 Flow 模板、L0-L3 风险自动选模与能力预检
$FLOW flows
$FLOW flows --recommend --risk L1
$FLOW doctor --flow sql-delivery
$FLOW start gmv-report --flow sql-delivery --title "核对 GMV 统计口径"

# 11. 跨项目 / 跨工具全局看板（终端总览 + 单文件静态 HTML 看板）与任务清理
$FLOW projects
$FLOW board
$FLOW board --open
$FLOW finish --reason "已完成或废弃"
$FLOW clean --closed --execute
```

---

## 文档与测试

- **完整使用手册（个人/公司实战、分层变量、Swarm 黑板与 `okf-skill` 联动）**：[docs/user-guide.md](./docs/user-guide.md)
- **版本更新记录（Keep a Changelog）**：[CHANGELOG.md](./CHANGELOG.md)
- 完整架构设计文档：[docs/architecture.md](./docs/architecture.md)
- 阶段契约说明：[skills/okf-flow/references/stage-contracts.md](./skills/okf-flow/references/stage-contracts.md)
- Profile 与多语言/钩子协议：[skills/okf-flow/references/profile-schema.md](./skills/okf-flow/references/profile-schema.md)
- GitHub Actions 流水线指南：[skills/okf-flow/references/github-actions-pipeline.md](./skills/okf-flow/references/github-actions-pipeline.md)

运行质量检查（`ruff`）与全部单元测试：

```bash
uvx ruff check .
uvx ruff format --check .
python3 -m unittest discover -s tests -v
```

详见 [CONTRIBUTING.md](./CONTRIBUTING.md)（Conventional Commits 提交规范与本地 `pre-commit` 配置）。

## 开源协议

MIT
