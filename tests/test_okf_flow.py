#!/usr/bin/env python3
"""Unit tests for okf-flow zero-dependency CLI engine and assets."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = REPO_ROOT / "skills" / "okf-flow" / "scripts" / "okf_flow.py"
STAGES_DIR = REPO_ROOT / "skills" / "okf-flow" / "assets" / "stages"
LANGUAGES_DIR = REPO_ROOT / "skills" / "okf-flow" / "assets" / "languages"
PROFILES_DIR = REPO_ROOT / "skills" / "okf-flow" / "assets" / "profiles"

sys.path.insert(0, str(CLI_PATH.parent))
import okf_flow  # noqa: E402


def run_cli(*args: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> tuple[int, dict | str]:
    merged_env = os.environ.copy()
    merged_env.setdefault("OKF_FLOW_NO_REGISTRY", "1")
    if env:
        merged_env.update(env)
    proc = subprocess.run(
        [sys.executable, str(CLI_PATH), *args],
        cwd=str(cwd) if cwd else None,
        env=merged_env,
        capture_output=True,
        text=True,
        check=False,
    )
    out = proc.stdout.strip()
    if "--json" in args and out:
        return proc.returncode, json.loads(out)
    return proc.returncode, out or proc.stderr.strip()


def complete_artifact(path: Path, extra_body: str = "") -> None:
    raw = path.read_text(encoding="utf-8")
    import re

    filled = re.sub(
        r"<!-- TODO:.*?-->",
        "已完成本阶段核对与客观记录，满足门禁要求。",
        raw,
        flags=re.DOTALL,
    )
    if extra_body:
        filled = filled.rstrip() + "\n\n" + extra_body + "\n"
    path.write_text(filled, encoding="utf-8")


class OkfFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / ".okf-flow"
        self.repo = Path(self.tmp.name) / "sample-repo"
        self.repo.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_assets_and_schema_integrity(self) -> None:
        rc, data = run_cli("schema", "--json")
        self.assertEqual(rc, 0)
        assert isinstance(data, dict)
        self.assertEqual(data["builtin_languages"], ["go", "java", "python", "typescript"])

        # Every stage has a valid OKF playbook file
        for stage in okf_flow.DEV_STAGES + okf_flow.DEBUG_STAGES:
            pb = STAGES_DIR / f"{stage}.md"
            self.assertTrue(pb.exists(), f"Missing stage playbook: {pb}")
            meta, _ = okf_flow.parse_frontmatter(pb.read_text(encoding="utf-8"))
            self.assertEqual(meta.get("type"), "playbook")
            self.assertEqual(meta.get("stage"), stage)

        # Every language preset and example profile parses cleanly
        for toml_path in list(LANGUAGES_DIR.glob("*.toml")) + list(PROFILES_DIR.glob("*.toml")):
            parsed = okf_flow.load_toml_file(toml_path)
            self.assertIsInstance(parsed, dict)

    def test_init_profile_multi_language_fullstack(self) -> None:
        rc, data = run_cli(
            "init-profile",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--stack",
            "fullstack",
            "--lang",
            "python",
            "--lang",
            "go",
            "--lang",
            "typescript",
            "--base-branch",
            "release",
            "--json",
        )
        self.assertEqual(rc, 0)
        assert isinstance(data, dict)
        self.assertEqual(data["stack"], "fullstack")
        self.assertEqual(data["languages"], ["python", "go", "typescript"])

        profile = okf_flow.load_profile(self.root)
        self.assertIn("python", profile["_resolved_languages"])
        self.assertIn("go", profile["_resolved_languages"])
        self.assertIn("typescript", profile["_resolved_languages"])
        self.assertTrue((self.root / "index.md").exists())

        # Second call without --force must block
        rc2, _ = run_cli("init-profile", "--root", str(self.root), "--json")
        self.assertEqual(rc2, 1)

    def test_full_dev_lifecycle_gates_and_rework(self) -> None:
        run_cli(
            "init-profile",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--stack",
            "backend",
            "--lang",
            "python",
            "--base-branch",
            "release",
            "--json",
        )
        rc, started = run_cli(
            "start",
            "order-timeout",
            "--title",
            "Fix order timeout",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc, 0)
        assert isinstance(started, dict)
        run_id = started["run_id"]
        run_dir = Path(started["run_dir"])

        # G1 guard blocks edit_code and release actions
        rc_edit, _ = run_cli("guard", "edit_code", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_edit, 1)
        rc_tag, _ = run_cli("guard", "tag_release", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_tag, 1)

        # Unfilled TODO fails check and blocks advance
        rc_chk, chk = run_cli("check", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_chk, 1)
        assert isinstance(chk, dict)
        self.assertTrue(any("TODO" in e for e in chk["errors"]))

        # Fill G1, attempt advance without --approved -> blocked
        complete_artifact(run_dir / "g1-scope.md")
        rc_adv_no_app, _ = run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_adv_no_app, 1)

        # Advance G1 -> G2 with --approved
        rc_adv, adv = run_cli("advance", "--approved", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_adv, 0)
        assert isinstance(adv, dict)
        self.assertEqual(adv["to"], "G2")

        # G2 -> G3
        complete_artifact(run_dir / "g2-spec.md")
        rc_g3, _ = run_cli("advance", "--approved", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_g3, 0)

        # G3 allows edit_code
        rc_edit_g3, _ = run_cli("guard", "edit_code", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_edit_g3, 0)

        # G3 -> G4 -> P5
        complete_artifact(run_dir / "g3-walkthrough.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)
        complete_artifact(run_dir / "g4-test.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)

        # P5 exposes Python review checklist via `next --json`
        rc_next, nxt = run_cli("next", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_next, 0)
        assert isinstance(nxt, dict)
        self.assertEqual(nxt["stage"], "P5")
        self.assertIn("python", nxt["language_guidance"])
        self.assertTrue(len(nxt["language_guidance"]["python"]["review_checklist"]) >= 3)

        # Rework loop P5 -> G3 allowed without passing P5 gate
        rc_rework, rw = run_cli(
            "advance",
            "--to",
            "G3",
            "--note",
            "fix edge case",
            "--root",
            str(self.root),
            "--run",
            run_id,
            "--json",
        )
        self.assertEqual(rc_rework, 0)
        assert isinstance(rw, dict)
        self.assertEqual(rw["to"], "G3")

        # Complete G3 -> G4 -> P5 -> P6 -> P7 -> P8
        for stage_file in (
            "g3-walkthrough.md",
            "g4-test.md",
            "p5-review.md",
            "p6-test-plan.md",
            "p7-verify.md",
        ):
            complete_artifact(run_dir / stage_file, "PASS")
            self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)

        # Now at P8: tag_release & create_pr guards pass
        self.assertEqual(
            run_cli("guard", "tag_release", "--root", str(self.root), "--run", run_id, "--json")[0], 0
        )
        self.assertEqual(
            run_cli("guard", "create_pr", "--root", str(self.root), "--run", run_id, "--json")[0], 0
        )

        # gh-release plan & dry-run tag/watch/pr work cleanly
        rc_plan, plan = run_cli("gh-release", "plan", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_plan, 0)
        assert isinstance(plan, dict)
        self.assertEqual(plan["base_branch"], "release")
        self.assertIn("order-timeout", plan["suggested_tag"])

        rc_pr_dry, pr_dry = run_cli("gh-release", "pr", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_pr_dry, 0)
        assert isinstance(pr_dry, dict)
        self.assertTrue(pr_dry["dry_run"])
        self.assertIn("G1 Scope", pr_dry["body_preview"])

        # pr --execute must block because ci_status is not success
        rc_pr_exec, _ = run_cli(
            "gh-release", "pr", "--execute", "--root", str(self.root), "--run", run_id, "--json"
        )
        self.assertEqual(rc_pr_exec, 1)

        # Complete P8 -> DONE
        complete_artifact(run_dir / "p8-release.md")
        rc_done, done = run_cli("advance", "--approved", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_done, 0)
        assert isinstance(done, dict)
        self.assertEqual(done["to"], "DONE")
        self.assertEqual(done["status"], "completed")

    def test_security_scan_blocks_secrets_and_allows_placeholders(self) -> None:
        _, started = run_cli(
            "start", "sec-test", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(started, dict)
        run_id = started["run_id"]
        art = Path(started["artifact"])

        # Real-looking GitHub token must be rejected
        complete_artifact(art, "token = 'ghp_1234567890abcdef1234567890abcdef1234'")
        rc, res = run_cli("check", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc, 1)
        assert isinstance(res, dict)
        self.assertTrue(any("github_token" in e for e in res["errors"]))

        # Replace with safe placeholder -> passes
        art.write_text(
            art.read_text(encoding="utf-8").replace(
                "ghp_1234567890abcdef1234567890abcdef1234", "YOUR_EXAMPLE_TOKEN_PLACEHOLDER"
            ),
            encoding="utf-8",
        )
        rc2, _ = run_cli("check", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc2, 0)

    def test_readonly_sql_guard(self) -> None:
        allowed_sqls = [
            "SELECT id, status FROM orders WHERE id = 100 LIMIT 5;",
            "WITH recent AS (SELECT id FROM orders LIMIT 10) SELECT * FROM recent",
            "EXPLAIN ANALYZE SELECT count(*) FROM users",
            "/* comment */ SELECT 'DELETE FROM fake' AS note",
        ]
        for sql in allowed_sqls:
            ok, reason = okf_flow.validate_readonly_sql(sql)
            self.assertTrue(ok, f"Expected allowed SQL ({sql}): {reason}")

        blocked_sqls = [
            "DELETE FROM orders WHERE id = 1",
            "UPDATE orders SET status = 'paid' WHERE id = 1",
            "DROP TABLE orders",
            "SELECT * FROM orders; DELETE FROM orders;",
            "INSERT INTO logs VALUES (1)",
        ]
        for sql in blocked_sqls:
            ok, _ = okf_flow.validate_readonly_sql(sql)
            self.assertFalse(ok, f"Expected blocked SQL: {sql}")

    def test_debug_track_and_promote_to_dev(self) -> None:
        rc, started = run_cli(
            "start",
            "pay-502",
            "--track",
            "debug",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc, 0)
        assert isinstance(started, dict)
        run_id = started["run_id"]
        run_dir = Path(started["run_dir"])
        self.assertEqual(started["stage"], "O1")

        # Edit code forbidden in O1
        self.assertEqual(
            run_cli("guard", "edit_code", "--root", str(self.root), "--run", run_id, "--json")[0], 1
        )

        # Complete O1 -> O2
        complete_artifact(run_dir / "o1-evidence.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)
        complete_artifact(run_dir / "o2-conclusion.md")

        # Promote O2 -> dev/G1 with automatic wiki-links
        rc_p, prom = run_cli("promote", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_p, 0)
        assert isinstance(prom, dict)
        self.assertEqual(prom["track"], "dev")
        self.assertEqual(prom["stage"], "G1")
        g1_text = (run_dir / "g1-scope.md").read_text(encoding="utf-8")
        self.assertIn("o1-evidence", g1_text)
        self.assertIn("o2-conclusion", g1_text)

    def test_distill_writes_okf_journal(self) -> None:
        brain = Path(self.tmp.name) / "project_brain"
        brain.mkdir(parents=True, exist_ok=True)
        _, started = run_cli(
            "start", "cache-fix", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(started, dict)
        run_id = started["run_id"]

        rc, data = run_cli(
            "distill",
            "--root",
            str(self.root),
            "--run",
            run_id,
            "--okf-brain",
            str(brain),
            "--write-journal",
            "--json",
        )
        self.assertEqual(rc, 0)
        assert isinstance(data, dict)
        jpath = Path(data["written_journal"])
        self.assertTrue(jpath.exists())
        jtext = jpath.read_text(encoding="utf-8")
        self.assertIn("type: journal", jtext)
        self.assertIn(run_id, jtext)

    def test_gh_release_execute_blocked_outside_p8(self) -> None:
        _, started = run_cli(
            "start", "early-tag", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(started, dict)
        rc, _ = run_cli(
            "gh-release", "tag", "--execute", "--root", str(self.root), "--run", started["run_id"], "--json"
        )
        self.assertEqual(rc, 1)

    def test_personal_mode_optional_skip_and_local_provider(self) -> None:
        rc, prof = run_cli(
            "init-profile",
            "--mode",
            "personal",
            "--provider",
            "local",
            "--lang",
            "python",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc, 0)
        assert isinstance(prof, dict)
        self.assertEqual(prof["mode"], "personal")
        self.assertEqual(prof["provider"], "local")

        _, started = run_cli(
            "start", "quick-fix", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(started, dict)
        run_id = started["run_id"]
        run_dir = Path(started["run_dir"])

        # G1 is REQUIRED in personal mode -> cannot skip
        rc_skip_req, _ = run_cli("advance", "--skip", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_skip_req, 1)

        # Complete G1 with AC-01 and jump over optional G2 directly to G3
        complete_artifact(run_dir / "g1-scope.md", "- [ ] AC-01: Support fast local retry")
        rc_g3, adv = run_cli(
            "advance",
            "--approved",
            "--auto-skip-optional",
            "--root",
            str(self.root),
            "--run",
            run_id,
            "--json",
        )
        self.assertEqual(rc_g3, 0)
        assert isinstance(adv, dict)
        self.assertEqual(adv["to"], "G3")
        self.assertIn("G2", adv["skipped_stages"])

        # G3 -> G4 -> P5 -> P8 (skipping optional P6 & P7)
        complete_artifact(run_dir / "g3-walkthrough.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)
        complete_artifact(run_dir / "g4-test.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)
        complete_artifact(run_dir / "p5-review.md", "- AC-01: PASS — implemented and unit tested\nPASS")
        rc_p8, adv_p8 = run_cli(
            "advance", "--auto-skip-optional", "--root", str(self.root), "--run", run_id, "--json"
        )
        self.assertEqual(rc_p8, 0)
        assert isinstance(adv_p8, dict)
        self.assertEqual(adv_p8["to"], "P8")
        self.assertIn("P6", adv_p8["skipped_stages"])
        self.assertIn("P7", adv_p8["skipped_stages"])

        # Local provider watch & pr execute cleanly without gh/glab
        rc_w, wdata = run_cli(
            "release", "watch", "--execute", "--root", str(self.root), "--run", run_id, "--json"
        )
        self.assertEqual(rc_w, 0)
        assert isinstance(wdata, dict)
        self.assertEqual(wdata["ci_status"], "local_ok")

        rc_pr, prdata = run_cli(
            "release", "pr", "--execute", "--root", str(self.root), "--run", run_id, "--json"
        )
        self.assertEqual(rc_pr, 0)
        assert isinstance(prdata, dict)
        self.assertTrue(Path(prdata["summary_file"]).exists())
        self.assertIn("AC-01", prdata["body_preview"])

    def test_ac_requirement_completeness_gate(self) -> None:
        run_cli(
            "init-profile",
            "--mode",
            "enterprise",
            "--provider",
            "gitlab",
            "--lang",
            "python",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--json",
        )
        _, started = run_cli(
            "start", "ac-check", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(started, dict)
        run_id = started["run_id"]
        run_dir = Path(started["run_dir"])

        # Define AC-01 and AC-02 in G1
        complete_artifact(
            run_dir / "g1-scope.md", "- [ ] AC-01: Idempotent callback\n- [ ] AC-02: Timeout release"
        )
        self.assertEqual(
            run_cli("advance", "--approved", "--root", str(self.root), "--run", run_id, "--json")[0], 0
        )

        # In enterprise mode, G2 is REQUIRED and cannot be skipped
        self.assertEqual(
            run_cli("advance", "--skip", "--root", str(self.root), "--run", run_id, "--json")[0], 1
        )

        complete_artifact(run_dir / "g2-spec.md")
        self.assertEqual(
            run_cli("advance", "--approved", "--root", str(self.root), "--run", run_id, "--json")[0], 0
        )
        complete_artifact(run_dir / "g3-walkthrough.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)
        complete_artifact(run_dir / "g4-test.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)

        # Missing AC-02 in P5 -> blocked
        complete_artifact(run_dir / "p5-review.md", "- AC-01: PASS — verified\nPASS")
        rc_missing, vdata = run_cli(
            "verify-spec", "--stage", "P5", "--root", str(self.root), "--run", run_id, "--json"
        )
        self.assertEqual(rc_missing, 1)
        assert isinstance(vdata, dict)
        self.assertTrue(any("AC-02" in e for e in vdata["errors"]))
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 1)

        # Marking AC-02 as GAP -> still blocked
        p5 = run_dir / "p5-review.md"
        p5.write_text(
            p5.read_text(encoding="utf-8") + "\n- AC-02: GAP — missing retry test\n", encoding="utf-8"
        )
        self.assertEqual(
            run_cli("verify-spec", "--stage", "P5", "--root", str(self.root), "--run", run_id, "--json")[0], 1
        )

        # Fixing AC-02 to PASS -> passes gate
        p5.write_text(p5.read_text(encoding="utf-8").replace("AC-02: GAP", "AC-02: PASS"), encoding="utf-8")
        self.assertEqual(
            run_cli("verify-spec", "--stage", "P5", "--root", str(self.root), "--run", run_id, "--json")[0], 0
        )
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--run", run_id, "--json")[0], 0)

        # GitLab provider plan emits glab commands
        rc_plan, plan = run_cli("release", "plan", "--root", str(self.root), "--run", run_id, "--json")
        self.assertEqual(rc_plan, 0)
        assert isinstance(plan, dict)
        self.assertEqual(plan["provider"], "gitlab")
        self.assertIn("glab mr create", plan["commands"]["pr"])

    def test_host_hooks_and_bash_guard(self) -> None:
        _, started = run_cli(
            "start", "hook-test", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(started, dict)
        run_id = started["run_id"]

        # Bash guard blocks --no-verify and force-push to release
        self.assertEqual(
            run_cli(
                "guard",
                "bash",
                "--cmd",
                "git commit --no-verify -m wip",
                "--root",
                str(self.root),
                "--run",
                run_id,
                "--json",
            )[0],
            1,
        )
        self.assertEqual(
            run_cli(
                "guard",
                "bash",
                "--cmd",
                "git push --force origin release",
                "--root",
                str(self.root),
                "--run",
                run_id,
                "--json",
            )[0],
            1,
        )
        self.assertEqual(
            run_cli(
                "guard",
                "bash",
                "--cmd",
                "git status --short",
                "--root",
                str(self.root),
                "--run",
                run_id,
                "--json",
            )[0],
            0,
        )

        # hook-eval PreToolUse blocks Edit on business code in G1 (exit code 2), allows editing ledger file
        edit_code_payload = json.dumps({"tool_name": "Edit", "tool_input": {"file_path": "src/service.py"}})
        rc_blk, _ = run_cli(
            "hook-eval",
            "PreToolUse",
            "--root",
            str(self.root),
            "--run",
            run_id,
            "--payload",
            edit_code_payload,
        )
        self.assertEqual(rc_blk, 2)

        edit_art_payload = json.dumps(
            {"tool_name": "Edit", "tool_input": {"file_path": str(started["artifact"])}}
        )
        rc_ok, _ = run_cli(
            "hook-eval",
            "PreToolUse",
            "--root",
            str(self.root),
            "--run",
            run_id,
            "--payload",
            edit_art_payload,
        )
        self.assertEqual(rc_ok, 0)

        # init-hooks --write creates .claude/settings.local.json
        rc_ih, ih = run_cli("init-hooks", "--repo-dir", str(self.repo), "--write", "--json")
        self.assertEqual(rc_ih, 0)
        assert isinstance(ih, dict)
        settings_path = Path(ih["written_path"])
        self.assertTrue(settings_path.exists())
        parsed = json.loads(settings_path.read_text(encoding="utf-8"))
        self.assertIn("PreToolUse", parsed["hooks"])
        self.assertIn("Stop", parsed["hooks"])

    def test_commit_and_branch_guards_and_git_hook_install(self) -> None:
        run_cli(
            "init-profile",
            "--mode",
            "enterprise",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--json",
        )
        # Valid Conventional Commit passes; non-conventional or >72 chars blocked
        self.assertEqual(
            run_cli(
                "guard", "commit", "--msg", "feat(auth): add jwt refresh", "--root", str(self.root), "--json"
            )[0],
            0,
        )
        self.assertEqual(
            run_cli("guard", "commit", "--msg", "update some files", "--root", str(self.root), "--json")[0],
            1,
        )
        self.assertEqual(
            run_cli("guard", "commit", "--msg", "feat: " + "x" * 75, "--root", str(self.root), "--json")[0],
            1,
        )

        # Bash guard also catches bad `git commit -m "..."` messages
        self.assertEqual(
            run_cli("guard", "bash", "--cmd", 'git commit -m "wip fix"', "--root", str(self.root), "--json")[
                0
            ],
            1,
        )
        self.assertEqual(
            run_cli(
                "guard",
                "bash",
                "--cmd",
                'git commit -m "fix: handle null token"',
                "--root",
                str(self.root),
                "--json",
            )[0],
            0,
        )

        # Branch guard blocks protected branch and mismatched enterprise pattern
        self.assertEqual(
            run_cli("guard", "branch", "--branch", "release", "--root", str(self.root), "--json")[0],
            1,
        )
        self.assertEqual(
            run_cli("guard", "branch", "--branch", "random-branch", "--root", str(self.root), "--json")[0],
            1,
        )
        self.assertEqual(
            run_cli("guard", "branch", "--branch", "feat/order-timeout", "--root", str(self.root), "--json")[
                0
            ],
            0,
        )

        # init-hooks --install-git-hooks installs executable commit-msg hook
        (self.repo / ".git" / "hooks").mkdir(parents=True, exist_ok=True)
        rc_gh, gh_data = run_cli("init-hooks", "--repo-dir", str(self.repo), "--install-git-hooks", "--json")
        self.assertEqual(rc_gh, 0)
        assert isinstance(gh_data, dict)
        hook_file = Path(gh_data["git_commit_msg_hook"])
        self.assertTrue(hook_file.exists())
        self.assertIn("guard commit --msg-file", hook_file.read_text(encoding="utf-8"))

    def test_init_profile_with_brain_and_setup_brain_offline_fallback(self) -> None:
        # 1. init-profile --with-brain initializes docs/brain and records okf_brain
        rc, data = run_cli(
            "init-profile",
            "--mode",
            "personal",
            "--provider",
            "local",
            "--with-brain",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc, 0)
        assert isinstance(data, dict)
        self.assertEqual(data["okf_brain"], "docs/brain")
        self.assertTrue((self.repo / "docs" / "brain" / "index.md").exists())

        # 2. Direct offline fallback produces valid OKF v0.3 skeleton
        offline_brain = Path(self.tmp.name) / "offline-brain"
        created = okf_flow.scaffold_minimal_okf_brain(offline_brain, "demo-corp")
        self.assertTrue(len(created) >= 3)
        self.assertTrue((offline_brain / "index.md").exists())
        self.assertTrue((offline_brain / "gotchas" / "index.md").exists())

        # 3. Standalone setup-brain updates profile.toml okf_brain
        rc_sb, sb = run_cli(
            "setup-brain",
            "--brain-dir",
            "custom_brain",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc_sb, 0)
        assert isinstance(sb, dict)
        self.assertTrue(sb["updated_profile"])
        self.assertIn('okf_brain = "custom_brain"', (self.root / "profile.toml").read_text(encoding="utf-8"))

    def test_global_project_registry_multi_repo_and_prune(self) -> None:
        reg_file = Path(self.tmp.name) / "registry.toml"
        reg_env = {"OKF_FLOW_NO_REGISTRY": "0", "OKF_FLOW_REGISTRY": str(reg_file)}

        repo_a = Path(self.tmp.name) / "mall-be"
        repo_b = Path(self.tmp.name) / "erp-be"
        repo_a.mkdir()
        repo_b.mkdir()
        root_a = repo_a / ".okf-flow"
        root_b = repo_b / ".okf-flow"

        rc_a, _ = run_cli(
            "init-profile",
            "--root",
            str(root_a),
            "--repo-dir",
            str(repo_a),
            "--lang",
            "python",
            "--json",
            env=reg_env,
        )
        rc_b, _ = run_cli(
            "init-profile",
            "--root",
            str(root_b),
            "--repo-dir",
            str(repo_b),
            "--mode",
            "personal",
            "--lang",
            "go",
            "--json",
            env=reg_env,
        )
        self.assertEqual(rc_a, 0)
        self.assertEqual(rc_b, 0)
        self.assertTrue(reg_file.exists())

        rc_list, data = run_cli("projects", "--registry", str(reg_file), "--json", env=reg_env)
        self.assertEqual(rc_list, 0)
        assert isinstance(data, dict)
        self.assertEqual(data["count"], 2)
        names = {p["name"] for p in data["projects"]}
        self.assertEqual(names, {"mall-be", "erp-be"})

        # Remove root_b directory and prune stale registry entries
        import shutil

        shutil.rmtree(root_b)
        rc_prune, pruned = run_cli("projects", "--prune", "--registry", str(reg_file), "--json", env=reg_env)
        self.assertEqual(rc_prune, 0)
        assert isinstance(pruned, dict)
        self.assertEqual(pruned["pruned"], 1)
        self.assertEqual(pruned["remaining"], 1)

        # Unregister remaining project by name
        rc_unreg, unreg = run_cli(
            "projects", "--unregister", "mall-be", "--registry", str(reg_file), "--json", env=reg_env
        )
        self.assertEqual(rc_unreg, 0)
        assert isinstance(unreg, dict)
        self.assertEqual(unreg["removed"], 1)
        self.assertEqual(unreg["remaining"], 0)

    def test_finish_and_clean_archive_and_purge(self) -> None:
        run_cli("init-profile", "--root", str(self.root), "--repo-dir", str(self.repo), "--json")
        _, started = run_cli(
            "start", "stale-task", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(started, dict)
        run_id = started["run_id"]

        # Explicitly finish the run
        rc_fin, fin = run_cli(
            "finish",
            "--root",
            str(self.root),
            "--run",
            run_id,
            "--status",
            "cancelled",
            "--reason",
            "superseded by new spec",
            "--json",
        )
        self.assertEqual(rc_fin, 0)
        assert isinstance(fin, dict)
        self.assertEqual(fin["status"], "cancelled")

        # Dry-run clean lists the closed run without removing it
        rc_dry, dry = run_cli("clean", "--root", str(self.root), "--closed", "--json")
        self.assertEqual(rc_dry, 0)
        assert isinstance(dry, dict)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["count"], 1)
        self.assertTrue((self.root / "runs" / run_id).exists())

        # Execute clean archives it into archive/
        rc_exec, done = run_cli("clean", "--root", str(self.root), "--closed", "--execute", "--json")
        self.assertEqual(rc_exec, 0)
        assert isinstance(done, dict)
        self.assertFalse(done["dry_run"])
        self.assertEqual(done["count"], 1)
        self.assertFalse((self.root / "runs" / run_id).exists())
        self.assertTrue((self.root / "archive" / run_id / "run.md").exists())

        # Start another run and test --purge
        _, s2 = run_cli(
            "start", "temp-task", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(s2, dict)
        rc_purge, purged = run_cli(
            "clean", "--root", str(self.root), "--run", s2["run_id"], "--execute", "--purge", "--json"
        )
        self.assertEqual(rc_purge, 0)
        assert isinstance(purged, dict)
        self.assertEqual(purged["action"], "purge")
        self.assertFalse((self.root / "runs" / s2["run_id"]).exists())

    def test_board_cross_project_json_terminal_and_html_snapshot(self) -> None:
        reg_file = Path(self.tmp.name) / "registry.toml"
        reg_env = {"OKF_FLOW_NO_REGISTRY": "0", "OKF_FLOW_REGISTRY": str(reg_file)}

        repo_a = Path(self.tmp.name) / "mall-be"
        repo_b = Path(self.tmp.name) / "erp-be"
        repo_a.mkdir()
        repo_b.mkdir()
        root_a = repo_a / ".okf-flow"
        root_b = repo_b / ".okf-flow"

        run_cli("init-profile", "--root", str(root_a), "--repo-dir", str(repo_a), "--json", env=reg_env)
        run_cli("init-profile", "--root", str(root_b), "--repo-dir", str(repo_b), "--json", env=reg_env)

        _, r1 = run_cli(
            "start",
            "confirm-share",
            "--title",
            "修复确认分享接口死锁",
            "--root",
            str(root_a),
            "--worktree",
            str(repo_a),
            "--json",
            env=reg_env,
        )
        _, r2 = run_cli(
            "start",
            "pay-502",
            "--track",
            "debug",
            "--title",
            "排查支付回调 502",
            "--root",
            str(root_b),
            "--worktree",
            str(repo_b),
            "--json",
            env=reg_env,
        )
        assert isinstance(r1, dict) and isinstance(r2, dict)

        # Backdate r1 by 5 days to trigger critical stuck status
        r1_md = Path(r1["run_dir"]) / "run.md"
        meta, body = okf_flow.parse_frontmatter(r1_md.read_text(encoding="utf-8"))
        meta["updated_at"] = "2025-01-01"
        meta["updated_at_iso"] = "2025-01-01T10:00:00"
        meta["stage"] = "G3"
        r1_md.write_text(okf_flow.dump_frontmatter(meta, body), encoding="utf-8")

        html_path = Path(self.tmp.name) / "board.html"
        rc_b, board = run_cli(
            "board",
            "--registry",
            str(reg_file),
            "--html",
            str(html_path),
            "--json",
            env=reg_env,
        )
        self.assertEqual(rc_b, 0)
        assert isinstance(board, dict)
        self.assertEqual(board["summary"]["projects"], 2)
        self.assertEqual(board["summary"]["active"], 2)
        self.assertEqual(board["summary"]["stuck"], 1)
        self.assertEqual(board["summary"]["readonly"], 1)
        self.assertEqual(board["stage_counts"]["G3"], 1)
        self.assertEqual(board["stage_counts"]["O1"], 1)

        # Verify self-contained HTML board content
        self.assertTrue(html_path.exists())
        html_text = html_path.read_text(encoding="utf-8")
        self.assertIn("okf-flow 开发流程看板", html_text)
        self.assertIn("修复确认分享接口死锁", html_text)
        self.assertIn("排查支付回调 502", html_text)
        self.assertIn("门禁 G1–G4", html_text)

        # Verify terminal output mode works cleanly
        rc_txt, txt = run_cli("board", "--registry", str(reg_file), "--project", "mall-be", env=reg_env)
        self.assertEqual(rc_txt, 0)
        assert isinstance(txt, str)
        self.assertIn("修复确认分享接口死锁", txt)
        self.assertIn("STUCK", txt)
        self.assertNotIn("排查支付回调 502", txt)

    def test_multi_flow_templates_and_custom_sop_lifecycle(self) -> None:
        run_cli("init-profile", "--root", str(self.root), "--repo-dir", str(self.repo), "--json")

        # Add a project-local custom flow override/extension
        custom_flows_dir = self.root / "flows"
        custom_flows_dir.mkdir(parents=True, exist_ok=True)
        (custom_flows_dir / "hotfix-sop.toml").write_text(
            '[flow]\nid = "hotfix-sop"\nname = "紧急止血 SOP"\nkind = "sop"\nrequires = ["git"]\n\n'
            '[[steps]]\nid = "H1"\nname = "止血评估"\nartifact = "h1-triage.md"\ngate = "manual"\n',
            encoding="utf-8",
        )

        rc_f, fdata = run_cli("flows", "--root", str(self.root), "--json")
        self.assertEqual(rc_f, 0)
        assert isinstance(fdata, dict)
        flow_ids = {f["id"] for f in fdata["flows"]}
        self.assertTrue(
            {"development", "development-lite", "debug", "sql-delivery", "hotfix-sop"} <= flow_ids
        )

        # Start built-in custom SOP: sql-delivery (S1 manual -> S2 auto -> S3 on_demand -> S4 manual -> DONE)
        rc_s, started = run_cli(
            "start",
            "gmv-report",
            "--flow",
            "sql-delivery",
            "--title",
            "核对双十二 GMV 统计口径",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc_s, 0)
        assert isinstance(started, dict)
        self.assertEqual(started["flow"], "sql-delivery")
        self.assertEqual(started["flow_kind"], "sop")
        self.assertEqual(started["stage"], "S1")
        run_dir = Path(started["run_dir"])

        # SOP step enforces allow_edit_code=False
        rc_g, gdata = run_cli("guard", "edit_code", "--root", str(self.root), "--json")
        self.assertEqual(rc_g, 1)
        assert isinstance(gdata, dict)
        self.assertFalse(gdata["allowed"])

        # Board renders custom SOP card with flow & gate_label
        html_path = Path(self.tmp.name) / "sop-board.html"
        rc_b, bdata = run_cli("board", "--root", str(self.root), "--html", str(html_path), "--json")
        self.assertEqual(rc_b, 0)
        assert isinstance(bdata, dict)
        self.assertEqual(bdata["cards"][0]["flow"], "sql-delivery")
        self.assertEqual(bdata["cards"][0]["gate_type"], "manual")
        self.assertIn("专项 SOP", html_path.read_text(encoding="utf-8"))

        # S1 requires manual approval
        complete_artifact(run_dir / "s1-metrics-scope.md")
        rc_blk, _ = run_cli("advance", "--root", str(self.root), "--json")
        self.assertEqual(rc_blk, 1)
        rc_s2, s2 = run_cli("advance", "--approved", "--root", str(self.root), "--json")
        self.assertEqual(rc_s2, 0)
        assert isinstance(s2, dict)
        self.assertEqual(s2["to"], "S2")

        # S2 is gate=auto -> advances without --approved
        complete_artifact(run_dir / "s2-sql-draft.md")
        rc_s3, s3 = run_cli("advance", "--root", str(self.root), "--json")
        self.assertEqual(rc_s3, 0)
        assert isinstance(s3, dict)
        self.assertEqual(s3["to"], "S3")

        # S3 -> S4 -> DONE
        complete_artifact(run_dir / "s3-explain-check.md")
        rc_s4, s4 = run_cli("advance", "--root", str(self.root), "--json")
        self.assertEqual(rc_s4, 0)
        assert isinstance(s4, dict)
        self.assertEqual(s4["to"], "S4")
        complete_artifact(run_dir / "s4-delivery.md")
        rc_done, done = run_cli("advance", "--approved", "--root", str(self.root), "--json")
        self.assertEqual(rc_done, 0)
        assert isinstance(done, dict)
        self.assertEqual(done["to"], "DONE")
        self.assertEqual(done["status"], "completed")

    def test_risk_routing_and_on_demand_sql_gate(self) -> None:
        # Init a real git repository for SQL diff detection
        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=self.repo, check=True)
        (self.repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-m", "chore: init"], cwd=self.repo, check=True, capture_output=True)

        run_cli("init-profile", "--root", str(self.root), "--repo-dir", str(self.repo), "--json")

        # L1 without SQL changes recommends development-lite
        rc_rec, rec = run_cli(
            "flows",
            "--recommend",
            "--risk",
            "L1",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc_rec, 0)
        assert isinstance(rec, dict)
        self.assertEqual(rec["recommended_flow"], "development-lite")
        self.assertFalse(rec["escalated"])

        # Start with --risk L1 -> development-lite (G1 -> G3 -> G4 -> P5 -> hops over P6 -> P8)
        rc_st, st = run_cli(
            "start",
            "copy-fix",
            "--risk",
            "L1",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc_st, 0)
        assert isinstance(st, dict)
        self.assertEqual(st["flow"], "development-lite")
        self.assertEqual(st["risk_level"], "L1")
        rdir = Path(st["run_dir"])

        complete_artifact(rdir / "g1-scope.md", extra_body="- [ ] AC-01: 文案更新生效")
        rc_g3, a1 = run_cli("advance", "--approved", "--root", str(self.root), "--json")
        self.assertEqual(rc_g3, 0)
        assert isinstance(a1, dict)
        self.assertEqual(a1["to"], "G3")

        complete_artifact(rdir / "g3-walkthrough.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--json")[0], 0)
        complete_artifact(rdir / "g4-test.md")
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--json")[0], 0)

        # At P5, no SQL changes -> advancing hops automatically over P6(on_demand) directly to P8!
        complete_artifact(rdir / "p5-review.md", extra_body="- AC-01: PASS\n结论: PASS")
        rc_p8, a_p8 = run_cli("advance", "--approved", "--root", str(self.root), "--json")
        self.assertEqual(rc_p8, 0)
        assert isinstance(a_p8, dict)
        self.assertEqual(a_p8["to"], "P8")
        self.assertIn("P6", a_p8["skipped_stages"])

        # Now add an untracked SQL migration file -> L1 risk auto-escalates to standard development!
        (self.repo / "migrations").mkdir()
        (self.repo / "migrations" / "001_add_index.sql").write_text("SELECT 1;\n", encoding="utf-8")
        rc_esc, esc = run_cli(
            "flows",
            "--recommend",
            "--risk",
            "L1",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        self.assertEqual(rc_esc, 0)
        assert isinstance(esc, dict)
        self.assertEqual(esc["recommended_flow"], "development")
        self.assertTrue(esc["escalated"])
        self.assertIn("migrations/001_add_index.sql", esc["sql_files"])

    def test_doctor_capability_preflight_redacts_secrets(self) -> None:
        run_cli("init-profile", "--root", str(self.root), "--repo-dir", str(self.repo), "--json")

        # Without TEST_DB_DSN, doctor --flow sql-delivery fails cleanly (exit 1)
        clean_env = {"OKF_FLOW_NO_REGISTRY": "1", "TEST_DB_DSN": ""}
        rc_miss, miss = run_cli(
            "doctor", "--flow", "sql-delivery", "--root", str(self.root), "--json", env=clean_env
        )
        self.assertEqual(rc_miss, 1)
        assert isinstance(miss, dict)
        self.assertFalse(miss["ok"])
        self.assertEqual(miss["capabilities"][0]["id"], "dbx_test")
        self.assertFalse(miss["capabilities"][0]["env_checks"][0]["present"])

        # With TEST_DB_DSN set, doctor passes (exit 0) and NEVER leaks raw secret value
        secret_dsn = "postgres://ro_user:ultra_secret_token_98765@db.internal:5432/mall"
        ok_env = {"OKF_FLOW_NO_REGISTRY": "1", "TEST_DB_DSN": secret_dsn}
        rc_ok, ok_data = run_cli(
            "doctor", "--flow", "sql-delivery", "--root", str(self.root), "--json", env=ok_env
        )
        self.assertEqual(rc_ok, 0)
        assert isinstance(ok_data, dict)
        self.assertTrue(ok_data["ok"])
        self.assertNotIn("ultra_secret_token_98765", json.dumps(ok_data))

        # Whitespace-only env var must still fail
        ws_env = {"OKF_FLOW_NO_REGISTRY": "1", "TEST_DB_DSN": "   "}
        rc_ws, _ = run_cli("doctor", "--flow", "sql-delivery", "--root", str(self.root), "--json", env=ws_env)
        self.assertEqual(rc_ws, 1)

        # Undefined required capability must fail (not silently report ok=True)
        custom_flows_dir = self.root / "flows"
        custom_flows_dir.mkdir(parents=True, exist_ok=True)
        (custom_flows_dir / "custom-cap.toml").write_text(
            '[flow]\nid = "custom-cap"\nname = "Custom Cap Flow"\nkind = "sop"\nrequires = ["unconfigured_tool"]\n\n'
            '[[steps]]\nid = "C1"\nname = "Check"\ntemplate_sections = ["## 标题 #1"]\n',
            encoding="utf-8",
        )
        rc_undef, undef = run_cli(
            "doctor", "--flow", "custom-cap", "--root", str(self.root), "--json", env=clean_env
        )
        self.assertEqual(rc_undef, 1)
        assert isinstance(undef, dict)
        self.assertFalse(undef["ok"])
        self.assertFalse(undef["capabilities"][0]["configured"])

        # Verify Python 3.9 TOML fallback preserves `#` inside quoted strings
        parsed_flows = okf_flow.load_available_flows(self.root)
        self.assertEqual(parsed_flows["custom-cap"]["steps"][0]["template_sections"], ["## 标题 #1"])

    def test_p5_rework_regressions_sql_unstaged_legacy_p6_sop_hooks_and_board_counts(self) -> None:
        # 1. Tracked unstaged modification (` M migrations/001_schema.py`) must not truncate path
        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=self.repo, check=True)
        (self.repo / "migrations").mkdir()
        mig = self.repo / "migrations" / "001_schema.py"
        mig.write_text("# v1\n", encoding="utf-8")
        subprocess.run(["git", "add", "migrations/001_schema.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-m", "chore: init"], cwd=self.repo, check=True, capture_output=True)

        run_cli(
            "init-profile",
            "--mode",
            "personal",
            "--root",
            str(self.root),
            "--repo-dir",
            str(self.repo),
            "--json",
        )

        # 2. Legacy personal-mode run at P6 (no SQL diff) must STILL block on TODO/missing content
        _, leg = run_cli(
            "start", "legacy-p6", "--root", str(self.root), "--worktree", str(self.repo), "--json"
        )
        assert isinstance(leg, dict)
        leg_dir = Path(leg["run_dir"])
        complete_artifact(leg_dir / "g1-scope.md", extra_body="- [ ] AC-01: ok")
        run_cli("advance", "--approved", "--to", "G3", "--root", str(self.root), "--json")
        complete_artifact(leg_dir / "g3-walkthrough.md")
        run_cli("advance", "--root", str(self.root), "--json")
        complete_artifact(leg_dir / "g4-test.md")
        run_cli("advance", "--root", str(self.root), "--json")
        complete_artifact(leg_dir / "p5-review.md", extra_body="- AC-01: PASS\nPASS")
        run_cli("advance", "--to", "P6", "--root", str(self.root), "--json")
        rc_p6_chk, p6_chk = run_cli("check", "--root", str(self.root), "--json")
        self.assertEqual(rc_p6_chk, 1)
        assert isinstance(p6_chk, dict)
        self.assertFalse(p6_chk["ok"])
        run_cli("finish", "--root", str(self.root), "--json")

        # 3. Unstaged modification of tracked migration file triggers SQL diff & activates P6 in development-lite
        mig.write_text("# v2 altered\n", encoding="utf-8")
        touched, files = okf_flow.detect_diff_touches_sql(self.repo, "main")
        self.assertTrue(touched)
        self.assertIn("migrations/001_schema.py", files)

        _, lite_run = run_cli(
            "start",
            "lite-sql",
            "--flow",
            "development-lite",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        assert isinstance(lite_run, dict)
        ldir = Path(lite_run["run_dir"])
        complete_artifact(ldir / "g1-scope.md", extra_body="- [ ] AC-01: migration")
        run_cli("advance", "--approved", "--root", str(self.root), "--json")
        complete_artifact(ldir / "g3-walkthrough.md")
        run_cli("advance", "--root", str(self.root), "--json")
        complete_artifact(ldir / "g4-test.md")
        run_cli("advance", "--root", str(self.root), "--json")
        complete_artifact(ldir / "p5-review.md", extra_body="- AC-01: PASS\nPASS")
        rc_to_p6, to_p6 = run_cli("advance", "--approved", "--root", str(self.root), "--json")
        self.assertEqual(rc_to_p6, 0)
        assert isinstance(to_p6, dict)
        self.assertEqual(to_p6["to"], "P6")
        run_cli("finish", "--root", str(self.root), "--json")

        # 4. L3 conditional gate (G4) requires --approved & P8 deploy_verify defaults to DONE
        _, l3 = run_cli(
            "start",
            "high-risk",
            "--risk",
            "L3",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        assert isinstance(l3, dict)
        l3_dir = Path(l3["run_dir"])
        complete_artifact(l3_dir / "g1-scope.md", extra_body="- [ ] AC-01: core")
        run_cli("advance", "--approved", "--root", str(self.root), "--json")
        complete_artifact(l3_dir / "g2-spec.md")
        run_cli("advance", "--approved", "--root", str(self.root), "--json")
        complete_artifact(l3_dir / "g3-walkthrough.md")
        run_cli("advance", "--root", str(self.root), "--json")
        complete_artifact(l3_dir / "g4-test.md")
        rc_g4_blk, _ = run_cli("advance", "--root", str(self.root), "--json")
        self.assertEqual(rc_g4_blk, 1)
        self.assertEqual(run_cli("advance", "--approved", "--root", str(self.root), "--json")[0], 0)
        complete_artifact(l3_dir / "p5-review.md", extra_body="- AC-01: PASS\nPASS")
        self.assertEqual(run_cli("advance", "--approved", "--root", str(self.root), "--json")[0], 0)
        complete_artifact(l3_dir / "p6-test-plan.md")
        self.assertEqual(run_cli("advance", "--approved", "--root", str(self.root), "--json")[0], 0)
        complete_artifact(l3_dir / "p7-verify.md", extra_body="- AC-01: PASS")
        self.assertEqual(run_cli("advance", "--approved", "--root", str(self.root), "--json")[0], 0)
        complete_artifact(l3_dir / "p8-release.md")
        # deploy_verify blocks without --approved, then finishes to DONE with --approved
        self.assertEqual(run_cli("advance", "--root", str(self.root), "--json")[0], 1)
        rc_done, done = run_cli("advance", "--approved", "--root", str(self.root), "--json")
        self.assertEqual(rc_done, 0)
        assert isinstance(done, dict)
        self.assertEqual(done["to"], "DONE")

        # 5. Custom SOP PreToolUse hook blocks Edit & 2 active S1 runs count as stage_counts["S1"] == 2
        run_cli(
            "start",
            "sop-1",
            "--flow",
            "sql-delivery",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        run_cli(
            "start",
            "sop-2",
            "--flow",
            "sql-delivery",
            "--root",
            str(self.root),
            "--worktree",
            str(self.repo),
            "--json",
        )
        rc_hook, _ = run_cli(
            "hook-eval",
            "PreToolUse",
            "--root",
            str(self.root),
            "--payload",
            json.dumps({"tool_name": "Edit", "tool_input": {"file_path": "src/app.py"}}),
        )
        self.assertEqual(rc_hook, 2)
        rc_b, bdata = run_cli("board", "--root", str(self.root), "--json")
        self.assertEqual(rc_b, 0)
        assert isinstance(bdata, dict)
        self.assertEqual(bdata["stage_counts"]["S1"], 2)


if __name__ == "__main__":
    unittest.main()
