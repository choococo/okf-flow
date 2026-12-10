---
name: flow-review
description: >
  Execute P5 Independent Review in an isolated context: compare git diff against
  base_branch (e.g. release) and g2-spec.md, run configured review hooks and
  language checklists (Python/Java/Go/TypeScript), and record verdict in p5-review.md (/flow-review).
argument-hint: "[--run RUN_ID]"
license: MIT
metadata:
  version: "0.2.0"
  author: "okf-ecosystem"
---

# /flow-review — P5 Isolated-Context Independent Review

## Core Rule: Context Isolation

**Never let the same conversation that wrote G3 code review itself without isolation.**
When supported by your host agent, spawn a **fresh read-only subagent** (e.g. `research` subagent) whose prompt contains ONLY:
1. `runs/<run-id>/g2-spec.md` (intended design, contract, and risk list)
2. `git diff <base_branch>..HEAD` (excluding `reviewer_ignore` paths from `profile.toml`)
3. Language review checklist from `okf_flow.py next --json` (`language_guidance`)
4. Output of `[hooks.review].command` if configured in `profile.toml`
5. Any OKF historical gotchas recalled via `--for-path` on changed files

## Workflow

1. Resolve `<flow-script>` (`../okf-flow/scripts/okf_flow.py`).
2. Confirm active run is at `P5` and fetch `base_branch` + checklists via:
   ```bash
   python3 "<flow-script>" next --json
   ```
3. Run external review tool hook if `[hooks.review].command` is configured.
4. Perform isolated review against `g2-spec.md` and `git diff <base_branch>..HEAD` (for fullstack runs, explicitly verify backend API vs frontend consumer vs G2 contract).
5. Write findings to `p5-review.md` including the **AC Requirement Completeness Matrix** (mapping every `AC-xx` from `g1-scope.md`/`g2-spec.md` to `PASS` / `GAP` / `N/A`), classify issues as **Blocker / Major / Minor**, and give a clear verdict (`PASS` or `REWORK`).
6. Run `okf_flow.py verify-spec --stage P5` and `okf_flow.py check`:
   - If `PASS` (zero unmapped/GAP ACs and zero unresolved Blockers): `okf_flow.py advance` (or `advance --auto-skip-optional` in `personal` mode to jump straight to `P8`).
   - If `REWORK`: `okf_flow.py advance --to G3 --note "P5 review findings"` (do NOT edit code inside `P5`).
