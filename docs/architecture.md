# okf-flow 架构设计文档（OKF-Native Agent Coding Workflow）

> **版本**：v0.6.0（多 Flow 模板 + L0–L3 选模 + 5 态门禁 + 本机只读 Web 控制台 + 分层变量中心 + 宿主无关 Swarm 共享黑板）  
> **定位**：将 Open Knowledge Format (OKF v0.3/v0.4) 的确定性导航、渐进式披露、分层叠加与分级沉淀理论，应用到多仓库、多 Worktree、多 Worker、多语言软件研发全生命周期的零依赖工作流引擎与 Agent Skills 套件。

---

## 一、背景与设计目标

在 AI Agent 辅助编码的真实工程实践中，单纯靠 `AGENTS.md` 或一次性 Prompt 往往面临四个顽疾：

1. **阶段失控**：写代码前没对齐需求、没过方案就乱改文件，或者排查线上问题时顺手改了代码；
2. **上下文爆炸**：把编码规范、评审清单、测试取数、发布脚本全塞进同一个系统提示词，Agent 写到一半注意力漂移；
3. **跨仓与并行混乱**：同时开多个仓库、多个 Git Worktree、多个 Agent 会话时，不知道每个任务“走到哪一步、产物在哪、CI 过没过”；
4. **知识断层**：一次开发做完后，Spec、独立评审发现的雷区、测服排障找到的根因全沉底了，下次修改同一块代码仍然重踩一遍坑。

`okf-flow` 用 **OKF 核心理论 + 确定性代码门禁** 解决上述问题：

- **每个阶段都是 OKF Playbook 节点**：按当前阶段渐进式加载（`< 200` 行），不把后续阶段规则提前注入上下文；
- **每个任务产物都是 OKF 文档**：带 YAML frontmatter、`[[wiki-links]]` 与 `code_refs`，天然可被 `okf-skill` / `okf-memory` 检索、校验、安全巡检与 `okf-graph` 图谱化；
- **代码级门禁与危险操作拦截**：由零依赖 Python 3 CLI（`okf_flow.py`）硬拦截——缺前置产物不让推进、只读阶段禁止写代码或执行写 SQL、非发布阶段禁止打 tag 或提 PR；
- **开发流 → 知识沉淀 → 反哺下次开发**：任务完成后执行 `distill`，将长期经验通过 `/okf-update` 沉淀进项目 OKF 知识库；下次 G1 定位与 P5 独立评审自动按 `code_refs` 召回历史踩坑。

---

## 二、在 OKF 生态中的仓库边界

`okf-flow` 作为独立子仓加入 `choococo/okf-*` 矩阵，坚持**协议互通、零跨仓代码硬耦合**：

| 仓库 | 职责边界 | 与 `okf-flow` 的协作方式 |
| :--- | :--- | :--- |
| **`okf-skill`** | 通用 OKF v0.3 知识协议、BM25F 离线搜索与记忆 Skills | 协议互通：`okf-flow` 产物完全符合 OKF v0.3，自动检测并调用 `okf` / `okf_check.py` 做 `--for-path` 召回与 `--security` 校验 |
| **`okf-memory`** | 核心记忆引擎、CLI、MCP Server、OKF v0.4 语义边与 `ConflictCandidate` 冲突治理 | 可选增强：提供 `recall --for-path`、`impact --strong-only` 与多 Worker 共享防冲突集体大脑 |
| **`okf-harness`** | L1+L2 PageIndex+L3 向量混合检索与上下文编排引擎（MCP / A2A） | 可选增强：作为外部专业知识检索节点被单 Agent 或 Swarm Workers 调用 |
| **`okf-graph`** | 纯前端 2D/3D/Cards 知识图谱工作台 | 可选消费：直接可视化任务 Run ↔ 改动模块 ↔ 语义边与知识节点的双链图谱 |
| **`okf-flow`（本仓）** | **软件研发状态机、三层规范、多语言预设、GitHub Actions 流水线与 Coding Skills** | 独立安装（`install.sh` / `npx skills`），纯 Python 3 标准库零依赖 |

---

## 三、三层规范体系（L1 / L2 / L3 Overlay）

与 OKF 分层叠加（Layer Overlay）和写保护（`protected: true`）严格同构：

| 层级 | 默认位置 | 内容 | 读写权限 |
| :--- | :--- | :--- | :--- |
| **L1 团队项目层** | 仓库内 `AGENTS.md`、`.gate/`、`docs/brain/`（OKF 知识库） | 团队编码规范、项目架构/业务知识、项目内门禁基线 | **只读镜像**，工作流引擎绝不静默改写 |
| **L2 个人/项目 Profile 层** | `.okf-flow/profile.toml` 或 `~/.okf-flow/profiles/<proj>.toml` | 技术栈形态（前/后/全栈）、语言列表、基线分支（`release`/`main`）、Tag 规则、审查/DB/测服/CI/PR 钩子 | 可按项目独立定制，覆盖 L3 默认值 |
| **L3 全局引擎层** | `okf-flow` 技能包 + `~/.okf-flow/` | 全局阶段机（G1–P11 / O1–O2）、内置语言预设（Python/Java/Go/TS）、代码级门禁与多 Worktree 账本 | 流程骨架全局统一，跨仓库复用 |

> **账本隔离原则**：任务过程目录（`runs/<run-id>/`）默认存放在仓库外的 `~/.okf-flow/workspaces/<repo>/` 或加入 `.gitignore` 的 `.okf-flow/` 中，**绝不污染业务仓库 Git 提交历史**；只有经过人工确认蒸馏出的长期知识才写入项目 OKF 知识库。

---

## 四、双轨阶段机与契约（Stage Machine）

### 1. 开发轨道（`track: dev`）

```text
G1 需求理解 ──(人工确认)──▶ G2 方案设计 ──(人工确认)──▶ G3 编码实现 ──▶ G4 单测验收
                                                                            │
                                                      ┌──── 返工回退 ◀──────┤
                                                      ▼                     ▼
                                                P5 独立评审（隔离上下文）
                                                      │
                                                      ▼
                                                P6 测试方案（可插拔取数/场景）
                                                      │
                                                      ▼
                                                P7 执行验证（后端/前端/全栈）
                                                      │
                                                      ▼
                                                P8 提测发布 ──(人工确认: Tag/CI/PR)──▶ (P11 上线观察) ──▶ done
```

| 阶段 | 核心动作 | 必选前置 (`needs`) | 产出物 (`produces`) | 允许改代码 | 人工确认门禁 |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **G1** | 读懂需求、定位代码、OKF `--for-path` 召回历史规范、列出疑问 | 无 | `g1-scope.md` | 否 | **推进到 G2 需确认** |
| **G2** | 方案设计、变更点清单、前后端/接口契约、风险清单 | `g1-scope.md` | `g2-spec.md` | 否 | **推进到 G3 需确认** |
| **G3** | 严格按 Spec 改代码、自检、输出改动清单与代码走读 | `g2-spec.md` | `g3-walkthrough.md` | **是** | 否 |
| **G4** | 只跑编译 + Lint + 相关单测（按语言预设执行）；不做评审与接口联调 | `g3-walkthrough.md` | `g4-test.md` | 是（仅修单测/编译） | 否 |
| **P5** | **新上下文独立评审**：只喂 `g2-spec.md` + `git diff <base>..HEAD` + 审查工具输出 | `g4-test.md` | `p5-review.md` | 否（发现问题回退 G3） | 否 |
| **P6** | 生成可执行测试方案（后端只读查测库取样；前端生成场景与视口矩阵） | `p5-review.md` | `p6-test-plan.md` | 否 | 否 |
| **P7** | 执行验证（后端调本地/测服接口+查日志；前端浏览器自动化+Console/Network） | `p6-test-plan.md` | `p7-verify.md` | 否（失败回退 G3） | 否 |
| **P8** | 合基线、打 Tag、追踪 GitHub Actions CI、自动提 PR、生成 OKF 蒸馏摘要 | `p7-verify.md` | `p8-release.md` | 否（仅合基线/发版） | **打 Tag/提 PR 需确认** |
| **P11** | 可选：上线后查日志、业务基线与生产只读核对 SQL | `p8-release.md` | `p11-observe.md` | 否 | 否（可跳过直接 done） |

### 2. 只读排查轨道（`track: debug`）

```text
O1 取证（只读查日志/只读查库/看代码，绝不下结论、绝不改代码）
  │
  ▼
O2 结论（根因、影响面、建议动作、生产只读核对 SQL）
  │
  ├─▶ 无需改代码 ──▶ done（可选蒸馏进 OKF gotchas/）
  └─▶ 需要改代码 ──▶ `okf_flow.py promote` ──▶ 无缝升级为 dev 轨道 G1/G2（自动双链 [[o1-evidence]] & [[o2-conclusion]]）
```

---

## 五、三轴正交架构：多语言 × 多形态 × 可插拔钩子

为避免按“语言 × 前后端 × 平台”产生组合爆炸，`okf-flow` 将配置拆为三个完全正交的维度：

### 轴 1：语言工具链预设（`assets/languages/*.toml`）
只定义该语言的 **G4 编译/Lint/单测命令** 与 **P5 语言专项审查清单**：

- **`python.toml`（首版主力优先打磨）**：`uv run ruff check`、`mypy`/`pyright`、`pytest -q`，审查覆盖异步阻塞、可变默认参数、ORM/事务边界、类型与异常吞没。
- **`java.toml`**：`mvn test-compile` / `mvn test`（或 `./gradlew test`），审查覆盖 `@Transactional` 失效、N+1 查询、线程安全与空指针。
- **`go.toml`**：`go build ./...`、`go test -race ./...`、`golangci-lint run`，审查覆盖 goroutine 泄露、`context.Context` 传递、`defer` 与错误包装。
- **`typescript.toml`**：`npm run typecheck`、`npm run lint`、`npm test`、`npm run build`，审查覆盖类型收窄、副作用清理、状态同步与无障碍/响应式。

### 轴 2：项目形态（`stack`）
- **`backend`**：单后端服务（Python / Java / Go 任选）；P6/P7 默认走“测试库只读取数 + 接口与日志验证”。
- **`frontend`**：纯前端项目（TypeScript / Vue / React）；P6/P7 走“交互路径与视口矩阵 + 浏览器 Console/Network/截图验收”。
- **`fullstack`**：单仓或多仓全栈项目，支持在 `profile.toml` 中声明多个 `[[modules]]`（例如 `api: python` + `web: typescript`，或 `core: go` + `worker: python`）；G2 强制锁死接口契约，G4 按模块分别跑各自语言门禁，P5 增加契约一致性交叉评审。

### 轴 3：阶段自动化钩子（`[hooks.*]`）
通过声明式命令或配套 Skill 挂载，**骨架无需修改代码即可扩展**：

| 阶段 | 钩子槽位 | 首版内置能力 | 预留扩展槽位 |
| :--- | :--- | :--- | :--- |
| **P5** | `[hooks.review]` | `git diff <base_branch>..HEAD` 打包 + 隔离上下文 Subagent 评审 | 挂载外部代码审查 CLI（如 CodeRabbit、Sonar、内部静态审查工具） |
| **P6** | `[hooks.test_data]` | SQL 只读校验守卫（`guard db_query`）+ 脱敏安全扫描 | 挂载测试库只读查询 CLI / MCP（PostgreSQL/MySQL/ClickHouse）或前端 Mock 生成器 |
| **P7** | `[hooks.verify]` | 本地/测服验证证据记录模板与回退门禁 | 挂载测服 HTTP/pytest 脚本 + 日志查询命令，或 Playwright / Chrome DevTools MCP |
| **P8** | `[hooks.release]` | **首版内置完整 GitHub Actions 流水线**：`gh-release plan / tag / watch / pr` | 预留 GitLab CI (`glab`)、Jenkins CLI 适配器协议 |

---

## 六、业界 SDD 借鉴与四大核心增强（v0.2.0）

综合调研 `Fission-AI/OpenSpec`、`obra/superpowers`、`github/spec-kit`、`Qodo PR-Agent`、`CodeRabbit` 与 Claude Code Lifecycle Hooks 后，提炼并内化了四项最高价值机制：

### 1. 个人模式 vs 公司内部模式（必选 / 可选阶段裁剪）
通过 `profile.toml` 中的 `[workflow]` 区分场景，避免“个人小需求嫌太重、公司上线嫌太松”：

| 维度 | `mode = "personal"`（个人开发） | `mode = "enterprise"`（公司内部研发） | `mode = "custom"`（按项目定制） |
| :--- | :--- | :--- | :--- |
| **必选阶段（不可 `--skip`）** | `G1` → `G3` → `G4` → `P5` → `P8` | `G1` → `G2` → `G3` → `G4` → `P5` → `P6` → `P7` → `P8` | 自由配置 `required_stages` |
| **可选阶段（可 `--skip` 审计放行）** | `G2`、`P6`、`P7`、`P11` | `P11` | 自由配置 `optional_stages` |
| **人工确认闸门** | `G1`、`P8` | `G1`、`G2`、`P8` | 自由配置 `approval_stages` |
| **默认发布/CI Provider** | `github` 或 `local`（纯本地无远端 CI） | `gitlab` / `jenkins` / `github` / `custom` | 任意内置或自定义命令 |
| **账本存放建议** | 仓库内 `.okf-flow/`（`.gitignore`） | 仓库外 `OKF_FLOW_ROOT=~/.okf-flow/workspaces/<repo>` | 自由指定 |

### 2. 需求完整度自动核对（AC Traceability Matrix，借鉴 `OpenSpec` / `spec-kit` / `PR-Agent`）
- 在 `G1` / `G2` 中以编号列出验收标准（`- [ ] AC-01: ...`、`- [ ] AC-02: ...`）；
- `okf_flow.py verify-spec` 与 `P5`/`P7`/`P8` 阶段的 `check` **自动逐条比对**：若任何 `AC-xx` 在 `p5-review.md` 或 `p7-verify.md` 中遗漏（`UNMAPPED`）或未通过（`GAP`），门禁直接返回退出码 `1` 阻断流转；
- 发布时 `release pr` 自动把完整的 **AC 需求核对矩阵表格** 写入 PR/MR 描述，并与 `assets/ci/` 中的云端门禁模板联动。

### 3. 多平台发布与 CI 引擎（不绑定 GitHub）
`okf_flow.py release <plan|tag|watch|pr>`（保留 `gh-release` 兼容别名）支持 5 类 Provider：
- **`github`**：GitHub + GitHub Actions（`gh run watch --exit-status` + `gh pr create`）；
- **`gitlab`**：公司内网 GitLab + GitLab CI（`glab ci status --live` + `glab mr create`）；
- **`jenkins`**：企业 Jenkins（通过 `watch_command` / `pr_command` 驱动）；
- **`local`**：个人纯本地开发（本地打标、生成 `release-summary.md`，零远端依赖）；
- **`custom`**：Gitee / 阿里云效 / Coding / 内部平台（配置 `tag_command` / `watch_command` / `pr_command` 模板即可接入）。

### 4. 宿主 Lifecycle Hook 硬拦截（借鉴 Claude Code `PreToolUse` / `Stop` Hooks）
- `okf_flow.py init-hooks --write` 一键生成 `.claude/settings.local.json` Hook 配置；
- `okf_flow.py hook-eval PreToolUse` 监听工具调用 JSON：非 `G3/G4` 改业务代码、执行 `git commit/push --no-verify`、强推或直推受保护分支（`main`/`master`/`release`/`prod`）、非 `P8` 创建 Tag/PR/MR 时，直接返回退出码 `2` 拦截；
- `okf_flow.py hook-eval Stop` 在 `G4`/`P5`/`P7`/`P8` 阶段检查未闭合门禁与漏掉的 `AC-xx`，防止 Agent 提前宣称“已完成”。

---

## 七、安全与工程护栏（代码级硬约束）

1. **只读阶段写保护**：`guard edit_code` 在 `G1`、`G2`、`P5`、`O1`、`O2` 返回退出码 `1`（阻断）。
2. **只读 SQL 强校验**：`guard db_query --sql "..."` 仅放行单条 `SELECT` / `WITH ... SELECT` / `EXPLAIN` / `SHOW` / `DESCRIBE`，直接拒绝任何 `INSERT`/`UPDATE`/`DELETE`/`DROP`/`ALTER`/`TRUNCATE`/`GRANT` 及分号多语句注入。
3. **产物安全扫描**：每次 `check` 与 `advance` 自动扫描当前阶段产物，拦截硬编码 API Key / Token / 私钥、Prompt Injection 片段以及未填写的 `<!-- TODO -->` 占位符。
4. **人工确认闸门**：`G1→G2`、`G2→G3`、`P8→done` 默认要求 `--approved`，杜绝 Agent 未经确认擅自开工或发版。

---

## 八、分阶段演进路线

- **Phase 1（已完成 v0.1–v0.3）**：零依赖 `okf_flow.py` 状态机 CLI、双轨 11 个 OKF 阶段 Playbook、4 套语言预设、个人/公司双模式、AC 需求完整度门禁、多平台发布引擎、宿主 Hook 硬拦截、跨工具全局项目注册表（`~/.okf-flow/registry.toml`）、`projects`/`finish`/`clean` 与 `board`（终端 + 单文件静态 HTML 看板）。
- **Phase 2（已完成核心引擎 v0.4）**：单项目多 Flow 模板（`development` / `development-lite` / `debug` / `sql-delivery` + `.okf-flow/flows/*.toml` 自定义 SOP 步骤序列）、L0–L3 风险分级选模（含 SQL/migration 自动升格）、5 种阶段门禁态（`manual`/`conditional`/`on_demand`/`auto`/`deploy_verify` + `when` 条件触发）、`requires` 能力与环境变量脱敏预检（`doctor`）；后续按具体公司环境补插 `P5/P6/P7` 适配器。
- **Phase 3（已完成 v0.5：`okf-flow ui` 本机只读控制台与分层变量中心）**：纯 Python 3.9+ 标准库 `ThreadingHTTPServer` 托管模块化静态前端（零 Node.js 运行时依赖，默认 `127.0.0.1:8765`，严格只读 405 + 回环 Host 防护 + 路径/符号链接越界拦截 + 双重密钥脱敏），一站式交付「4 列零横滚流程看板与产物抽屉预览 + 柔和档位项目遥测卡与三栏配置总览（能力实时绿红徽标 + 生效变量预览）+ 统一『变量与能力』中心（`project > global (~/.okf-flow/vars.toml) > builtin + $ENV`）」。
- **Phase 4（已完成 v0.6：宿主无关多 Worker Swarm 共享黑板与 Brief 协议）**：不重造宿主调度运行时，新增零依赖 `okf_flow.py swarm plan|status|claim|post|complete`（`fcntl` 文件锁防重复认领、`--from-spec` 按 `[[modules]]`/`AC-xx` 自动分片、生成面向 Antigravity `/swarm` / Claude Code / Codex / ZCode 的角色隔离 `briefs/*.md` 与公共 `board.md`），并在 `okf-flow ui` 看板卡片与详情抽屉实时呈现分片进度与阻塞流。后续按具体公司环境补插 `P5/P6/P7` 适配器与 `okf-graph` 嵌入视图。
