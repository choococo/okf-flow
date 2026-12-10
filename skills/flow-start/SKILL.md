---
name: flow-start
description: >
  Initialize an okf-flow project profile (Python/Java/Go/TypeScript; backend/frontend/fullstack)
  or start a new structured dev run at stage G1 with OKF knowledge recall. Use when starting
  a new feature/fix task or onboarding a repo to okf-flow (/flow-start).
argument-hint: "<task-slug> [--title '...'] [--stack backend|frontend|fullstack] [--lang python]"
license: MIT
metadata:
  version: "0.1.0"
  author: "okf-ecosystem"
---

# /flow-start — Start Structured Dev Run (G1)

## Workflow

1. Resolve `<flow-script>` (`../okf-flow/scripts/okf_flow.py` relative to this skill).
2. Check if `.okf-flow/profile.toml` (or `$OKF_FLOW_ROOT/profile.toml`) exists:
   - If missing, ask the user which setup they prefer before initializing:
     - **Workflow mode**: `personal` (lean, optional G2/P6/P7) vs `enterprise` (full G1–P8 gates)
     - **Knowledge mode**:
       1. **Standalone** (default, `.okf-flow/` ledger only — zero extra setup):
          ```bash
          python3 "<flow-script>" init-profile --mode personal --stack backend --lang python
          ```
       2. **Full OKF Brain Loop** (`--with-brain`, initializes `docs/brain/` and binds `okf_brain`):
          - If `okf-skill` is not installed yet, ask the user whether to pass `--install-okf-skill` to auto-install `okf-skill` (or stay offline using the built-in OKF v0.3 brain fallback):
          ```bash
          python3 "<flow-script>" init-profile --mode enterprise --stack backend --lang python --with-brain [--install-okf-skill]
          ```
   - Remind the user to keep `.okf-flow/` in `.gitignore` (or use `OKF_FLOW_ROOT` outside company repos).
3. Start the new run at `G1`:
   ```bash
   python3 "<flow-script>" start <slug> --title "<Task Title>" --json
   ```
4. Load the G1 briefing:
   ```bash
   python3 "<flow-script>" next
   ```
5. **OKF Knowledge Recall**: Locate relevant source files, and if `okf_brain` is configured in `profile.toml`, run `okf-memory recall --for-path <file>` or `okf_check.py search <brain> --for-path <file>` to pull historical gotchas and rules into `g1-scope.md`.
6. Complete `g1-scope.md` (with `AC-01`, `AC-02`... acceptance criteria; no code edits allowed!), present scope and open questions to the user, and wait for user approval before advancing to `G2` (or `G3` in `personal` mode).
