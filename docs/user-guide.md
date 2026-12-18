# okf-flow 使用手册（User Guide）

> 这份手册回答最常问的 3 个实操问题：**要不要先用 `okf-skill`？个人项目和公司项目分别怎么用？日常每个阶段实际敲什么命令 / 斜杠命令？**

---

## 一、先理清：`okf-flow` 和 `okf-skill` 是什么关系？要不要先初始化 OKF 目录？

**一句话结论：`okf-flow` 可以 100% 独立开箱即用，不需要先装或先跑 `okf-skill`；但配合 `okf-skill` 使用能打通“开发完自动沉淀长期知识”的完整闭环。**

两者的职责分工非常干净：

| 工具 | 管什么 | 目录放哪 | 是否进业务 Git 仓 |
| :--- | :--- | :--- | :---: |
| **`okf-flow`（本工具）** | **动态研发过程账本**（每次需求/排障的 G1–P8 / O1–O2 产物、AC 验收矩阵、CI/PR 状态） | 本项目 `.okf-flow/`（个人）或 `~/.okf-flow/workspaces/<repo>/`（公司） | **否**（`.gitignore` 或放仓外） |
| **`okf-skill`（可选搭档）** | **项目长期知识大脑**（架构 ADR、接口规范、历史踩坑 `gotchas/`、团队约定） | 项目内 `docs/brain/`（由 `/okf-init` 创建） | **是**（随项目共享） |

- **只用 `okf-flow`（零前置依赖）**：执行 `init-profile` 和 `start` 时，`okf_flow.py` 会**自动初始化自己的 OKF 账本目录**（自带 `index.md`、`profile.toml`、`runs/<run-id>/`），直接就能走完整研发工作流。
- **组合使用 `okf-skill` + `okf-flow`（一键可选、缺了可自动安装）**：
  - 安装技能时：加上 `--with-okf-skill`（`./install.sh --target all --scope global --with-okf-skill`），若本机没装 `okf-skill` 会自动安装；
  - 初始化项目时：传 `--with-brain`（如 `okf_flow.py init-profile --with-brain --install-okf-skill`）或单独执行 `okf_flow.py setup-brain --install-okf-skill`：
    1. 本机已装 `okf-skill` / `okf-memory` → 直接调用它初始化 `docs/brain/` 并写入 `profile.toml`；
    2. 本机未装且传入 `--install-okf-skill` → 自动安装 `okf-skill` 再初始化；
    3. 公司内网断外网/不安装 `okf-skill` → 自动回退用内置纯标准库生成完全符合 OKF v0.3 的最小 `docs/brain/` 骨架，绝不卡死！
  - 在聊天里调用 `/flow-start` 时，Agent 也会主动让你选择“独立模式”还是“完整 OKF 闭环模式”，缺 `okf-skill` 时经你确认后再自动安装。

---

## 二、安装到本机 Agent（一次安装，跨仓库复用）

```bash
cd /path/to/okf-flow

# 安装到本机所有主流 Agent（Claude Code / Codex / Antigravity / WorkBuddy / CodeBuddy / ZCode）
./install.sh --target all --scope global

# 或只装到指定宿主（例如 antigravity / claude / codex）
./install.sh --target claude --scope global
```

安装完成后，你在**任意业务仓库**里都能直接使用 6 个斜杠命令：
- `/okf-flow` — 查看状态、阶段守卫与总控协议
- `/flow-start` — 初始化项目 Profile 或启动新开发任务（`G1`）
- `/flow-next` — 查看当前阶段 Playbook / DoD、跑门禁并推进
- `/flow-review` — 启动隔离上下文 **P5 独立评审** + AC 需求完整度核对
- `/flow-release` — 执行 **P8 多平台发布流水线**（Tag / CI / PR or MR）+ OKF 蒸馏
- `/flow-debug` — 启动只读排查线（`O1 取证 → O2 结论`），需要改代码时 `promote` 升级为 `dev`

---

## 三、场景 1：个人项目快速开发（`mode = personal`）

特点：**节奏快、不搞形式主义**——必选 `G1 → G3 → G4 → P5 → P8`，自动跳过 `G2` 方案书、`P6` 测库、`P7` 测服与 `P11` 线上观察（遇到大改动随时可以不跳过）。

```bash
FLOW="python3 /path/to/okf-flow/skills/okf-flow/scripts/okf_flow.py"

# 1. 初始化个人项目配置（纯本地用 --provider local；托管在 GitHub 用 --provider github）
$FLOW init-profile --mode personal --provider github --stack backend --lang python
echo ".okf-flow/" >> .gitignore

# 2. 启动一个新需求（自动生成 .okf-flow/runs/YYYY-MM-DD-add-retry/g1-scope.md）
$FLOW start add-retry --title "给外部请求增加指数退避重试"

# 3. 查看 G1 要做什么（填写 g1-scope.md，列出 AC-01、AC-02 验收标准）
$FLOW next
$FLOW check

# 4. 确认需求范围后，跳过可选 G2 直接进 G3 编码
$FLOW advance --approved --auto-skip-optional

# 5. G3 写完代码并补全 g3-walkthrough.md -> 推进到 G4 单测验收
$FLOW advance

# 6. G4 自动执行语言预设里的 lint + format_check + test（Python 自动跑 ruff + pytest）
$FLOW check --run-cmd
$FLOW advance

# 7. P5 独立上下文评审（推荐让 AI 用 /flow-review 起新 Subagent 审），逐条核对 AC-01/AC-02
$FLOW verify-spec --stage P5
# 全部 PASS 后，跳过可选 P6/P7 直接进 P8 发布（有缺陷则 advance --to G3 返工）
$FLOW advance --auto-skip-optional

# 8. P8 发布（先 dry-run 看计划，确认后 --execute）
$FLOW release plan
$FLOW release tag --execute
$FLOW release watch --execute
$FLOW release pr --execute

# 9. 归档完成
$FLOW advance --approved
```

> **对话里更简单**：直接和 Agent 说 `/flow-start add-retry`，之后每步说“继续 `/flow-next`”，Agent 会自动调 CLI、写产物、卡门禁，只在 `G1` 和 `P8` 停下来等你点头确认。

---

## 四、场景 2：公司内部项目严控开发（`mode = enterprise`）

特点：**G1–P8 全阶段必选（不可跳过）+ 账本完全放仓库外零污染公司 Git + 适配 GitLab / Jenkins / 测库 / 测服**。

```bash
# 0. 把账本放到公司仓库外面（彻底避免误提交公司仓库！）
export OKF_FLOW_ROOT="$HOME/.okf-flow/workspaces/corp-order-service"
FLOW="python3 /path/to/okf-flow/skills/okf-flow/scripts/okf_flow.py"

# 1. 初始化公司项目 Profile（支持多语言：可重复传 --lang python --lang java --lang go --lang typescript）
$FLOW init-profile \
  --mode enterprise \
  --provider gitlab \
  --stack backend \
  --lang python \
  --base-branch release \
  --okf-brain docs/brain

# 2. 按需编辑 $OKF_FLOW_ROOT/profile.toml，填上公司自己的钩子命令：
#    - [hooks.review].command      基于 release..HEAD 的内部代码审查工具
#    - [hooks.test_data].command   测库只读查询命令/MCP
#    - [hooks.verify].command      测服接口验收脚本 & log_command 查日志命令
#    - [release]                   若用 Jenkins 或内部发布系统，改 provider="jenkins"/"custom"

# 3. 完整走完严控链路：
#    G1(需求+AC) --人工确认--> G2(方案+契约) --人工确认--> G3(编码) -> G4(单测)
#    -> P5(基于 release 独立评审 + AC 全覆盖) -> P6(只读查测库造脱敏方案)
#    -> P7(测服接口+查日志验证) -> P8(打 Tag + 追踪 GitLab/Jenkins CI + 提 MR) --人工确认--> DONE / P11
$FLOW start order-timeout --title "优化订单超时释放库存"
```

**公司场景必用安全守卫**：
```bash
# 查测试库前必须校验 SQL 只读性（拦截 INSERT/UPDATE/DELETE/DROP/多语句）
$FLOW guard db_query --sql "SELECT id, status FROM orders WHERE id = 1001 LIMIT 5"

# 校验分支名与 Conventional Commits 提交规范
$FLOW guard branch
$FLOW guard commit --msg "fix(order): release stock on timeout"
```

---

## 五、场景 3：线上 / 测服问题只读排查（`/flow-debug`）

遇到线上报错时，**最怕 AI 还没搞清根因就顺手乱改代码**。用只读排查线彻底锁死写权限：

```bash
# 1. 启动只读排查任务（进入 O1，guard edit_code 强制禁止改代码）
$FLOW start pay-502 --track debug --title "排查支付回调 502 异常"

# 2. O1 只收集日志、Trace、只读 SQL 证据 -> 推进到 O2 输出根因与核对 SQL
$FLOW advance

# 3. 决策分叉：
#    - 如果只是配置/脏数据问题，无需改代码 -> 结单并蒸馏进 OKF gotchas/
$FLOW advance
$FLOW distill --write-journal
#    - 如果确认需要改代码修复 -> 一键升级为开发任务（自动进入 dev/G1 并双链 [[o1-evidence]] & [[o2-conclusion]]）
$FLOW promote
```

---

## 六、场景 4：开启本地硬拦截 Hook（防 AI 绕过检查）

不想靠 Prompt 嘴上叮嘱 AI“别在 G1 改代码 / 别用 `--no-verify` / 记得符合提交规范”？一键装上硬拦截：

```bash
# 同时写入 Claude Code 宿主 Hook (.claude/settings.local.json) 与 Git commit-msg Hook
$FLOW init-hooks --write --install-git-hooks
```

开启后自动生效：
- 非 `G3/G4` 阶段试图 `Edit/Write` 业务源码 → 直接返回退出码 `2` 拦截（仍放行写 `.okf-flow/` 阶段文档）；
- 执行 `git commit --no-verify`、不符合 Conventional Commits 的 `git commit -m`、强推 `main/release`、或非 `P8` 打 Tag/提 PR → 直接拦截；
- 在 `G4/P5/P7/P8` 阶段门禁或 `AC-xx` 未通过就试图结束对话（`Stop`） → 直接拦住要求补齐。

---

## 七、与 `okf-skill` 联动闭环速查

```bash
# 第 1 步（只需一次，使用 okf-skill）：为项目建长期知识大脑
/okf-init docs/brain --preset project

# 第 2 步：在 okf-flow 的 profile.toml 关联该目录
# okf_brain = "docs/brain"

# 第 3 步：每次 P8 发布或 O2 排查完成后，一键将本轮摘要写入项目大脑日志
$FLOW distill --write-journal

# 第 4 步（可选）：运行 /okf-update 把高价值踩坑升格为正式 gotchas/*.md 并绑定 code_refs
# 下次修改同一模块代码时，G1/P5 会自动召回这些历史经验！
```

---

## 八、多仓库 / 多 AI 工具全局看板与任务清理

不管你在 **Codex、Antigravity、ZCode、Claude Code、Cursor 还是 `dsh` 终端**里开任务，`okf_flow.py` 都会自动把仓库登记到全局注册表 `~/.okf-flow/registry.toml`（可用 `OKF_FLOW_REGISTRY` 覆盖），一条命令总览所有仓库进度：

```bash
# 查看已登记的全部项目及在办/卡住/只读数量
$FLOW projects

# 清理已经不存在的废弃项目登记
$FLOW projects --prune

# 在终端查看跨项目阶段看板（默认超过 24h 未更新标为 STUCK）
$FLOW board
$FLOW board --project mall-be --stale-hours 12

# 生成零依赖单文件静态 HTML 看板并在浏览器打开（支持搜索、项目/阶段筛选、卡住告警条与一键复制命令）
$FLOW board --open
$FLOW board --html ~/.okf-flow/board.html

# 显式结束不再推进的任务（如只读排查结单或废弃分支），并安全归档到 archive/
$FLOW finish --run <run-id> --status cancelled --reason "需求变更"
$FLOW clean --closed              # 默认 dry-run 预览
$FLOW clean --closed --execute    # 真正归档到 .okf-flow/archive/
```

---

## 九、多 Flow 模板、L0–L3 自动选模与 `doctor` 能力预检

```bash
# 查看所有内置 + 项目自定义（.okf-flow/flows/*.toml）流程与门禁类型
$FLOW flows
$FLOW flows --show sql-delivery

# 按变更风险分级预演选模（L0/L1 默认走 development-lite；命中 SQL/migration 时自动升格 development）
$FLOW flows --recommend --risk L1
$FLOW start fix-typo --risk L1 --title "修复提示文案"

# 启动专项 SOP（自定义步骤序列，例如统计口径与 SQL 交付）
$FLOW start gmv-check --flow sql-delivery --title "核对大促 GMV 统计口径"

# 预检当前项目或指定 Flow 的依赖能力（命令与环境变量只报 SET/MISSING，绝不输出明文密钥）
$FLOW doctor
$FLOW doctor --flow sql-delivery
```

---

## 十、本机只读 Web 控制台（`ui`）

无需安装 Node.js 或构建工具，直接用纯 Python 标准库启动本地只读 Web 控制台（默认仅监听回环地址 `127.0.0.1:8765`）：

```bash
# 启动本地控制台并在浏览器打开（http://127.0.0.1:8765）
$FLOW ui --open

# 自定义端口或仅查看当前仓库
$FLOW ui --port 8765
$FLOW ui --root .okf-flow --port 8766
```

控制台内置三大实时视图（所有 HTTP 写入方法一律返回 `405`，环境变量与敏感变量严格脱敏，状态推进仍由 CLI/Agent 门禁控制）：
1. **流程看板（`#/board`）**：4 列零横滚阶段看板、KPI 筛选、阶段条、列表视图切换、搜索（快捷键 `/`）、30s 自动刷新、**Swarm 多 Worker 进度徽标**，以及侧滑详情抽屉（支持直接预览 `run.md` / `g1-scope.md` / `g2-spec.md` / `p5-review.md` / `swarm/board.md` / `swarm/briefs/*.md` 并一键复制 CLI 推进命令）。
2. **配置总览（`#/overview`）**：跨项目柔和档位遥测卡片 + 三栏主从视图（流程列表 → 竖向步骤轨道与 5 态门禁 / `when` 徽标 → 配置详情 / 能力实时绿红状态 / 生效变量预览 / 原始 TOML / 脱敏 `profile.toml` + L0–L3 风险路由表）；点击任意能力胶囊可一键跳转并高亮定位到变量与能力中心。
3. **变量与能力（`#/capabilities`）**：合并展示 `doctor` 能力预检（按流程过滤与 `okf_brain` 状态检测）及 **四层分层变量中心**（支持按 `project / global / builtin / env` 作用域筛选与 `/` 快捷键检索，绝不展示任何明文密钥）。

---

## 十一、分层变量中心（`[vars]` 与 `~/.okf-flow/vars.toml`）

多仓库日常开发经常需要区分“全局默认”和“单项目覆盖”（如 `okf_brain`、`test_cmd`、`lint_cmd`、`node_version`、`staging_url`）。`okf-flow` 提供四层确定性变量叠加（优先级从高到低）：

> **项目 `[vars]`（`profile.toml`） > 全局 `[vars]`（`~/.okf-flow/vars.toml`） > 内置 Profile 字段（`builtin`） + `$ENV` 环境变量引用**

```toml
# 1. 全局默认：~/.okf-flow/vars.toml（可用 OKF_FLOW_VARS 覆盖路径）
[vars]
okf_brain = "/Users/you/.okf-profile"
github_org = "your-org"
python_runner = "uv run"
```

```toml
# 2. 单项目覆盖：.okf-flow/profile.toml
[vars]
service_name = "order-api"
test_cmd = "uv run pytest -q"
lint_cmd = "uv run ruff check . && uv run ruff format --check ."
db_ref = "$TEST_DB_DSN"    # 仅存 $ENV 引用名，UI/API 仅报 SET/MISSING，绝不泄露明文
```

- **安全脱敏铁律**：任何含 `token / secret / password / api_key / dsn / credential / cookie / auth` 的键名、常见 Token 格式值（如 `ghp_`、`sk-`、`AKIA`、`Bearer`）以及所有 `$ENV` 引用值在 `doctor` 与 `ui` 中均强制脱敏为 `***REDACTED***` 或仅显示引用状态。

---

## 十二、多 Worker Swarm 共享黑板与 Brief 协同（`swarm`）

当一个复杂需求需要在 **Antigravity `/swarm`、Claude Code Subagents / Agent Teams、Codex 或 ZCode** 里拆分给多个并行 Agent 同时开发时，**不要靠零散私聊传话**——直接用 `okf_flow.py swarm` 在当前任务下建立共享黑板与隔离 Brief：

```bash
# 1. 规划并行分片（可手动指定 id[:role[:scope]]，或 --from-spec 从 [[modules]] / AC-xx 自动派生）
$FLOW swarm plan \
  --task "api:author:src/api/*" \
  --task "ui:author:src/ui/*" \
  --with-verifier \
  --with-reviewer

# 或直接按 G1/G2 里的 AC-01/AC-02 或 profile [[modules]] 自动分片：
$FLOW swarm plan --from-spec --with-reviewer
```

执行后会在 `.okf-flow/runs/<run-id>/swarm/` 下生成：
- **`board.md`**：所有人与 Agent 共读的公开黑板（分片状态表 + 按时间追加的交接/决策/阻塞流）；
- **`tasks.json`**：带 `fcntl` 文件锁保护的结构化分片状态文件（防并发踩踏与重复认领）；
- **`briefs/<task-id>.md`**：可直接复制给各宿主 Worker 的标准任务书（`author` 建议独立工作区 `workspace: "share"` / `git worktree`、`reviewer`/`verifier` 强制只读 `inherit`，并自带 `okf-memory` 防冲突写入约束）。

各 Worker 在推进过程中只需执行 3 条标准命令：

```bash
# 2. 认领分片（已被他人认领时默认返回退出码 1 防冲突，除非 --force）
$FLOW swarm claim api --worker author-1 --worktree /path/to/wt-api

# 3. 公开汇报交接、决策或阻塞（--kind blocker 会自动把分片标为 blocked）
$FLOW swarm post --worker author-1 --task api --kind handoff --message "订单接口与单测就绪，UI 可联调"
$FLOW swarm post --worker author-2 --task ui --kind blocker --message "等待 /api/orders 响应字段确认"

# 4. 标记分片完成（全部分片完成时自动在 run.md 记录 ready for P5 review）
$FLOW swarm complete api --worker author-1 --summary "完成订单 API 与 12 项单测" --artifact src/api/orders.py

# 5. 随时查看整体进度（也可在 `okf-flow ui` 的看板卡片与详情抽屉实时查看）
$FLOW swarm status
```

> **生态分工**：`okf-flow` 负责跨宿主的多 Worker 分片台账与阶段门禁，`okf-memory` 负责多 Worker 共享且防冲突（`ConflictCandidate`）的集体大脑，`okf-harness` 通过 MCP / A2A 提供专业混合检索——无需另起炉灶维护单独的调度框架。
