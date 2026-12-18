# okf-flow

[![CI](https://github.com/choococo/okf-flow/actions/workflows/ci.yml/badge.svg)](https://github.com/choococo/okf-flow/actions/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://docs.astral.sh/ruff/)

**English** | [中文](./README.zh-CN.md)

> **Zero-dependency OKF-Native Agent Coding Workflow & Skills Suite** — Bringing Open Knowledge Format (OKF v0.3) progressive disclosure, layered specs, and deterministic state-machine gates (`G1–P8` + `O1–O2`) to multi-repo, multi-worktree, multi-language software development.

Follows the open [Agent Skills (`agentskills.io`)](https://agentskills.io) standard, requires only Python 3 stdlib, works across **Claude Code, Codex, Antigravity, WorkBuddy, CodeBuddy, and ZCode**, and interoperates natively with `okf-skill` / `okf-memory` / `okf-graph`.

---

## Architecture & Dual-Track Workflow

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/architecture-dark.png">
  <img alt="okf-flow Technical Architecture & Workflow" src="./docs/architecture.png" width="100%">
</picture>

## Local Read-Only Web Console (`okf-flow ui`)

Zero Node.js runtime dependency — run `python3 skills/okf-flow/scripts/okf_flow.py ui --open` to launch the local read-only console (`http://127.0.0.1:8765`) uniting a 4-phase zero-scroll Kanban board, 3-column Config Overview (project telemetry deck + vertical pipeline rail + live capability badges + layered vars), and redacted Variables & Capabilities (`doctor`) center:

| Config Overview (Project Telemetry · Multi-Flow · Live Capabilities & Vars) |
| :---: |
| ![okf-flow UI Config Overview](./docs/ui-overview.png) |

| 4-Phase Kanban Board (Zero Horizontal Scroll) | Variables & Capabilities Center (Layered `[vars]` · Redacted) |
| :---: | :---: |
| ![okf-flow UI Kanban Board](./docs/ui-board.png) | ![okf-flow UI Variables & Capabilities](./docs/ui-capabilities.png) |

## Highlights

- **Dual-track deterministic stage machine**:
  - **Dev track (`dev`)**: `G1 Scope -> G2 Spec -> G3 Code -> G4 Unit Test -> P5 Independent Review -> P6 Test Plan -> P7 Verification -> P8 Release -> (P11 Observe)`
  - **Read-only debug track (`debug`)**: `O1 Evidence -> O2 Conclusion`, with one-command `promote` into a `dev` run linking prior evidence.
- **OKF-native artifacts & knowledge loop**: Every stage playbook and run artifact (`run.md`, `g1-scope.md`, `g2-spec.md`, `p5-review.md`, etc.) is valid OKF v0.3 Markdown with YAML frontmatter, `[[wiki-links]]`, and `code_refs`. Run `distill` at release time to feed durable lessons back into your project's OKF brain.
- **Orthogonal `Language × Stack × Hooks` architecture**:
  - Built-in language presets: **Python (first-class)**, **Java**, **Go**, and **TypeScript**;
  - Works cleanly for **backend**, **frontend**, and **multi-module fullstack** repositories;
  - Project-specific hooks live in `profile.toml` while stage gates remain uniform across repos.
- **Built-in GitHub Actions P8 release pipeline**: `gh-release plan | tag | watch | pr` (safe dry-run by default; validates green CI before opening PRs).
- **Multi-flow templates, L0–L3 risk routing, 5-state gates & capability pre-flight (`flows` / `doctor`)**: Ships with `development`, `development-lite`, `debug`, and custom-step `sql-delivery` SOP (extensible via `.okf-flow/flows/*.toml`); auto-routes low-risk `L0`/`L1` changes to lean delivery and auto-escalates when diffs touch SQL/migrations; enforces `manual`/`conditional`/`on_demand`/`auto`/`deploy_verify` gates and secret-redacted `doctor` checks.
- **Cross-tool global registry, Kanban board & local read-only Web UI (`projects` / `board` / `ui` / `finish` / `clean`)**: Aggregates runs across repos, worktrees, and AI tools (Codex, Antigravity, ZCode, Claude Code, Cursor, terminal) in `~/.okf-flow/registry.toml`; `board --open` exports a single-file HTML snapshot, while `ui --open` starts a zero-Node Python stdlib local read-only Web console (`http://127.0.0.1:8765`) uniting live Kanban + artifact previews, Config Overview (3-column flow/step/TOML explorer), and secret-redacted Variables & Capabilities (`doctor`) center.
- **Host-agnostic multi-worker Swarm blackboard & briefs (`swarm`)**: Coordinates parallel workers across **Antigravity `/swarm`, Claude Code Subagents/Teams, Codex, and ZCode** without reinventing a host scheduler — `swarm plan` (with `--from-spec` AC/module sharding and `--with-reviewer`/`--with-verifier`), `flock`-protected `swarm claim`, shared `swarm/board.md` handoff/blocker posts, `swarm complete`, self-contained `swarm/briefs/*.md`, and live slice progress in `okf-flow ui`.
- **Code-level guardrails**: Blocks advancing with missing artifacts, unfilled `TODO` markers, or leaked secrets; blocks code edits in read-only stages; enforces read-only SQL validation (`SELECT`/`EXPLAIN` only) during test-data sampling and debugging.

---

## Slash Commands

| Command | Skill Path | Purpose |
| :--- | :--- | :--- |
| **`/okf-flow`** | `skills/okf-flow` | Core workflow protocol, ledger status, and guardrails |
| **`/flow-start`** | `skills/flow-start` | Initialize `profile.toml` or start a `dev` run with OKF context recall |
| **`/flow-next`** | `skills/flow-next` | Load current stage playbook & DoD, run gates, and advance safely |
| **`/flow-review`** | `skills/flow-review` | Isolated-context P5 independent review against `base_branch` diff and `g2-spec.md` |
| **`/flow-release`** | `skills/flow-release` | P8 GitHub Actions pipeline (tag, `gh run watch`, `gh pr create`) + knowledge `distill` |
| **`/flow-debug`** | `skills/flow-debug` | Read-only `O1 -> O2` investigation track with `promote` to dev |

---

## Quick Start

```bash
# Install globally across supported agents
./install.sh --target all --scope global

# Run CLI directly (zero external dependencies)
python3 skills/okf-flow/scripts/okf_flow.py init-profile --stack backend --lang python --base-branch release
python3 skills/okf-flow/scripts/okf_flow.py start order-timeout --title "Fix order timeout cancellation"
python3 skills/okf-flow/scripts/okf_flow.py next
python3 skills/okf-flow/scripts/okf_flow.py check
python3 skills/okf-flow/scripts/okf_flow.py advance --approved
python3 skills/okf-flow/scripts/okf_flow.py flows --recommend --risk L1
python3 skills/okf-flow/scripts/okf_flow.py doctor
python3 skills/okf-flow/scripts/okf_flow.py board --open
python3 skills/okf-flow/scripts/okf_flow.py ui --open
```

Run quality checks (`ruff`) and unit tests:

```bash
uvx ruff check .
uvx ruff format --check .
python3 -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](./CONTRIBUTING.md) for Conventional Commits and `pre-commit` guidelines.

See [docs/user-guide.md](./docs/user-guide.md) for the hands-on user guide, [docs/architecture.md](./docs/architecture.md) for the complete architecture design, and [CHANGELOG.md](./CHANGELOG.md) for release history.

## License

MIT
