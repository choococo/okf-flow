## okf-flow Coding Workflow Rule (Auto-Collaboration)

- For non-trivial feature work, bug fixes, or incident investigations in this repo, use `okf-flow` (`scripts/okf_flow.py`) rather than ad-hoc editing.
- Always check `okf_flow.py status` and `okf_flow.py next` before modifying files.
- Never edit source code outside stages `G3` and `G4`; never run write SQL in `G1`/`P6`/`P7`/`O1`/`O2` (always check SQL via `okf_flow.py guard db_query --sql "..."`).
- For `P5` independent review, use an isolated context comparing `g2-spec.md` with `git diff <base_branch>..HEAD`.
- For `P8` release (`gh-release tag/watch/pr --execute`) and gated transitions (`G1->G2`, `G2->G3`, `P8->DONE`), always obtain explicit human approval first.
- Keep `.okf-flow/` out of Git commits; promote only distilled durable lessons into the project OKF brain via `/okf-update`.
