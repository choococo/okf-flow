---
name: flow-next
description: >
  Display the current okf-flow stage playbook, language guidance, and DoD status,
  run deterministic gate checks, and safely advance (or rework) the active run.
  Use for checking current task progress or moving to the next stage (/flow-next).
argument-hint: "[--advance] [--to STAGE] [--approved]"
license: MIT
metadata:
  version: "0.1.0"
  author: "okf-ecosystem"
---

# /flow-next — Progressive Stage Guidance & Gate Advance

## Workflow

1. Resolve `<flow-script>` (`../okf-flow/scripts/okf_flow.py` relative to this skill).
2. Inspect current stage briefing and DoD:
   ```bash
   python3 "<flow-script>" next
   ```
3. Execute ONLY the responsibilities permitted by the current stage playbook (never cross stage boundaries):
   - In `G3`/`G4`: verify `guard edit_code` passes; in `G4` run language lint/compile/test commands (`check --run-cmd`).
   - In `P5`: delegate to `/flow-review` using an isolated reviewer context.
   - In `P6`: validate every test-DB query with `guard db_query --sql "..."`.
   - In `P8`: delegate to `/flow-release`.
4. Verify the stage gate before advancing:
   ```bash
   python3 "<flow-script>" check --json
   ```
5. Advance safely:
   - For human-gated stages (`G1 -> G2`, `G2 -> G3`, `P8 -> DONE/P11`), present the completed artifact summary and ask the user for explicit approval **before** running:
     ```bash
     python3 "<flow-script>" advance --approved
     ```
   - For non-gated stages, run `advance` directly once `check` passes.
   - For rework from `P5`/`P7` back to `G3`, run `advance --to G3 --note "<reason>"`.
