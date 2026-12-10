---
name: flow-debug
description: >
  Run a read-only incident or bug investigation (O1 Evidence -> O2 Conclusion)
  with strict write protection and read-only SQL guards. Supports one-command
  `promote` into a dev run (G1) when code changes are confirmed (/flow-debug).
argument-hint: "<issue-slug> [--title '...'] [--promote]"
license: MIT
metadata:
  version: "0.1.0"
  author: "okf-ecosystem"
---

# /flow-debug — Read-Only Investigation Track (O1 -> O2)

## Core Rule: Evidence First, Zero Code Edits

In `O1` and `O2`, `guard edit_code` blocks all source modifications. Gather facts first before forming root-cause conclusions.

## Workflow

1. Resolve `<flow-script>` (`../okf-flow/scripts/okf_flow.py`).
2. Start a read-only debug run (or resume an existing one):
   ```bash
   python3 "<flow-script>" start <slug> --track debug --title "<Issue Summary>" --json
   python3 "<flow-script>" next
   ```
3. **O1 Evidence (`o1-evidence.md`)**:
   - Collect logs, stack traces, metrics, and read-only code pointers (`code_refs`).
   - Validate every database query first via:
     ```bash
     python3 "<flow-script>" guard db_query --sql "<SQL>"
     ```
   - Advance to `O2` once `okf_flow.py check` passes.
4. **O2 Conclusion (`o2-conclusion.md`)**:
   - Document verified root cause, blast radius, recommended actions, and human-runnable read-only verification SQL.
   - Decision branch:
     - **Requires code fix**: run `python3 "<flow-script>" promote` to upgrade into `dev/G1` with automatic `[[o1-evidence]]` and `[[o2-conclusion]]` wiki-links.
     - **No code change needed**: run `okf_flow.py advance` (`DONE`) and `okf_flow.py distill` to preserve lessons in OKF `gotchas/`.
