# Stage Contracts Reference

Every stage in `okf-flow` enforces an explicit contract verified by `scripts/okf_flow.py`.

## Dev Track (`G1 -> G2 -> G3 -> G4 -> P5 -> P6 -> P7 -> P8 -> [P11] -> DONE`)

| Stage | Artifact | Needs | Allowed Next | Code Edit | Approval Gate |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `G1` | `g1-scope.md` | — | `G2` | No | Yes (`--approved`) |
| `G2` | `g2-spec.md` | `g1-scope.md` | `G3`, `G1` | No | Yes (`--approved`) |
| `G3` | `g3-walkthrough.md` | `g2-spec.md` | `G4`, `G2` | Yes | No |
| `G4` | `g4-test.md` | `g3-walkthrough.md` | `P5`, `G3` | Yes | No |
| `P5` | `p5-review.md` | `g2-spec.md`, `g4-test.md` | `P6`, `G3` | No | No |
| `P6` | `p6-test-plan.md` | `p5-review.md` | `P7`, `G3` | No | No |
| `P7` | `p7-verify.md` | `p6-test-plan.md` | `P8`, `G3` | No | No |
| `P8` | `p8-release.md` | `p7-verify.md` | `DONE`, `P11` | No | Yes (`--approved`) |
| `P11` | `p11-observe.md` | `p8-release.md` | `DONE` | No | No |

## Debug Track (`O1 -> O2 -> DONE` or `promote -> dev/G1`)

| Stage | Artifact | Needs | Allowed Next | Code Edit |
| :--- | :--- | :--- | :--- | :---: |
| `O1` | `o1-evidence.md` | — | `O2` | No |
| `O2` | `o2-conclusion.md` | `o1-evidence.md` | `DONE` (or `promote` -> `G1`) | No |

## Gate Rules (`okf_flow.py check`)

1. Prerequisite files in `needs` must exist in `runs/<run-id>/`.
2. Current stage artifact must exist with OKF YAML frontmatter (`type`, `stage`, `updated_at`).
3. No unfilled `<!-- TODO` markers and minimum substantive body content (>= 30 chars).
4. Zero security violations (AWS/GitHub/OpenAI keys, private keys, hardcoded passwords, prompt injection, or `curl|sh`).
