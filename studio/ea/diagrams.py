"""Deterministic Mermaid flowchart renderer, label sanitizer, and bounded repair helper."""

from __future__ import annotations

import re
from typing import Callable

from studio.ea.schemas import (
    MermaidRepairOutput,
    Process,
    ResponsibleLayer,
    ValidationIssue,
)
from studio.ea.validators import validate_mermaid_structure
from studio.llm.client import StudioLLMClient

_SAFE_ID_CHAR_RE = re.compile(r"[^A-Za-z0-9_-]")
_EDGE_ARROW_INJECTION_RE = re.compile(r"(?:<-->|-\.->|==>|<==>|-->|---|-\.-|===|->|=>)")
_MERMAID_DIRECTIVE_RE = re.compile(
    r"\b(?:click|call|href|subgraph|end|classdef|linkstyle|style|flowchart|graph)\b",
    re.IGNORECASE,
)


def sanitize_mermaid_id(raw: str, fallback: str = "N") -> str:
    """Sanitize a node identifier into a valid Mermaid identifier `[A-Za-z_][A-Za-z0-9_-]*`."""
    cleaned = _SAFE_ID_CHAR_RE.sub("_", (raw or "").strip())
    if not cleaned:
        return fallback
    if not (cleaned[0].isalpha() or cleaned[0] == "_"):
        cleaned = f"{fallback}_{cleaned}"
    return cleaned[:48]


def sanitize_mermaid_label(raw: str, fallback: str = "Step", max_len: int = 80) -> str:
    """Strip newlines, quotes, brackets, arrows, and Mermaid directives from label text."""
    text = (raw or "").replace("\r\n", " ").replace("\n", " ").replace("\r", " ").replace("\t", " ")
    text = _EDGE_ARROW_INJECTION_RE.sub(" to ", text)
    # Remove/neutralize syntax-breaking characters & statement separators
    for bad, rep in (
        ('"', "'"),
        ("`", "'"),
        ("[", " "),
        ("]", " "),
        ("(", " "),
        (")", " "),
        ("{", " "),
        ("}", " "),
        (";", ","),
        ("|", "/"),
        ("<", " "),
        (">", " "),
    ):
        text = text.replace(bad, rep)
    # Neutralize `click <id> call ...` style directive sequences inside node labels
    text = _MERMAID_DIRECTIVE_RE.sub(lambda m: m.group(0).lower() + "_ref", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return fallback
    return text[:max_len].strip()


def render_process_flowchart(process: Process) -> str:
    """Deterministically render a `Process` into a sanitized `flowchart TD` diagram."""
    steps = process.structured_steps
    if not steps:
        # Fallback if a legacy Process only populated string `steps`
        if not process.steps:
            return ""
        lines = ["flowchart TD"]
        prev_id = ""
        for idx, step_text in enumerate(process.steps, start=1):
            sid = sanitize_mermaid_id(f"S{idx}", fallback="S")
            lbl = sanitize_mermaid_label(step_text, fallback=f"Step {idx}")
            lines.append(f'  {sid}["{lbl}"]')
            if prev_id:
                lines.append(f"  {prev_id} --> {sid}")
            prev_id = sid
        return "\n".join(lines)

    lines = ["flowchart TD"]
    id_map: dict[str, str] = {}
    declared_order: list[str] = []
    for idx, step in enumerate(steps, start=1):
        safe_id = sanitize_mermaid_id(step.step_id, fallback=f"S{idx}")
        while safe_id in id_map.values():
            safe_id = f"{safe_id}_{idx}"
        id_map[step.step_id] = safe_id
        declared_order.append(safe_id)

        safe_label = sanitize_mermaid_label(step.label, fallback=f"Step {idx}")
        safe_actor = sanitize_mermaid_label(step.actor, fallback="")
        display = f"{safe_label} - {safe_actor}" if safe_actor else safe_label
        if step.step_type == "decision":
            lines.append(f'  {safe_id}{{"{display}"}}')
        else:
            lines.append(f'  {safe_id}["{display}"]')

    emitted_edges = 0
    for tr in process.transitions:
        src = id_map.get(tr.from_step_id)
        dst = id_map.get(tr.to_step_id)
        if not src or not dst or src == dst:
            continue
        cond = sanitize_mermaid_label(tr.condition_label, fallback="", max_len=36)
        if cond:
            lines.append(f"  {src} -->|{cond}| {dst}")
        else:
            lines.append(f"  {src} --> {dst}")
        emitted_edges += 1

    if emitted_edges == 0 and len(declared_order) >= 2:
        for a, b in zip(declared_order, declared_order[1:]):
            lines.append(f"  {a} --> {b}")

    return "\n".join(lines)


def resolve_mermaid_with_repair(
    *,
    diagram_name: str,
    process: Process,
    responsible_layer: ResponsibleLayer = "business_process",
    llm: StudioLLMClient | None = None,
    repair_fn: Callable[[str, list[str]], str] | None = None,
    use_cli_if_available: bool = False,
) -> tuple[str, list[ValidationIssue], str]:
    """Produce a structurally validated Mermaid diagram or omit it cleanly with a `ValidationIssue`.

    - When `process.raw_mermaid` is empty, uses deterministic `render_process_flowchart(process)`.
    - When `process.raw_mermaid` is supplied by an LLM/fixture, runs structural validation and allows
      at most ONE bounded repair retry passing the structural errors back. If it still fails, omits
      the diagram (`""`) and returns a `ValidationIssue`.
    """
    issues: list[ValidationIssue] = []

    if process.raw_mermaid.strip():
        candidate = process.raw_mermaid.strip()
        first_res = validate_mermaid_structure(
            candidate,
            diagram_name=diagram_name,
            use_cli_if_available=use_cli_if_available,
        )
        if first_res.valid:
            return candidate, [], f"Passed structural validation ({first_res.mode_used})."

        # One bounded repair retry passing structural validation errors back
        repaired = ""
        if repair_fn is not None:
            repaired = repair_fn(candidate, first_res.errors)
        elif llm is not None:
            repair_prompt = (
                f"DIAGRAM_NAME: {diagram_name}\n"
                f"STRUCTURAL_VALIDATION_ERRORS: {'; '.join(first_res.errors)}\n"
                f"ORIGINAL_MERMAID:\n{candidate}\n"
                "Fix ONLY the syntax errors so this Mermaid flowchart passes structural validation."
            )
            rep_out, _tok = llm.generate_structured(
                role="ea_mermaid_repair",
                system_prompt=(
                    "You repair broken Mermaid flowchart diagrams. Return only valid Mermaid syntax "
                    "with defined node IDs, balanced brackets/quotes/subgraphs, and `-->` edges."
                ),
                user_prompt=repair_prompt,
                response_model=MermaidRepairOutput,
            )
            repaired = rep_out.mermaid_diagram.strip()

        second_res = validate_mermaid_structure(
            repaired,
            diagram_name=diagram_name,
            use_cli_if_available=use_cli_if_available,
        )
        if second_res.valid:
            return repaired, [], f"Passed structural validation after 1 repair retry ({second_res.mode_used})."

        # Second failure: omit invalid diagram and record explicit ValidationIssue
        err_detail = "; ".join(second_res.errors or first_res.errors)
        issues.append(
            ValidationIssue(
                validator_name="mermaid_structural_validation",
                severity="error",
                message=(
                    f"Diagram '{diagram_name}' omitted after failing structural validation twice "
                    f"({second_res.mode_used}): {err_detail}"
                ),
                element_ids=[process.id],
                responsible_layer=responsible_layer,
            )
        )
        return "", issues, f"Omitted diagram after structural validation failure: {err_detail}"

    rendered = render_process_flowchart(process)
    if not rendered:
        return "", [], "No process steps to render."

    res = validate_mermaid_structure(
        rendered,
        diagram_name=diagram_name,
        use_cli_if_available=use_cli_if_available,
    )
    if res.valid:
        return rendered, [], f"Passed structural validation ({res.mode_used})."

    err_detail = "; ".join(res.errors)
    issues.append(
        ValidationIssue(
            validator_name="mermaid_structural_validation",
            severity="error",
            message=f"Rendered diagram '{diagram_name}' failed structural validation ({res.mode_used}): {err_detail}",
            element_ids=[process.id],
            responsible_layer=responsible_layer,
        )
    )
    return "", issues, f"Omitted diagram after structural validation failure: {err_detail}"
