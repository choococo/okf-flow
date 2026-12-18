# Changelog

All notable changes to **okf-flow** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.0] - 2026-12-18

### Added
- **Host-agnostic Multi-Worker Swarm Blackboard (`okf_flow.py swarm`)**:
  - `swarm plan`: scaffold sharded worker slices under `.okf-flow/runs/<run-id>/swarm/` (`tasks.json`, shared `board.md`, and copy-paste-ready `briefs/*.md`) via explicit `--task id[:role[:scope]]` or `--from-spec` (auto-deriving slices from `profile.toml` `[[modules]]` or `AC-xx` items in `g1-scope.md`/`g2-spec.md`), plus `--with-reviewer` / `--with-verifier` presets.
  - `swarm claim`, `swarm post`, `swarm complete`, and `swarm status`: `fcntl` file-locked, atomic multi-worker coordination with double-claim protection, `info`/`handoff`/`decision`/`blocker` public board logging, and automatic `ready_for_review` ledger recording when all slices finish.
  - Role-aware workspace isolation briefs (`share` / `git worktree` for `author`, strict read-only `inherit` for `reviewer` and `verifier`) compatible with Antigravity `/swarm`, Claude Code Subagents/Teams, Codex, and ZCode.
- **Swarm Visibility in Local Web Console (`okf-flow ui`)**:
  - Compact `Swarm done/total` and blocker badges on Kanban run cards (`/api/board`).
  - Dedicated **Swarm Slices & Shared Blackboard** panel in the Run Detail Drawer (`/api/run`), plus read-only Markdown preview for `swarm/board.md` and `swarm/briefs/*.md`.
- **Layered Variable Center (`[vars]` & `~/.okf-flow/vars.toml`)**:
  - 4-layer precedence evaluation (`project [vars] > global (~/.okf-flow/vars.toml) > builtin + $ENV`) with step/flow usage tracing and strict secret redaction across `/api/overview` and `/api/doctor`.
  - Unified **Variables & Capabilities** tab in `okf-flow ui` with scope filters, `/` search shortcut, and click-to-jump capability highlights from Config Overview.

### Changed
- Upgraded Config Overview project cards to archival-tinted telemetry cards with live ready/missing capability indicators and step `when` badges (removed heavy side accent bars and decorative clipart).
- Updated [docs/user-guide.md](./docs/user-guide.md), [docs/architecture.md](./docs/architecture.md), and [SKILL.md](./skills/okf-flow/SKILL.md) to cover layered `[vars]` and multi-worker `swarm` workflows.

### Security
- Enforced automatic redaction for sensitive variable keys, inline token patterns, and `$ENV` references across `doctor`, `/api/overview`, and `/api/doctor`.
- Added strict containment checks for `swarm/board.md` and `swarm/briefs/*.md` previews in the read-only UI server.

## [0.5.0] - 2026-12-15

### Added
- **Local Read-Only Web Console (`okf_flow.py ui`)**: zero-Node.js pure Python 3.9+ stdlib `ThreadingHTTPServer` serving modular static SPA (`skills/okf-flow/assets/ui/`) on `127.0.0.1:8765`.
- Three live read-only views: 4-phase zero-scroll **Flow Board** with Markdown artifact drawer, 3-column **Config Overview** (flows, vertical step rail, TOML/Profile inspector, L0–L3 risk routing), and **Capabilities & Environment** (`doctor`).
- Read-only JSON APIs: `/api/health`, `/api/board`, `/api/run`, `/api/overview`, `/api/doctor`.

### Security
- Strict read-only enforcement (`405 Method Not Allowed` for all non-`GET`/`HEAD` HTTP methods).
- Loopback `Host` header validation against DNS rebinding, symlink/path-traversal containment, and multiline TOML + env secret redaction.

## [0.4.0] - 2026-12-14

### Added
- **Multi-Flow Template Engine (`okf_flow.py flows`)**: built-in `development`, `development-lite`, `debug`, and `sql-delivery` SOP templates plus project-custom `.okf-flow/flows/*.toml`.
- **L0–L3 Risk-Based Flow Routing**: automatic lean/standard selection via `start --risk` and `flows --recommend`, with automatic escalation when diffs touch SQL or database migrations.
- **5-State Stage Gates & `doctor` Pre-Flight**: `manual`, `conditional`, `on_demand`, `auto`, and `deploy_verify` gates with `when` conditions and redacted CLI/env capability checks.

## [0.3.0] - 2026-12-14

### Added
- **Global Cross-Tool Project Registry (`~/.okf-flow/registry.toml`)**: automatic project tracking across Codex, Antigravity, ZCode, Claude Code, Cursor, and terminal sessions.
- **Cross-Repo Kanban Board & Cleanup (`projects` / `board` / `finish` / `clean`)**: terminal summary, self-contained single-file HTML snapshot (`board --open`), staleness/stuck detection, and safe archive/purge workflow.

## [0.2.0] - 2026-12-11

### Added
- **Personal vs Enterprise Modes**: configurable required/optional/approval stages in `profile.toml`.
- **AC Requirement Completeness Matrix (`verify-spec`)**: automated `AC-xx` traceability checks in P5/P7/P8 and PR summary generation.
- **Multi-Platform Release Pipeline (`release`)**: unified support for `github`, `gitlab`, `jenkins`, `local`, and `custom` providers (preserving `gh-release` alias).
- **Host Lifecycle Hooks & Git Guards (`init-hooks` / `hook-eval` / `guard`)**: Claude Code `PreToolUse`/`Stop` hooks, Conventional Commits check, read-only SQL validation, and `--no-verify` / force-push protection.
- **Optional OKF Brain Setup (`setup-brain` & `--with-okf-skill`)**: automatic `okf-skill` detection/install with offline stdlib fallback.
- Added Ruff CI workflow, [CONTRIBUTING.md](./CONTRIBUTING.md), and [docs/user-guide.md](./docs/user-guide.md).

## [0.1.0] - 2026-12-09

### Added
- Initial zero-dependency OKF-native Agent Coding Workflow engine (`okf_flow.py`), dual-track stage machine (`G1–P11` dev + `O1–O2` read-only debug + `promote`), 4 language presets (`python`, `java`, `go`, `typescript`), `distill`, 6 cross-host Agent Skills, and multi-platform `install.sh`.

[Unreleased]: https://github.com/choococo/okf-flow/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/choococo/okf-flow/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/choococo/okf-flow/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/choococo/okf-flow/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/choococo/okf-flow/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/choococo/okf-flow/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/choococo/okf-flow/commits/main
