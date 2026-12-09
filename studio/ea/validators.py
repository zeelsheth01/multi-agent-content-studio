"""Deterministic Enterprise Architecture validators, Mermaid structural checks, and traceability builder."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from studio.ea.schemas import (
    ArchitectureModel,
    MermaidCheckResult,
    ResponsibleLayer,
    TraceabilityRow,
    ValidationIssue,
    ValidationReport,
    ValidationStage,
)

SECURITY_CHECKLIST_PATH = Path(__file__).resolve().parent / "security_checklist.json"

_FENCED_MERMAID_RE = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_FLOWCHART_HEADER_RE = re.compile(r"^(?:flowchart|graph)\s+(?:TD|TB|BT|RL|LR)\b", re.IGNORECASE)
_SEQUENCE_HEADER_RE = re.compile(r"^sequenceDiagram\b", re.IGNORECASE)
_ER_HEADER_RE = re.compile(r"^erDiagram\b", re.IGNORECASE)

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_FLOWCHART_SHAPE_OPEN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*(?:\(\(|\[\[|\[\(|\{\{|\[|\(|\{)")
_FLOWCHART_EDGE_SPLIT_RE = re.compile(
    r"(<-->|-\.->|-\.[^.\n]+?\.->|==>|<==>|==[^=\n]+?==>|--[^-\n]+?-->|-->|---|-\.-|===)"
)
_SEQUENCE_ARROW_SPLIT_RE = re.compile(r"(-->>|->>|-->|->|--x|-x|--\)|-\))")
_ER_REL_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_-]*)\s+([|o}{]{2}(?:--|\.\.)[|o}{]{2})\s+([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.+)$"
)
_ER_BLOCK_START_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*\{$")
_ER_ATTR_LINE_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_<>\[\]-]*\s+[A-Za-z_][A-Za-z0-9_-]*(?:\s+(?:PK|FK|UK)(?:,\s*(?:PK|FK|UK))*)?(?:\s+\"[^\"]*\")?$"
)


@lru_cache(maxsize=1)
def load_security_checklist(path: Path = SECURITY_CHECKLIST_PATH) -> dict[str, Any]:
    """Load the versioned baseline security checklist JSON."""
    return json.loads(path.read_text(encoding="utf-8"))


def compute_security_checklist_coverage(
    model: ArchitectureModel,
    *,
    industry: str | None = None,
    checklist_path: Path = SECURITY_CHECKLIST_PATH,
) -> tuple[float, list[str], str]:
    """Compute baseline security control coverage (`[0.0, 1.0]`) against `security_checklist.json`."""
    data = load_security_checklist(checklist_path)
    notice = str(data.get("notice", "project baseline, not a compliance standard"))
    items = list(data.get("generic_controls") or [])

    ind = (industry or model.industry or "").strip().lower()
    addons = data.get("industry_addons") or {}
    if ind in {"payments", "banking", "banking_payments", "fintech", "ecommerce", "e-commerce"} and "payments" in addons:
        items.extend(addons["payments"])
    elif ind in {"healthcare", "health", "clinical", "medtech"} and "healthcare" in addons:
        items.extend(addons["healthcare"])

    if not items:
        return 1.0, [], notice

    control_blobs = [
        f"{ctrl.name} {ctrl.threat_addressed} {ctrl.compliance_standard}".lower()
        for ctrl in model.security_controls
    ]
    combined = "\n".join(control_blobs)
    missing: list[str] = []
    covered = 0
    for item in items:
        keywords = [str(kw).lower() for kw in item.get("keywords", [])]
        if any(kw in combined for kw in keywords):
            covered += 1
        else:
            missing.append(str(item.get("title", item.get("control_key", ""))))

    ratio = round(covered / len(items), 4)
    return ratio, missing, notice


def _strip_mermaid_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().lower().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _check_balanced_quotes_and_brackets(
    lines: list[str],
    *,
    check_braces: bool = True,
) -> list[str]:
    """Check balanced double quotes per line and balanced (), [], {} outside quotes."""
    errors: list[str] = []
    stack: list[tuple[str, int]] = []
    pairs = {"(": ")", "[": "]", "{": "}"} if check_braces else {"(": ")", "[": "]"}
    closing = {v: k for k, v in pairs.items()}

    for lineno, line in enumerate(lines, start=1):
        in_quotes = False
        escaped = False
        for ch in line:
            if ch == "\\" and not escaped:
                escaped = True
                continue
            if ch == '"' and not escaped:
                in_quotes = not in_quotes
                escaped = False
                continue
            escaped = False
            if in_quotes:
                continue
            if ch in pairs:
                stack.append((ch, lineno))
            elif ch in closing:
                expected_open = closing[ch]
                if not stack or stack[-1][0] != expected_open:
                    errors.append(f"Line {lineno}: unmatched closing '{ch}'.")
                else:
                    stack.pop()
        if in_quotes:
            errors.append(f"Line {lineno}: unclosed double quote.")

    for open_ch, lineno in stack:
        errors.append(f"Line {lineno}: unclosed '{open_ch}'.")
    return errors


def _extract_flowchart_node_token(expr: str) -> tuple[str, bool]:
    """Return `(node_id, had_shape_definition)` from one side of a flowchart edge/line."""
    part = expr.strip()
    # Strip optional inline edge label like `|Yes|` at start of target
    if part.startswith("|"):
        end_pipe = part.find("|", 1)
        if end_pipe != -1:
            part = part[end_pipe + 1 :].strip()
    shape_match = _FLOWCHART_SHAPE_OPEN_RE.match(part)
    if shape_match:
        return shape_match.group(1), True
    return part, False


def _validate_flowchart(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    errors = _check_balanced_quotes_and_brackets(lines, check_braces=True)
    defined_nodes: set[str] = set()
    referenced_nodes: set[str] = set()
    subgraph_stack: list[int] = []

    for lineno, raw in enumerate(lines[1:], start=2):
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        lower = line.lower()
        if lower.startswith(("classdef ", "class ", "style ", "linkstyle ", "click ", "direction ")):
            continue
        if lower.startswith("subgraph "):
            subgraph_stack.append(lineno)
            sg_rest = line[9:].strip()
            sg_id = sg_rest.split("[")[0].split()[0] if sg_rest else ""
            if not _IDENT_RE.match(sg_id):
                errors.append(f"Line {lineno}: invalid subgraph identifier '{sg_rest}'.")
            else:
                defined_nodes.add(sg_id)
            continue
        if lower == "end":
            if not subgraph_stack:
                errors.append(f"Line {lineno}: unexpected 'end' without matching 'subgraph'.")
            else:
                subgraph_stack.pop()
            continue

        # Check invalid lone single-arrow syntax before edge splitting
        stripped_quotes = re.sub(r'"[^"]*"', '""', line)
        if re.search(r"(?<![-=.])->(?![>-])", stripped_quotes) or "=>" in stripped_quotes:
            errors.append(f"Line {lineno}: invalid flowchart arrow syntax (use `-->`, `-.->`, or `==>`).")
            continue

        parts = _FLOWCHART_EDGE_SPLIT_RE.split(line)
        if len(parts) > 1:
            # Edge chain: expr0, op, expr1, op, expr2, ...
            if len(parts) % 2 == 0:
                errors.append(f"Line {lineno}: malformed edge expression.")
                continue
            for idx in range(0, len(parts), 2):
                side = parts[idx].strip()
                if not side:
                    errors.append(f"Line {lineno}: empty node on edge.")
                    continue
                for sub_side in side.split("&"):
                    node_id, has_shape = _extract_flowchart_node_token(sub_side)
                    if not _IDENT_RE.match(node_id):
                        errors.append(f"Line {lineno}: invalid or incomplete node token '{sub_side.strip()}'.")
                        continue
                    referenced_nodes.add(node_id)
                    if has_shape:
                        defined_nodes.add(node_id)
        else:
            # Single node declaration line (`A[Web]` or `A`)
            node_id, has_shape = _extract_flowchart_node_token(line.rstrip(";"))
            if _IDENT_RE.match(node_id):
                defined_nodes.add(node_id)
                referenced_nodes.add(node_id)
            elif not has_shape:
                errors.append(f"Line {lineno}: invalid node declaration '{line}'.")

    for open_line in subgraph_stack:
        errors.append(f"Line {open_line}: unclosed 'subgraph' missing 'end'.")

    if not referenced_nodes and not defined_nodes:
        errors.append("Flowchart defines no nodes or edges.")
    elif defined_nodes:
        undefined = sorted(n for n in referenced_nodes if n not in defined_nodes)
        if undefined:
            errors.append(f"Undefined flowchart node ID(s): {', '.join(undefined)}.")

    return errors, sorted(defined_nodes), sorted(referenced_nodes)


def _validate_sequence(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    errors = _check_balanced_quotes_and_brackets(lines, check_braces=False)
    declared_participants: set[str] = set()
    referenced_participants: set[str] = set()
    block_stack: list[int] = []

    for lineno, raw in enumerate(lines[1:], start=2):
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        lower = line.lower()
        if lower.startswith(("participant ", "actor ")):
            rest = line.split(None, 1)[1].strip() if " " in line else ""
            pid = rest.split(" as ", 1)[0].strip() if " as " in rest else rest
            if not _IDENT_RE.match(pid):
                errors.append(f"Line {lineno}: invalid participant ID '{pid}'.")
            else:
                declared_participants.add(pid)
            continue
        if lower.startswith(("alt ", "opt ", "loop ", "par ", "critical ", "break ", "rect ")):
            block_stack.append(lineno)
            continue
        if lower.startswith(("else", "and", "option")):
            if not block_stack:
                errors.append(f"Line {lineno}: '{line.split()[0]}' outside block.")
            continue
        if lower == "end":
            if not block_stack:
                errors.append(f"Line {lineno}: unexpected 'end' without matching sequence block.")
            else:
                block_stack.pop()
            continue
        if lower.startswith(("note ", "activate ", "deactivate ", "autonumber", "title ")):
            continue

        parts = _SEQUENCE_ARROW_SPLIT_RE.split(line, maxsplit=1)
        if len(parts) != 3:
            errors.append(f"Line {lineno}: invalid sequenceDiagram syntax '{line}'.")
            continue
        src = parts[0].strip()
        rhs = parts[2].strip()
        if ":" not in rhs:
            errors.append(f"Line {lineno}: sequence message missing ': label'.")
            continue
        target, msg = rhs.split(":", 1)
        target = target.strip()
        if not _IDENT_RE.match(src):
            errors.append(f"Line {lineno}: invalid source participant '{src}'.")
        else:
            referenced_participants.add(src)
        if not _IDENT_RE.match(target):
            errors.append(f"Line {lineno}: invalid target participant '{target}'.")
        else:
            referenced_participants.add(target)
        if not msg.strip():
            errors.append(f"Line {lineno}: empty sequence message label.")

    for open_line in block_stack:
        errors.append(f"Line {open_line}: unclosed sequence block missing 'end'.")

    if not declared_participants and not referenced_participants:
        errors.append("sequenceDiagram contains no participants or interactions.")
    elif declared_participants:
        undefined = sorted(p for p in referenced_participants if p not in declared_participants)
        if undefined:
            errors.append(f"Undefined sequence participant ID(s): {', '.join(undefined)}.")

    return errors, sorted(declared_participants or referenced_participants), sorted(referenced_participants)


def _validate_er(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    errors = _check_balanced_quotes_and_brackets(lines, check_braces=False)
    defined_entities: set[str] = set()
    referenced_entities: set[str] = set()
    in_entity_block: int | None = None

    for lineno, raw in enumerate(lines[1:], start=2):
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if in_entity_block is not None:
            if line == "}":
                in_entity_block = None
                continue
            if not _ER_ATTR_LINE_RE.match(line):
                errors.append(f"Line {lineno}: invalid ER attribute line '{line}'.")
            continue

        block_match = _ER_BLOCK_START_RE.match(line)
        if block_match:
            ent = block_match.group(1)
            defined_entities.add(ent)
            referenced_entities.add(ent)
            in_entity_block = lineno
            continue
        if line == "}":
            errors.append(f"Line {lineno}: unexpected '}}' outside entity block.")
            continue

        rel_match = _ER_REL_RE.match(line)
        if not rel_match:
            errors.append(f"Line {lineno}: invalid erDiagram relationship syntax '{line}'.")
            continue
        e1, _card, e2, _label = rel_match.groups()
        referenced_entities.add(e1)
        referenced_entities.add(e2)

    if in_entity_block is not None:
        errors.append(f"Line {in_entity_block}: unclosed ER entity block missing '}}'.")
    if not defined_entities and not referenced_entities:
        errors.append("erDiagram defines no entities or relationships.")
    elif defined_entities:
        undefined = sorted(e for e in referenced_entities if e not in defined_entities)
        if undefined:
            errors.append(f"Undefined erDiagram entity ID(s): {', '.join(undefined)}.")

    return errors, sorted(defined_entities or referenced_entities), sorted(referenced_entities)


def _run_mermaid_cli(diagram_text: str, mmdc_path: str) -> tuple[bool, list[str]]:
    """Run optional `mmdc` binary if installed to validate real Mermaid parsing."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        src = Path(tmp_dir) / "diagram.mmd"
        out = Path(tmp_dir) / "diagram.svg"
        src.write_text(diagram_text, encoding="utf-8")
        proc = subprocess.run(
            [mmdc_path, "-i", str(src), "-o", str(out)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode == 0:
            return True, []
        err_msg = (proc.stderr or proc.stdout or f"mmdc exited with code {proc.returncode}").strip()
        return False, [err_msg]


def validate_mermaid_structure(
    diagram_text: str,
    *,
    diagram_name: str = "diagram",
    use_cli_if_available: bool = True,
) -> MermaidCheckResult:
    """Validate Mermaid syntax using pure-Python structural checks or `mermaid-cli` if installed."""
    cleaned = _strip_mermaid_fences(diagram_text)
    if not cleaned:
        return MermaidCheckResult(
            diagram_name=diagram_name,
            diagram_type="unknown",
            valid=False,
            mode_used="structural_python",
            errors=["Empty Mermaid diagram block (failed structural validation)."],
        )

    lines = cleaned.splitlines()
    first_content_line = next((ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("%%")), "")
    if _FLOWCHART_HEADER_RE.match(first_content_line):
        diagram_type = "flowchart"
        validator_fn = _validate_flowchart
    elif _SEQUENCE_HEADER_RE.match(first_content_line):
        diagram_type = "sequenceDiagram"
        validator_fn = _validate_sequence
    elif _ER_HEADER_RE.match(first_content_line):
        diagram_type = "erDiagram"
        validator_fn = _validate_er
    else:
        return MermaidCheckResult(
            diagram_name=diagram_name,
            diagram_type="unknown",
            valid=False,
            mode_used="structural_python",
            errors=[
                f"Missing or unsupported Mermaid header '{first_content_line}' "
                "(expected `flowchart <DIR>`, `erDiagram`, or `sequenceDiagram`)."
            ],
        )

    non_comment_lines = [first_content_line] + [
        ln for ln in lines[lines.index(next(ln for ln in lines if ln.strip() == first_content_line)) + 1 :]
    ]
    errors, defined_nodes, referenced_nodes = validator_fn(non_comment_lines)

    mmdc_path = shutil.which("mmdc") if use_cli_if_available else None
    if mmdc_path and not errors:
        cli_ok, cli_errors = _run_mermaid_cli(cleaned, mmdc_path)
        return MermaidCheckResult(
            diagram_name=diagram_name,
            diagram_type=diagram_type,
            valid=cli_ok,
            mode_used="mermaid_cli",
            errors=cli_errors,
            defined_nodes=defined_nodes,
            referenced_nodes=referenced_nodes,
        )

    return MermaidCheckResult(
        diagram_name=diagram_name,
        diagram_type=diagram_type,
        valid=len(errors) == 0,
        mode_used="structural_python",
        errors=errors,
        defined_nodes=defined_nodes,
        referenced_nodes=referenced_nodes,
    )


def build_traceability_matrix(model: ArchitectureModel) -> tuple[list[TraceabilityRow], float]:
    """Build deterministic requirement-to-component traceability rows and compute coverage."""
    if not model.requirements:
        return [], 0.0

    cap_by_req: dict[str, list[str]] = {r.id: [] for r in model.requirements}
    for cap in model.capabilities:
        for rid in cap.requirement_ids:
            if rid in cap_by_req:
                cap_by_req[rid].append(cap.id)

    ctrl_by_req: dict[str, list[str]] = {r.id: [] for r in model.requirements}
    for ctrl in model.security_controls:
        for rid in ctrl.requirement_ids:
            if rid in ctrl_by_req:
                ctrl_by_req[rid].append(ctrl.id)

    apps_by_cap: dict[str, list[str]] = {}
    for app in model.applications:
        for cid in app.capability_ids:
            apps_by_cap.setdefault(cid, []).append(app.id)

    entities_by_app: dict[str, list[str]] = {}
    for ent in model.data_entities:
        for oid in ent.effective_owners():
            entities_by_app.setdefault(oid, []).append(ent.id)

    infra_by_app: dict[str, list[str]] = {}
    for inf in model.infrastructure_components:
        for aid in inf.hosted_application_ids:
            infra_by_app.setdefault(aid, []).append(inf.id)

    ctrls_by_asset: dict[str, list[str]] = {}
    for ctrl in model.security_controls:
        for asset_id in ctrl.protects_asset_ids:
            ctrls_by_asset.setdefault(asset_id, []).append(ctrl.id)

    rows: list[TraceabilityRow] = []
    satisfied_count = 0
    for req in model.requirements:
        cids = sorted(set(cap_by_req.get(req.id, [])))
        aids = sorted({aid for cid in cids for aid in apps_by_cap.get(cid, [])})
        dids = sorted({did for aid in aids for did in entities_by_app.get(aid, [])})
        iids = sorted({iid for aid in aids for iid in infra_by_app.get(aid, [])})
        sids = sorted(
            set(ctrl_by_req.get(req.id, []))
            | {sid for aid in aids for sid in ctrls_by_asset.get(aid, [])}
            | {sid for did in dids for sid in ctrls_by_asset.get(did, [])}
            | {sid for iid in iids for sid in ctrls_by_asset.get(iid, [])}
        )
        satisfied = bool(cids or sids)
        if satisfied:
            satisfied_count += 1
        rows.append(
            TraceabilityRow(
                requirement_id=req.id,
                requirement_text=req.text,
                req_type=req.req_type,
                capability_ids=cids,
                application_ids=aids,
                data_entity_ids=dids,
                infrastructure_ids=iids,
                security_control_ids=sids,
                satisfied=satisfied,
            )
        )

    coverage = round(satisfied_count / len(model.requirements), 4)
    return rows, coverage


def _check_referential_integrity(model: ArchitectureModel) -> list[ValidationIssue]:
    """Run first: verify unique IDs across all elements and valid referenced IDs."""
    issues: list[ValidationIssue] = []
    seen: dict[str, ResponsibleLayer] = {}
    for layer, elem in model.all_elements():
        if elem.id in seen:
            issues.append(
                ValidationIssue(
                    validator_name="referential_integrity",
                    severity="error",
                    message=f"Duplicate element ID '{elem.id}' found across model.",
                    element_ids=[elem.id],
                    responsible_layer=layer,
                )
            )
        else:
            seen[elem.id] = layer

    req_ids = {r.id for r in model.requirements}
    cap_ids = {c.id for c in model.capabilities}
    app_ids = {a.id for a in model.applications}
    int_ids = {i.id for i in model.integrations}
    all_asset_ids = (
        app_ids
        | {d.id for d in model.data_entities}
        | {inf.id for inf in model.infrastructure_components}
        | int_ids
        | {p.id for p in model.processes}
    )

    def _flag_dangling(ref_ids: list[str], valid_set: set[str], owner_id: str, target_desc: str, layer: ResponsibleLayer) -> None:
        missing = [rid for rid in ref_ids if rid and rid not in valid_set]
        if missing:
            issues.append(
                ValidationIssue(
                    validator_name="referential_integrity",
                    severity="error",
                    message=f"Element '{owner_id}' references unknown {target_desc} ID(s): {', '.join(missing)}.",
                    element_ids=[owner_id, *missing],
                    responsible_layer=layer,
                )
            )

    for cap in model.capabilities:
        _flag_dangling(cap.requirement_ids, req_ids, cap.id, "Requirement", "business_arch")
    for proc in model.processes:
        _flag_dangling(proc.supporting_application_ids, app_ids, proc.id, "Application", "business_process")
        _flag_dangling(proc.capability_ids, cap_ids, proc.id, "Capability", "business_process")
    for app in model.applications:
        _flag_dangling(app.capability_ids, cap_ids, app.id, "Capability", "software_arch")
        _flag_dangling(app.integration_ids, int_ids, app.id, "Integration", "software_arch")
    for integ in model.integrations:
        endpoints = [ep for ep in (integ.source_application_id, integ.target_application_id) if ep]
        _flag_dangling(endpoints, app_ids, integ.id, "Application", "software_arch")
    for ent in model.data_entities:
        _flag_dangling(ent.effective_owners(), app_ids, ent.id, "Application", "data_arch")
    for infra in model.infrastructure_components:
        _flag_dangling(infra.hosted_application_ids, app_ids, infra.id, "Application", "cloud_infra")
    for ctrl in model.security_controls:
        _flag_dangling(ctrl.protects_asset_ids, all_asset_ids, ctrl.id, "Asset", "security_arch")
        _flag_dangling(ctrl.requirement_ids, req_ids, ctrl.id, "Requirement", "security_arch")

    return issues


def validate_architecture_model(
    model: ArchitectureModel,
    *,
    stage: ValidationStage = "full",
    rendered_output: str | None = None,
    use_mermaid_cli: bool = True,
    extra_issues: list[ValidationIssue] | None = None,
) -> ValidationReport:
    """Run referential integrity, deterministic checks scoped to `stage`, and structural Mermaid validation."""
    issues = _check_referential_integrity(model)
    if extra_issues:
        issues.extend(extra_issues)

    req_ids = {r.id for r in model.requirements}
    cap_ids = {c.id for c in model.capabilities}
    app_ids = {a.id for a in model.applications}

    checks_passed = 0
    stage_totals: dict[ValidationStage, int] = {
        "business_and_process": 3,
        "software_arch": 6,
        "mvp": 7,
        "cloud_infra": 8,
        "full": 9,
    }
    total_checks = stage_totals.get(stage, 9)

    run_software_checks = stage in {"software_arch", "mvp", "cloud_infra", "full"}
    run_data_checks = stage in {"mvp", "cloud_infra", "full"}
    run_cloud_checks = stage in {"cloud_infra", "full"}
    run_security_and_assumption_checks = stage == "full"

    # 1. Requirement coverage (checked at all stages)
    satisfied_reqs = {rid for cap in model.capabilities for rid in cap.requirement_ids if rid in req_ids} | {
        rid for ctrl in model.security_controls for rid in ctrl.requirement_ids if rid in req_ids
    }
    uncovered_reqs = [r for r in model.requirements if r.id not in satisfied_reqs]
    if not model.requirements:
        issues.append(
            ValidationIssue(
                validator_name="requirement_coverage",
                severity="error",
                message="Architecture model defines zero requirements.",
                element_ids=[],
                responsible_layer="orchestrator",
            )
        )
    elif uncovered_reqs:
        for req in uncovered_reqs:
            resp_layer: ResponsibleLayer = (
                "security_arch" if (run_security_and_assumption_checks and req.req_type == "compliance") else "business_arch"
            )
            issues.append(
                ValidationIssue(
                    validator_name="requirement_coverage",
                    severity="error",
                    message=f"Requirement '{req.id}' is not mapped to any Capability or SecurityControl.",
                    element_ids=[req.id],
                    responsible_layer=resp_layer,
                )
            )
    else:
        checks_passed += 1

    # Stage 1b: Capability ownership & Process bottleneck hypothesis references (at business_and_process stage)
    if stage == "business_and_process":
        cap_own_ok = True
        for cap in model.capabilities:
            if not cap.owning_department.strip():
                cap_own_ok = False
                issues.append(
                    ValidationIssue(
                        validator_name="capability_ownership",
                        severity="error",
                        message=f"Capability '{cap.id}' must declare an owning_department.",
                        element_ids=[cap.id],
                        responsible_layer="business_arch",
                    )
                )
        for proc in model.processes:
            valid_step_ids = {s.step_id for s in proc.structured_steps}
            for hyp in proc.bottleneck_hypotheses:
                if valid_step_ids:
                    bad_steps = [sid for sid in hyp.step_ids if sid not in valid_step_ids]
                    if not hyp.step_ids or bad_steps:
                        cap_own_ok = False
                        issues.append(
                            ValidationIssue(
                                validator_name="process_bottleneck_hygiene",
                                severity="error",
                                message=(
                                    f"Bottleneck hypothesis '{hyp.hypothesis_id or hyp.description[:32]}' "
                                    f"in process '{proc.id}' must reference valid step IDs (invalid: {bad_steps})."
                                ),
                                element_ids=[proc.id, *bad_steps],
                                responsible_layer="business_process",
                            )
                        )
        if cap_own_ok:
            checks_passed += 1

    if run_software_checks:
        # 2. Capability support
        supported_caps = {cid for app in model.applications for cid in app.capability_ids if cid in cap_ids}
        unsupported_caps = [c for c in model.capabilities if not c.manual and c.id not in supported_caps]
        if unsupported_caps:
            for cap in unsupported_caps:
                issues.append(
                    ValidationIssue(
                        validator_name="capability_support",
                        severity="error",
                        message=f"Capability '{cap.id}' ({cap.name}) has no supporting Application and manual=False.",
                        element_ids=[cap.id],
                        responsible_layer="software_arch",
                    )
                )
        else:
            checks_passed += 1

        # 3. Application ownership
        app_owner_ok = True
        for app in model.applications:
            valid_caps = [cid for cid in app.capability_ids if cid in cap_ids]
            if not valid_caps or not app.owning_department.strip():
                app_owner_ok = False
                issues.append(
                    ValidationIssue(
                        validator_name="application_ownership",
                        severity="error",
                        message=f"Application '{app.id}' must support >=1 valid Capability and declare an owning_department.",
                        element_ids=[app.id],
                        responsible_layer="software_arch",
                    )
                )
        if app_owner_ok:
            checks_passed += 1

    if run_data_checks:
        # 4. Data ownership (exact 1 valid owning application)
        data_owner_ok = True
        for ent in model.data_entities:
            owners = ent.effective_owners()
            valid_owners = [oid for oid in owners if oid in app_ids]
            if len(owners) != 1 or len(valid_owners) != 1:
                data_owner_ok = False
                issues.append(
                    ValidationIssue(
                        validator_name="data_ownership",
                        severity="error",
                        message=f"DataEntity '{ent.id}' must have exactly 1 valid owning Application (found {len(owners)}).",
                        element_ids=[ent.id, *owners],
                        responsible_layer="data_arch",
                    )
                )
        if data_owner_ok:
            checks_passed += 1

    if run_software_checks:
        # 5. Integration validity (2 valid existing endpoints)
        integ_ok = True
        for integ in model.integrations:
            src = integ.source_application_id.strip()
            tgt = integ.target_application_id.strip()
            if not src or not tgt or src not in app_ids or tgt not in app_ids or src == tgt:
                integ_ok = False
                issues.append(
                    ValidationIssue(
                        validator_name="integration_validity",
                        severity="error",
                        message=(
                            f"Integration '{integ.id}' must link two distinct existing Applications "
                            f"(source='{src}', target='{tgt}')."
                        ),
                        element_ids=[integ.id, *(x for x in (src, tgt) if x)],
                        responsible_layer="software_arch",
                    )
                )
        if integ_ok:
            checks_passed += 1

    if run_security_and_assumption_checks:
        # 6. Sensitive data protection
        protected_assets = {aid for ctrl in model.security_controls for aid in ctrl.protects_asset_ids}
        sensitive_ok = True
        for ent in model.data_entities:
            if ent.marked_sensitive() and ent.id not in protected_assets:
                sensitive_ok = False
                issues.append(
                    ValidationIssue(
                        validator_name="sensitive_data_protection",
                        severity="error",
                        message=f"Sensitive DataEntity '{ent.id}' ({ent.sensitivity_level}) lacks a SecurityControl.",
                        element_ids=[ent.id],
                        responsible_layer="security_arch",
                    )
                )
        if sensitive_ok:
            checks_passed += 1

    if run_cloud_checks:
        # 7. Hosting coverage
        hosted_apps = {aid for infra in model.infrastructure_components for aid in infra.hosted_application_ids}
        hosting_ok = True
        for app in model.applications:
            if app.id not in hosted_apps:
                hosting_ok = False
                issues.append(
                    ValidationIssue(
                        validator_name="hosting_coverage",
                        severity="error",
                        message=f"Application '{app.id}' is not hosted on any InfrastructureComponent.",
                        element_ids=[app.id],
                        responsible_layer="cloud_infra",
                    )
                )
        if hosting_ok:
            checks_passed += 1

    # 8. Mermaid structural validation across all model diagrams & optional rendered_output
    diagram_specs: list[tuple[str, str, ResponsibleLayer]] = []
    for proc in model.processes:
        if proc.mermaid_diagram.strip():
            diagram_specs.append((f"process:{proc.id}", proc.mermaid_diagram, "business_process"))
    if model.data_er_diagram.strip():
        diagram_specs.append(("data_er_diagram", model.data_er_diagram, "data_arch"))
    if model.deployment_diagram.strip():
        diagram_specs.append(("deployment_diagram", model.deployment_diagram, "cloud_infra"))
    for name, block in model.mermaid_diagrams.items():
        if block.strip():
            diagram_specs.append((name, block, "report_exporter"))
    if rendered_output:
        for idx, block in enumerate(_FENCED_MERMAID_RE.findall(rendered_output), start=1):
            diagram_specs.append((f"rendered_block_{idx}", block, "report_exporter"))

    mermaid_results: list[MermaidCheckResult] = []
    mermaid_ok = not any(i.validator_name == "mermaid_structural_validation" for i in issues)
    mode_used: str = "structural_python"
    for dname, dtext, dlayer in diagram_specs:
        res = validate_mermaid_structure(dtext, diagram_name=dname, use_cli_if_available=use_mermaid_cli)
        mermaid_results.append(res)
        if res.mode_used == "mermaid_cli":
            mode_used = "mermaid_cli"
        if not res.valid:
            mermaid_ok = False
            issues.append(
                ValidationIssue(
                    validator_name="mermaid_structural_validation",
                    severity="error",
                    message=f"Diagram '{dname}' failed structural validation ({res.mode_used}): {'; '.join(res.errors)}",
                    element_ids=[dname],
                    responsible_layer=dlayer,
                )
            )
    if mermaid_ok:
        checks_passed += 1
    mermaid_rate = (
        round(sum(1 for r in mermaid_results if r.valid) / len(mermaid_results), 4)
        if mermaid_results
        else 1.0
    )

    if stage == "full":
        # 9. Assumption hygiene
        assumption_ok = True
        for asm in model.assumptions:
            if not asm.confirmed_by_user:
                labeled = asm.labeled_in_output or ("unconfirmed" in asm.output_label.lower())
                if rendered_output:
                    lower_out = rendered_output.lower()
                    id_hit = asm.id.lower() in lower_out
                    if id_hit:
                        pos = lower_out.find(asm.id.lower())
                        window = lower_out[max(0, pos - 40) : min(len(lower_out), pos + 160)]
                        labeled = "unconfirmed" in window
                    else:
                        labeled = False
                if not labeled:
                    assumption_ok = False
                    issues.append(
                        ValidationIssue(
                            validator_name="assumption_hygiene",
                            severity="error",
                            message=f"Unconfirmed Assumption '{asm.id}' must be explicitly labeled as unconfirmed in output.",
                            element_ids=[asm.id],
                            responsible_layer="orchestrator",
                        )
                    )
        if assumption_ok:
            checks_passed += 1

    trace_rows, req_coverage = build_traceability_matrix(model)
    sec_cov, _missing_sec, sec_notice = compute_security_checklist_coverage(model)
    consistency = round(checks_passed / total_checks, 4)
    has_errors = any(iss.severity == "error" for iss in issues)

    return ValidationReport(
        stage=stage,
        passed=not has_errors,
        issues=issues,
        requirement_coverage=req_coverage,
        cross_layer_consistency=consistency,
        mermaid_validity_rate=mermaid_rate,
        mermaid_validation_mode="mermaid_cli" if mode_used == "mermaid_cli" else "structural_python",
        security_checklist_coverage=sec_cov,
        security_checklist_notice=sec_notice,
        needs_verification_count=model.needs_verification_count,
        traceability_matrix=trace_rows,
        mermaid_results=mermaid_results,
    )
