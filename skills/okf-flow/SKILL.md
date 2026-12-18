---
name: okf-flow
description: >
  OKF-Native Agent Coding Workflow engine with deterministic stage gates (G1-P8 + O1-O2),
  progressive-disclosure stage playbooks, multi-language presets (Python/Java/Go/TypeScript),
  code-level guardrails, and built-in GitHub Actions release pipeline. Use for structured
  coding workflows, multi-worktree task tracking, code review gates, or /okf-flow.
argument-hint: "[status | next | check | advance | flows | doctor | board | ui | swarm | projects | finish | clean | guard | distill]"
license: MIT
compatibility: >
  Works with Claude Code, Codex, Antigravity, WorkBuddy, CodeBuddy, and ZCode.
  Zero external dependencies; runs via bundled Python 3 stdlib script `scripts/okf_flow.py`.
metadata:
  version: "0.6.0"
  author: "okf-ecosystem"
---

# OKF-Flow — Deterministic Coding Workflow

Operate every engineering task through a deterministic, OKF-backed stage machine so multi-repo and multi-worktree work stays traceable, reviewable, and continuously feeds lessons back into your OKF knowledge base.

## 1. Resolve CLI & Orient First

- Resolve `<flow-script>` as the **absolute path** to `scripts/okf_flow.py` inside this skill's directory.
- Ledger root defaults to `.okf-flow/` (or `$OKF_FLOW_ROOT` / `--root`). Keep `.okf-flow/` out of business repo Git history.
- Always orient in **one command** before acting:
  ```bash
  python3 "<abs-path>/scripts/okf_flow.py" status --json
  python3 "<abs-path>/scripts/okf_flow.py" next
  # Cross-project / cross-tool Kanban board (terminal, static HTML, or live local Web UI):
  python3 "<abs-path>/scripts/okf_flow.py" board
  python3 "<abs-path>/scripts/okf_flow.py" board --open
  python3 "<abs-path>/scripts/okf_flow.py" ui --open
  ```

## 2. Three-Layer Spec Respect (L1 / L2 / L3)

- **L1 (Team repo rules, `AGENTS.md`, project OKF brain)**: Read-only during coding runs; never silently overwrite protected/verified knowledge.
- **L2 (`profile.toml`)**: Holds repo-specific `mode` (`personal` | `enterprise` | `custom`), required/optional stages, `stack`, `languages`, `base_branch`, release `provider` (`github` | `gitlab` | `jenkins` | `local` | `custom`), and stage hooks.
- **L3 (`okf-flow` engine)**: Enforces uniform stage contracts and code-level guardrails.

## 3. Mandatory Guardrails

1. **Progressive disclosure only**: Load ONLY the current stage playbook via `okf_flow.py next`. Do not dump future-stage rules into context prematurely.
2. **Respect write locks**: Before editing code, verify `okf_flow.py guard edit_code` returns exit `0` (only allowed in `G3` and `G4`).
3. **Read-only SQL gate**: Before executing any DB query in `G1`, `P6`, `P7`, `P11`, `O1`, or `O2`, validate SQL with:
   ```bash
   python3 "<abs-path>/scripts/okf_flow.py" guard db_query --sql "<SQL>"
   ```
4. **Requirement Completeness (`verify-spec`)**: Define `AC-01`, `AC-02`... in `g1-scope.md`/`g2-spec.md`; `check` and `verify-spec` block P5/P7/P8 if any AC is unmapped or marked `GAP`.
5. **Host Hook Enforcement (`init-hooks` / `hook-eval`)**: Optionally wire `PreToolUse` and `Stop` hooks to deterministically block `--no-verify`, force-pushes to protected branches, edits outside `G3/G4`, and premature task completion.
6. **Never skip required stages or human approval gates**: `--skip` works ONLY on optional stages declared in `profile.toml`; `approval_stages` always require explicit user confirmation before `--approved`.
7. **Security hygiene**: Never write real API keys, tokens, passwords, or raw PII into run artifacts (`check` scans automatically).

## 4. Host-Agnostic Multi-Worker Swarm Blackboard (`swarm`)

For parallel tasks in Antigravity `/swarm`, Claude Code Subagents/Teams, Codex, or ZCode, coordinate through the shared ledger under `.okf-flow/runs/<run-id>/swarm/` instead of private chatter:

```bash
# Plan sharded slices + generate copy-paste briefs under swarm/briefs/*.md
python3 "<abs-path>/scripts/okf_flow.py" swarm plan --task "api:author:src/api/*" --task "ui:author:src/ui/*" --with-reviewer
# Or derive slices automatically from profile [[modules]] / AC-xx in g1-scope.md:
python3 "<abs-path>/scripts/okf_flow.py" swarm plan --from-spec --with-verifier --with-reviewer
# Workers claim, post handoffs/blockers, and complete atomically (flock-protected):
python3 "<abs-path>/scripts/okf_flow.py" swarm claim api --worker author-1 --worktree /path/to/wt
python3 "<abs-path>/scripts/okf_flow.py" swarm post --worker author-1 --task api --kind handoff --message "API ready"
python3 "<abs-path>/scripts/okf_flow.py" swarm complete api --worker author-1 --summary "Delivered API + tests"
python3 "<abs-path>/scripts/okf_flow.py" swarm status
```

## 5. Companion Slash Commands

- `/flow-start` — Initialize `profile.toml` or start a new `dev` run with OKF knowledge recall.
- `/flow-next` — Load current stage playbook/DoD, run `check`, and advance safely.
- `/flow-review` — Run isolated-context **P5 Independent Review** against `base_branch..HEAD` and `g2-spec.md`.
- `/flow-release` — Run **P8 GitHub Actions Pipeline** (`plan` -> `tag` -> `watch` -> `pr`) + OKF `distill`.
- `/flow-debug` — Run read-only **O1 -> O2** investigation track, with `promote` to `dev` when code changes are needed.
