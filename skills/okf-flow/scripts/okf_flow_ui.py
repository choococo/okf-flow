#!/usr/bin/env python3
"""okf_flow_ui.py — Zero-dependency local read-only Web console for okf-flow (v0.6.0).

Serves a modular static SPA (`skills/okf-flow/assets/ui/`) and read-only JSON APIs
backed directly by the live `okf_flow` engine on loopback `127.0.0.1:8765`.
"""

from __future__ import annotations

import json
import math
import mimetypes
import re
import shlex
import socket
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

MAX_ARTIFACT_CHARS = 65536
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

SENSITIVE_KEY_PART = (
    r"[A-Za-z0-9_.-]*"
    r"(?:token|secret|password|passwd|api_?key|access_?key|private_?key|dsn|credential)"
    r"[A-Za-z0-9_.-]*"
)
SENSITIVE_TOML_MULTILINE_RE = re.compile(rf'(?im)^(\s*{SENSITIVE_KEY_PART}\s*=\s*)("""|\'\'\')([\s\S]*?)(\2)')
SENSITIVE_TOML_DOUBLE_RE = re.compile(rf'(?i)^(\s*{SENSITIVE_KEY_PART}\s*=\s*)"((?:\\.|[^"\\])*)"(.*)$')
SENSITIVE_TOML_SINGLE_RE = re.compile(rf"(?i)^(\s*{SENSITIVE_KEY_PART}\s*=\s*)'([^']*)'(.*)$")

INLINE_TOKEN_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{12,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{16,}"),
]


def redact_toml_secrets(raw_text: str) -> str:
    """Mask accidental secret-like values in read-only TOML previews (single & multiline)."""

    def _replace_multiline(match: re.Match[str]) -> str:
        prefix, delim, val, end_delim = match.groups()
        if not val.strip():
            return match.group(0)
        return f"{prefix}{delim}***REDACTED***{end_delim}"

    text = SENSITIVE_TOML_MULTILINE_RE.sub(_replace_multiline, raw_text)
    redacted_lines: list[str] = []
    for line in text.splitlines():
        m_dbl = SENSITIVE_TOML_DOUBLE_RE.match(line)
        if m_dbl:
            prefix, val, suffix = m_dbl.groups()
            if val.strip():
                line = f'{prefix}"***REDACTED***"{suffix}'
        else:
            m_sgl = SENSITIVE_TOML_SINGLE_RE.match(line)
            if m_sgl:
                prefix, val, suffix = m_sgl.groups()
                if val.strip():
                    line = f"{prefix}'***REDACTED***'{suffix}"
        for pat in INLINE_TOKEN_PATTERNS:
            line = pat.sub("***REDACTED***", line)
        redacted_lines.append(line)
    return "\n".join(redacted_lines)


def _is_contained_in(path: Path, allowed_root: Path) -> bool:
    try:
        path.resolve().relative_to(allowed_root.resolve())
        return True
    except (OSError, ValueError):
        return False


def resolve_ui_flow_roots(
    engine: Any,
    *,
    root: str | None = None,
    registry: str | None = None,
    all_projects: bool = False,
) -> list[tuple[Path, dict[str, Any] | None]]:
    """Resolve active flow_roots using the exact same isolation semantics as `cmd_board`."""
    reg_path = engine.resolve_registry_path(registry)
    flow_roots: list[tuple[Path, dict[str, Any] | None]] = []

    if root and not all_projects:
        flow_roots.append((engine.resolve_flow_root(root), None))
    else:
        for entry in engine.load_registry(reg_path):
            flow_roots.append((Path(entry["flow_root"]), entry))
        if root or not registry:
            local_root = engine.resolve_flow_root(root)
            if local_root.exists():
                flow_roots.append((local_root, None))
    return flow_roots


def build_project_catalog(
    engine: Any,
    flow_roots: list[tuple[Path, dict[str, Any] | None]],
) -> list[dict[str, Any]]:
    """Deduplicate existing flow_roots and assign stable collision-free project IDs."""
    seen_roots: set[str] = set()
    used_ids: dict[str, int] = {}
    catalog: list[dict[str, Any]] = []

    for froot, reg_entry in flow_roots:
        resolved = froot.expanduser().resolve()
        key = str(resolved)
        if key in seen_roots or not resolved.exists():
            continue
        seen_roots.add(key)

        profile = engine.load_profile(resolved)
        proj_cfg = profile.get("project", {})
        proj_name = str(
            (reg_entry.get("name") if reg_entry else "") or proj_cfg.get("name") or resolved.parent.name
        )
        repo_dir = str((reg_entry.get("repo_dir") if reg_entry else "") or resolved.parent)

        base_id = engine.slugify(proj_name) or "project"
        count = used_ids.get(base_id, 0) + 1
        used_ids[base_id] = count
        project_id = base_id if count == 1 else f"{base_id}-{count}"

        catalog.append(
            {
                "id": project_id,
                "name": proj_name,
                "flow_root": resolved,
                "flow_root_str": key,
                "repo_dir": repo_dir,
                "reg_entry": reg_entry,
                "profile": profile,
            }
        )
    return catalog


def _brain_status(profile: dict[str, Any], repo_dir: str) -> tuple[str, str]:
    okf_brain_cfg = str(profile.get("project", {}).get("okf_brain") or "").strip()
    if not okf_brain_cfg:
        return "", "not_configured"
    brain_path = (Path(repo_dir) / okf_brain_cfg).resolve()
    return okf_brain_cfg, ("ok" if (brain_path / "index.md").exists() else "missing")


def _safe_read_text(path: Path, max_chars: int = MAX_ARTIFACT_CHARS) -> tuple[str, bool, int]:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "", False, 0
    total = len(raw)
    if total > max_chars:
        return raw[:max_chars], True, total
    return raw, False, total


def _normalize_routing_for_ui(engine: Any, raw_routing: dict[str, Any]) -> dict[str, Any]:
    default_flow = str(raw_routing.get("default_flow") or "development")
    lite_flow = str(raw_routing.get("lite_flow") or "development-lite")
    lite_levels = [str(x).upper() for x in (raw_routing.get("lite_levels") or ["L0", "L1"])]
    escalate_on_sql = bool(raw_routing.get("escalate_on_sql", True))
    levels = {lvl: (lite_flow if lvl in lite_levels else default_flow) for lvl in engine.RISK_LEVELS}
    return {
        "default_flow": default_flow,
        "lite_flow": lite_flow,
        "lite_levels": lite_levels,
        "escalate_on_sql": escalate_on_sql,
        "sql_auto_escalate_to": default_flow if escalate_on_sql else "",
        "levels": levels,
    }


def collect_board_api_data(
    engine: Any,
    flow_roots: list[tuple[Path, dict[str, Any] | None]],
    *,
    project_filter: str | None = None,
    stage_filter: str | None = None,
    include_closed: bool = False,
    stale_hours: float = 24.0,
) -> dict[str, Any]:
    catalog = build_project_catalog(engine, flow_roots)
    root_to_id = {item["flow_root_str"]: item["id"] for item in catalog}

    effective_roots = flow_roots
    effective_name_filter = project_filter
    if project_filter:
        matched_by_id = [item for item in catalog if item["id"] == project_filter]
        if matched_by_id:
            effective_roots = [(item["flow_root"], item["reg_entry"]) for item in matched_by_id]
            effective_name_filter = None

    board = engine.collect_board_data(
        effective_roots,
        project_filter=effective_name_filter,
        stage_filter=stage_filter,
        include_closed=include_closed,
        stale_hours=stale_hours,
    )
    for proj in board.get("projects", []):
        proj["project_id"] = root_to_id.get(proj["flow_root"], engine.slugify(proj["name"]))
    for card in board.get("cards", []):
        card["project_id"] = root_to_id.get(card["flow_root"], engine.slugify(card["project"]))
    return board


def collect_overview_data(
    engine: Any,
    flow_roots: list[tuple[Path, dict[str, Any] | None]],
    *,
    project_id: str | None = None,
    global_vars_path: Path | None = None,
) -> dict[str, Any]:
    catalog = build_project_catalog(engine, flow_roots)
    local_now = engine.now_utc().astimezone()
    g_vars = engine.load_global_vars(global_vars_path)
    projects_out: list[dict[str, Any]] = []
    total_flows = 0
    total_steps = 0

    for item in catalog:
        if project_id and item["id"] != project_id:
            continue

        resolved: Path = item["flow_root"]
        profile: dict[str, Any] = item["profile"]
        proj_cfg = profile.get("project", {})
        wf_cfg = profile.get("_workflow", {})
        rel_cfg = profile.get("release", {})
        routing = _normalize_routing_for_ui(engine, profile.get("_flow_routing") or {})
        okf_brain_cfg, brain_status = _brain_status(profile, item["repo_dir"])

        profile_path = resolved / "profile.toml"
        profile_exists = profile_path.is_file() and _is_contained_in(profile_path, resolved)
        profile_toml = ""
        if profile_exists:
            raw_profile, _, _ = _safe_read_text(profile_path)
            profile_toml = redact_toml_secrets(raw_profile)

        runs = engine.list_runs(resolved)
        active_runs = sum(
            1 for r in runs if str(r.get("run_status") or r.get("status") or "active") == "active"
        )
        closed_runs = len(runs) - active_runs

        flows_map = engine.load_available_flows(resolved)
        flows_list: list[dict[str, Any]] = []
        proj_step_count = 0

        for fdef in flows_map.values():
            fpath = Path(fdef["path"])
            allowed_flow_dir = engine.FLOWS_DIR if fdef["source"] == "builtin" else (resolved / "flows")
            raw_toml = ""
            if fpath.is_file() and _is_contained_in(fpath, allowed_flow_dir):
                raw_toml, _, _ = _safe_read_text(fpath)

            steps_out: list[dict[str, Any]] = []
            for idx, st in enumerate(fdef["steps"], start=1):
                steps_out.append(
                    {
                        "index": idx,
                        "id": st["id"],
                        "name": st["name"],
                        "artifact": st["artifact"],
                        "needs": list(st.get("needs") or []),
                        "next_default": st.get("next_default", "DONE"),
                        "allowed_next": list(st.get("allowed_next") or []),
                        "gate": st["gate"],
                        "gate_label": st["gate_label"],
                        "when": st["when"],
                        "optional": bool(st["optional"]),
                        "requires_approval": bool(st.get("requires_approval", False)),
                        "allow_edit_code": bool(st["allow_edit_code"]),
                        "allow_release": bool(st.get("allow_release", False)),
                        "allow_db_readonly": bool(st["allow_db_readonly"]),
                        "template_title": st.get("template_title", ""),
                        "template_sections": list(st.get("template_sections") or []),
                        "is_custom": bool(st.get("is_custom", False)),
                    }
                )
            proj_step_count += len(steps_out)
            flows_list.append(
                {
                    "id": fdef["id"],
                    "name": fdef["name"],
                    "kind": fdef["kind"],
                    "source": fdef["source"],
                    "description": fdef["description"],
                    "filename": fpath.name,
                    "requires": list(fdef["requires"]),
                    "optional_stages": list(fdef["optional_stages"]),
                    "step_count": len(steps_out),
                    "steps": steps_out,
                    "raw_toml": redact_toml_secrets(raw_toml),
                }
            )

        cap_report = _evaluate_project_capabilities(engine, resolved, profile, flow_id=None)
        caps = cap_report["capabilities"]
        cap_status = {
            c["id"]: {"ok": bool(c["ok"]), "configured": bool(c.get("configured", True))} for c in caps
        }
        ready_cap_count = sum(1 for c in caps if c["ok"])
        missing_cap_count = len(caps) - ready_cap_count
        layered_vars = engine.evaluate_layered_vars(
            resolved,
            profile,
            global_vars=g_vars,
            flows=flows_map,
            capabilities=caps,
        )

        total_flows += len(flows_list)
        total_steps += proj_step_count
        projects_out.append(
            {
                "id": item["id"],
                "name": item["name"],
                "flow_root": item["flow_root_str"],
                "repo_dir": item["repo_dir"],
                "stack": str(proj_cfg.get("stack") or "backend"),
                "mode": str(wf_cfg.get("mode") or "enterprise"),
                "provider": str(rel_cfg.get("provider") or "github"),
                "base_branch": str(proj_cfg.get("base_branch") or "main"),
                "languages": [str(x) for x in (proj_cfg.get("languages") or ["python"])],
                "okf_brain": okf_brain_cfg,
                "okf_brain_status": brain_status,
                "profile_exists": profile_exists,
                "profile_toml": profile_toml,
                "flow_routing": routing,
                "active_runs": active_runs,
                "closed_runs": closed_runs,
                "flow_count": len(flows_list),
                "total_steps": proj_step_count,
                "ready_capabilities": ready_cap_count,
                "missing_capabilities": missing_cap_count,
                "capability_status": cap_status,
                "var_count": len(layered_vars),
                "vars": layered_vars,
                "flows": flows_list,
            }
        )

    return {
        "ok": True,
        "version": engine.VERSION,
        "generated_at": local_now.strftime("%Y-%m-%d %H:%M"),
        "risk_descriptions": dict(engine.RISK_DESCRIPTIONS),
        "gate_labels": dict(engine.GATE_LABELS),
        "summary": {
            "projects": len(projects_out),
            "flows": total_flows,
            "steps": total_steps,
        },
        "projects": projects_out,
    }


def _evaluate_project_capabilities(
    engine: Any,
    flow_root: Path,
    profile: dict[str, Any],
    *,
    flow_id: str | None = None,
) -> dict[str, Any]:
    flows = engine.load_available_flows(flow_root)
    if flow_id:
        report = engine.evaluate_capabilities(flow_root, profile, flow_id=flow_id)
        for cap in report["capabilities"]:
            cap["used_by_flows"] = [flow_id]
        return report

    used_by: dict[str, list[str]] = {}
    ordered_ids: list[str] = ["git"]
    for fid, fdef in flows.items():
        for cid in fdef.get("requires") or []:
            used_by.setdefault(cid, []).append(fid)
            if cid not in ordered_ids:
                ordered_ids.append(cid)
    proj_caps = profile.get("capabilities") or {}
    if isinstance(proj_caps, dict):
        for cid in proj_caps:
            if cid not in ordered_ids:
                ordered_ids.append(cid)

    by_id: dict[str, dict[str, Any]] = {}
    base_report = engine.evaluate_capabilities(flow_root, profile, flow_id=None)
    for cap in base_report["capabilities"]:
        by_id[cap["id"]] = dict(cap)
    for fid in flows:
        f_rep = engine.evaluate_capabilities(flow_root, profile, flow_id=fid)
        for cap in f_rep["capabilities"]:
            by_id[cap["id"]] = dict(cap)

    capabilities: list[dict[str, Any]] = []
    all_ok = True
    for cid in ordered_ids:
        cap = by_id.get(cid)
        if not cap:
            continue
        cap["used_by_flows"] = used_by.get(cid, [])
        if not cap["ok"]:
            all_ok = False
        capabilities.append(cap)

    return {"ok": all_ok, "flow": "", "capabilities": capabilities}


def collect_doctor_data(
    engine: Any,
    flow_roots: list[tuple[Path, dict[str, Any] | None]],
    *,
    project_id: str | None = None,
    flow_id: str | None = None,
    global_vars_path: Path | None = None,
) -> dict[str, Any]:
    catalog = build_project_catalog(engine, flow_roots)
    all_projects_meta = [{"id": item["id"], "name": item["name"]} for item in catalog]
    local_now = engine.now_utc().astimezone()
    resolved_gvars_path = global_vars_path or engine.resolve_global_vars_path()
    g_vars = engine.load_global_vars(resolved_gvars_path)
    projects_out: list[dict[str, Any]] = []
    ready_caps = 0
    missing_caps = 0
    last_lookup_error: LookupError | None = None

    for item in catalog:
        if project_id and item["id"] != project_id:
            continue

        resolved: Path = item["flow_root"]
        profile: dict[str, Any] = item["profile"]
        proj_cfg = profile.get("project", {})
        wf_cfg = profile.get("_workflow", {})
        rel_cfg = profile.get("release", {})
        okf_brain_cfg, brain_status = _brain_status(profile, item["repo_dir"])
        profile_exists = (resolved / "profile.toml").is_file()
        available_flows = [
            {"id": f["id"], "name": f["name"], "kind": f["kind"]}
            for f in engine.load_available_flows(resolved).values()
        ]

        try:
            cap_report = _evaluate_project_capabilities(engine, resolved, profile, flow_id=flow_id or None)
        except LookupError as exc:
            if project_id:
                raise
            last_lookup_error = exc
            continue

        caps = cap_report["capabilities"]
        proj_ready = sum(1 for c in caps if c["ok"])
        proj_missing = len(caps) - proj_ready
        ready_caps += proj_ready
        missing_caps += proj_missing
        layered_vars = engine.evaluate_layered_vars(
            resolved,
            profile,
            global_vars=g_vars,
            capabilities=caps,
        )
        var_counts = {
            "total": len(layered_vars),
            "project": sum(1 for v in layered_vars if v["scope"] == "project"),
            "global": sum(1 for v in layered_vars if v["scope"] == "global"),
            "env": sum(1 for v in layered_vars if v["scope"] == "env"),
            "builtin": sum(1 for v in layered_vars if v["scope"] == "builtin"),
        }

        projects_out.append(
            {
                "id": item["id"],
                "name": item["name"],
                "flow_root": item["flow_root_str"],
                "repo_dir": item["repo_dir"],
                "stack": str(proj_cfg.get("stack") or "backend"),
                "mode": str(wf_cfg.get("mode") or "enterprise"),
                "provider": str(rel_cfg.get("provider") or "github"),
                "base_branch": str(proj_cfg.get("base_branch") or "main"),
                "languages": [str(x) for x in (proj_cfg.get("languages") or ["python"])],
                "profile_exists": profile_exists,
                "okf_brain": okf_brain_cfg,
                "okf_brain_status": brain_status,
                "ok": cap_report["ok"],
                "flow": flow_id or "",
                "available_flows": available_flows,
                "ready_count": proj_ready,
                "missing_count": proj_missing,
                "capabilities": caps,
                "global_vars_path": str(resolved_gvars_path),
                "global_vars_exists": resolved_gvars_path.is_file(),
                "var_counts": var_counts,
                "vars": layered_vars,
            }
        )

    if flow_id and not projects_out and last_lookup_error is not None:
        raise last_lookup_error

    return {
        "ok": missing_caps == 0,
        "version": engine.VERSION,
        "generated_at": local_now.strftime("%Y-%m-%d %H:%M"),
        "all_projects": all_projects_meta,
        "summary": {
            "projects": len(projects_out),
            "ready_capabilities": ready_caps,
            "missing_capabilities": missing_caps,
        },
        "projects": projects_out,
    }


def _is_safe_segment(segment: str) -> bool:
    if not segment or segment in (".", ".."):
        return False
    return not any(ch in segment for ch in ("/", "\\", "\x00"))


def collect_run_detail(
    engine: Any,
    flow_roots: list[tuple[Path, dict[str, Any] | None]],
    *,
    project_id: str,
    run_id: str,
    stale_hours: float = 24.0,
) -> tuple[int, dict[str, Any]]:
    if not project_id or not _is_safe_segment(run_id):
        return HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid project or run_id parameter."}

    catalog = build_project_catalog(engine, flow_roots)
    target = next((item for item in catalog if item["id"] == project_id), None)
    if target is None:
        return HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Project not found: `{project_id}`."}

    flow_root: Path = target["flow_root"]
    runs_root = (flow_root / "runs").resolve()
    rdir = (runs_root / run_id).resolve()
    if not _is_contained_in(rdir, runs_root):
        return HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid run_id path."}

    run_md = rdir / "run.md"
    if not rdir.is_dir() or not run_md.is_file():
        return HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Run not found: `{run_id}`."}
    if not _is_contained_in(run_md, rdir):
        return HTTPStatus.FORBIDDEN, {"ok": False, "error": "Run metadata path escapes run directory."}

    board = collect_board_api_data(
        engine,
        [(flow_root, target["reg_entry"])],
        include_closed=True,
        stale_hours=stale_hours,
    )
    card = next((c for c in board["cards"] if c["run_id"] == run_id), None)
    if card is None:
        return HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Run metadata unavailable: `{run_id}`."}
    card["project_id"] = project_id

    meta, _ = engine.parse_frontmatter(run_md.read_text(encoding="utf-8", errors="replace"))
    profile = target["profile"]
    flow_def = engine.resolve_run_flow(flow_root, meta)
    stage = str(meta.get("stage") or card["stage"]).upper()
    step_spec = engine.resolve_step_spec(stage, meta, profile, flow_def=flow_def)

    md_files: list[tuple[str, Path]] = [("run.md", run_md)]
    for p in sorted(rdir.glob("*.md")):
        if p.name == "run.md" or not p.is_file():
            continue
        if not _is_contained_in(p, rdir):
            continue
        md_files.append((p.name, p))

    swarm_dir = rdir / "swarm"
    swarm_board = swarm_dir / "board.md"
    if swarm_board.is_file() and _is_contained_in(swarm_board, rdir):
        md_files.append(("swarm/board.md", swarm_board))
    briefs_dir = swarm_dir / "briefs"
    if briefs_dir.is_dir() and _is_contained_in(briefs_dir, rdir):
        for bp in sorted(briefs_dir.glob("*.md")):
            if bp.is_file() and _is_contained_in(bp, rdir):
                md_files.append((f"swarm/briefs/{bp.name}", bp))

    artifacts: list[dict[str, Any]] = []
    for label, p in md_files:
        content, truncated, size = _safe_read_text(p, max_chars=MAX_ARTIFACT_CHARS)
        artifacts.append(
            {
                "name": label,
                "content": content,
                "truncated": truncated,
                "size": size,
            }
        )

    swarm_state = engine.load_swarm_state(rdir)
    swarm_summary = engine.summarize_run_swarm(rdir)
    swarm_detail: dict[str, Any] | None = None
    if swarm_state and swarm_summary:
        swarm_detail = {
            "summary": swarm_summary,
            "tasks": list(swarm_state.get("tasks") or []),
            "recent_posts": list((swarm_state.get("posts") or [])[-12:]),
        }

    script_hint = "python3 ~/.agents/skills/okf-flow/scripts/okf_flow.py"
    q_root = shlex.quote(target["flow_root_str"])
    q_run = shlex.quote(run_id)
    q_flow = shlex.quote(str(card["flow"]))
    commands = [
        {
            "label": "查看当前阶段指引 (next)",
            "cmd": f"{script_hint} next --root {q_root} --run {q_run}",
        },
        {
            "label": "检查当前阶段门禁 (check)",
            "cmd": f"{script_hint} check --root {q_root} --run {q_run}",
        },
        {
            "label": "推进到下一阶段 (advance)",
            "cmd": f"{script_hint} advance --root {q_root} --run {q_run} --approved",
        },
        {
            "label": "检查能力与环境 (doctor)",
            "cmd": f"{script_hint} doctor --root {q_root} --flow {q_flow}",
        },
        {
            "label": "结束并归档任务 (finish)",
            "cmd": f"{script_hint} finish --root {q_root} --run {q_run} --status completed",
        },
    ]
    if swarm_detail:
        commands.insert(
            1,
            {
                "label": "查看 Swarm 分片与黑板状态 (swarm status)",
                "cmd": f"{script_hint} swarm status --root {q_root} --run {q_run}",
            },
        )

    return HTTPStatus.OK, {
        "ok": True,
        "project": {
            "id": project_id,
            "name": target["name"],
            "flow_root": target["flow_root_str"],
            "repo_dir": target["repo_dir"],
        },
        "card": card,
        "step_spec": {
            "id": step_spec["id"],
            "name": step_spec["name"],
            "artifact": step_spec["artifact"],
            "gate": step_spec.get("gate", "auto"),
            "gate_label": step_spec.get("gate_label", ""),
            "when": step_spec.get("when", "always"),
            "optional": bool(step_spec.get("optional", False)),
            "allow_edit_code": bool(step_spec.get("allow_edit_code", False)),
            "allow_db_readonly": bool(step_spec.get("allow_db_readonly", False)),
            "needs": list(step_spec.get("needs") or []),
            "next_default": step_spec.get("next_default", "DONE"),
        }
        if step_spec
        else None,
        "swarm": swarm_detail,
        "artifacts": artifacts,
        "commands": commands,
    }


def _parse_bool_param(values: list[str] | None, default: bool = False) -> bool:
    if not values:
        return default
    raw = values[0].strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return default


def _is_valid_loopback_host_header(host_header: str) -> bool:
    if not host_header:
        return True
    raw = host_header.strip().lower()
    if raw.startswith("["):
        # IPv6 host header like [::1]:8765 or [::1]
        end = raw.find("]")
        if end == -1:
            return False
        hostname = raw[1:end]
    else:
        hostname = raw.split(":", 1)[0]
    return hostname in LOOPBACK_HOSTS


class OkfFlowUIServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        *,
        engine: Any,
        assets_dir: Path,
        root: str | None = None,
        registry: str | None = None,
        all_projects: bool = False,
        stale_hours: float = 24.0,
        quiet: bool = False,
    ) -> None:
        if not math.isfinite(stale_hours) or stale_hours <= 0:
            raise ValueError("stale_hours must be a finite positive number")
        host = server_address[0]
        if ":" in host:
            self.address_family = socket.AF_INET6
        self.bind_host = host
        self.engine = engine
        self.assets_dir = assets_dir.resolve()
        self.flow_root_arg = root
        self.registry_arg = registry
        self.all_projects_arg = all_projects
        self.default_stale_hours = stale_hours
        self.quiet = quiet
        super().__init__(server_address, handler_cls)

    def current_flow_roots(self) -> list[tuple[Path, dict[str, Any] | None]]:
        return resolve_ui_flow_roots(
            self.engine,
            root=self.flow_root_arg,
            registry=self.registry_arg,
            all_projects=self.all_projects_arg,
        )


class OkfFlowUIRequestHandler(BaseHTTPRequestHandler):
    server: OkfFlowUIServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:
        if not self.server.quiet:
            sys.stderr.write(f"[okf-flow ui] {self.address_string()} - {format % args}\n")

    def _send_common_headers(self, content_type: str, content_length: int, *, cache_control: str) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", cache_control)

    def _send_json(self, status: int, payload: dict[str, Any], *, head_only: bool = False) -> None:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self._send_common_headers(
            "application/json; charset=utf-8",
            len(body),
            cache_control="no-store",
        )
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _send_method_not_allowed(self) -> None:
        body = json.dumps(
            {
                "ok": False,
                "error": "okf-flow ui is strictly read-only; only GET and HEAD requests are allowed.",
            },
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Allow", "GET, HEAD")
        self._send_common_headers("application/json; charset=utf-8", len(body), cache_control="no-store")
        self.end_headers()
        self.wfile.write(body)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("do_"):
            return self._send_method_not_allowed
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def do_HEAD(self) -> None:
        self._handle_read(head_only=True)

    def do_GET(self) -> None:
        self._handle_read(head_only=False)

    def _handle_read(self, *, head_only: bool) -> None:
        if self.server.bind_host in LOOPBACK_HOSTS:
            host_hdr = self.headers.get("Host", "")
            if not _is_valid_loopback_host_header(host_hdr):
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"ok": False, "error": "Invalid Host header for loopback-only server."},
                    head_only=head_only,
                )
                return

        try:
            parsed = urlparse(self.path)
            path = parsed.path or "/"
            qs = parse_qs(parsed.query)

            if path.startswith("/api/"):
                self._handle_api(path, qs, head_only=head_only)
                return
            self._handle_static(path, head_only=head_only)
        except Exception as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": f"Internal server error: {type(exc).__name__}"},
                head_only=head_only,
            )

    def _handle_api(self, path: str, qs: dict[str, list[str]], *, head_only: bool) -> None:
        engine = self.server.engine
        flow_roots = self.server.current_flow_roots()

        if path == "/api/health":
            catalog = build_project_catalog(engine, flow_roots)
            local_now = engine.now_utc().astimezone()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "version": engine.VERSION,
                    "read_only": True,
                    "generated_at": local_now.strftime("%Y-%m-%d %H:%M"),
                    "project_count": len(catalog),
                },
                head_only=head_only,
            )
            return

        if path == "/api/board":
            project_filter = (qs.get("project") or [""])[0].strip() or None
            stage_filter = (qs.get("stage") or [""])[0].strip() or None
            include_closed = _parse_bool_param(qs.get("include_closed"), default=False)
            stale_raw = (qs.get("stale_hours") or [""])[0].strip()
            stale_hours = self.server.default_stale_hours
            if stale_raw:
                try:
                    stale_hours = float(stale_raw)
                    if not math.isfinite(stale_hours) or stale_hours <= 0:
                        raise ValueError("stale_hours must be > 0")
                except ValueError:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": f"Invalid stale_hours: `{stale_raw}`."},
                        head_only=head_only,
                    )
                    return

            payload = collect_board_api_data(
                engine,
                flow_roots,
                project_filter=project_filter,
                stage_filter=stage_filter,
                include_closed=include_closed,
                stale_hours=stale_hours,
            )
            self._send_json(HTTPStatus.OK, payload, head_only=head_only)
            return

        if path == "/api/run":
            project_id = (qs.get("project") or [""])[0].strip()
            run_id = (qs.get("run_id") or [""])[0].strip()
            status, payload = collect_run_detail(
                engine,
                flow_roots,
                project_id=project_id,
                run_id=run_id,
                stale_hours=self.server.default_stale_hours,
            )
            self._send_json(status, payload, head_only=head_only)
            return

        if path == "/api/overview":
            project_id = (qs.get("project") or [""])[0].strip() or None
            gvars_path = engine.resolve_global_vars_path(self.server.registry_arg)
            payload = collect_overview_data(
                engine, flow_roots, project_id=project_id, global_vars_path=gvars_path
            )
            self._send_json(HTTPStatus.OK, payload, head_only=head_only)
            return

        if path == "/api/doctor":
            project_id = (qs.get("project") or [""])[0].strip() or None
            flow_id = (qs.get("flow") or [""])[0].strip() or None
            gvars_path = engine.resolve_global_vars_path(self.server.registry_arg)
            try:
                payload = collect_doctor_data(
                    engine,
                    flow_roots,
                    project_id=project_id,
                    flow_id=flow_id,
                    global_vars_path=gvars_path,
                )
            except LookupError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": str(exc)}, head_only=head_only)
                return
            self._send_json(HTTPStatus.OK, payload, head_only=head_only)
            return

        self._send_json(
            HTTPStatus.NOT_FOUND,
            {"ok": False, "error": f"Unknown API endpoint: `{path}`."},
            head_only=head_only,
        )

    def _handle_static(self, raw_path: str, *, head_only: bool) -> None:
        decoded = unquote(raw_path)
        if "\\" in decoded or "\x00" in decoded:
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid path."}, head_only=head_only
            )
            return

        rel = "index.html" if decoded in ("", "/") else decoded.lstrip("/")
        segments = [seg for seg in rel.split("/") if seg]
        if any(seg in (".", "..") for seg in segments):
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": "Path traversal is not allowed."},
                head_only=head_only,
            )
            return

        assets_root = self.server.assets_dir
        target = (assets_root / rel).resolve()
        if not _is_contained_in(target, assets_root):
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": "Path outside static root."},
                head_only=head_only,
            )
            return

        if not target.is_file():
            self._send_json(
                HTTPStatus.NOT_FOUND, {"ok": False, "error": "File not found."}, head_only=head_only
            )
            return

        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif target.suffix == ".svg":
            ctype = "image/svg+xml"
        elif not ctype:
            ctype = "application/octet-stream"

        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self._send_common_headers(ctype, len(data), cache_control="no-cache")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)


def create_ui_server(
    engine: Any,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    root: str | None = None,
    registry: str | None = None,
    all_projects: bool = False,
    stale_hours: float = 24.0,
    quiet: bool = False,
) -> OkfFlowUIServer:
    assets_dir = Path(engine.UI_ASSETS_DIR).resolve()
    if not (assets_dir / "index.html").is_file():
        raise FileNotFoundError(f"UI assets missing at {assets_dir}")
    return OkfFlowUIServer(
        (host, int(port)),
        OkfFlowUIRequestHandler,
        engine=engine,
        assets_dir=assets_dir,
        root=root,
        registry=registry,
        all_projects=all_projects,
        stale_hours=stale_hours,
        quiet=quiet,
    )


def format_server_url(host: str, port: int) -> str:
    display_host = "127.0.0.1" if host == "0.0.0.0" else host
    if ":" in display_host and not display_host.startswith("["):
        return f"http://[{display_host}]:{port}"
    return f"http://{display_host}:{port}"


def serve_ui(
    engine: Any,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    root: str | None = None,
    registry: str | None = None,
    all_projects: bool = False,
    stale_hours: float = 24.0,
    open_browser: bool = False,
    as_json: bool = False,
) -> int:
    server = create_ui_server(
        engine,
        host=host,
        port=port,
        root=root,
        registry=registry,
        all_projects=all_projects,
        stale_hours=stale_hours,
        quiet=as_json,
    )
    bound_host, bound_port = server.server_address[:2]
    url = format_server_url(str(bound_host), int(bound_port))

    if as_json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "version": engine.VERSION,
                    "url": url,
                    "host": bound_host,
                    "port": bound_port,
                    "read_only": True,
                },
                ensure_ascii=False,
                allow_nan=False,
            ),
            flush=True,
        )
    else:
        print(f"OKF Flow UI v{engine.VERSION} running at {url}  (本机只读 · Ctrl+C 停止)", flush=True)
        if bound_host not in LOOPBACK_HOSTS:
            print(
                f"  [WARNING] Listening on non-loopback host `{bound_host}`. "
                "Prefer 127.0.0.1 unless you intentionally expose read-only workflow status.",
                file=sys.stderr,
                flush=True,
            )

    if open_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if not as_json:
            print("\nOKF Flow UI stopped.", flush=True)
    finally:
        server.server_close()
    return 0
