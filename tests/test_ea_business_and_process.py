"""Offline unit tests for Milestone 3: Business Arch, Business Process, Mermaid rendering/repair, stage validation, and MOCK exclusion."""

from __future__ import annotations

from pathlib import Path

from studio.config import StudioSettings
from studio.ea.agents import business_architecture_node, business_process_node
from studio.ea.diagrams import render_process_flowchart, resolve_mermaid_with_repair
from studio.ea.schemas import (
    ArchitectureModel,
    Assumption,
    BottleneckHypothesis,
    BusinessArchitectureOutput,
    BusinessProcessOutput,
    Capability,
    DepartmentResponsibility,
    MermaidRepairOutput,
    Process,
    ProcessStep,
    ProcessTransition,
    Requirement,
)
from studio.ea.validators import validate_architecture_model, validate_mermaid_structure
from studio.graph.workflow import resume_ea_after_assumptions, run_ea_business_and_process, run_ea_orchestration
from studio.llm.client import LLMProvider, StudioLLMClient
from studio.metrics import filter_real_metrics, load_audit_log, load_metrics, load_real_metrics, load_runs_log, record_run_metric
from studio.schemas import RunMetric

COMPLETE_BRIEF = (
    "E-commerce retail platform with 500 employees across 5 warehouses. "
    "Departments cover storefront, payments, inventory, and delivery fulfillment. "
    "Existing systems: legacy ERP and spreadsheets. "
    "Must meet payment-card security compliance (PCI-DSS). "
    "Budget: medium ($150k/yr). Scale: 50,000 daily orders targeting 2x growth. "
    "Top priorities: zero overselling and fast checkout."
)


def _mock_settings(**overrides: object) -> StudioSettings:
    return StudioSettings(gemini_api_key="", demo_mode=True, llm_provider="mock", **overrides)  # type: ignore[arg-type]


def test_stage_aware_validation_partial_vs_full_and_dangling_req() -> None:
    partial_model = ArchitectureModel(
        requirements=[
            Requirement(id="REQ-1", text="Accept online orders", req_type="functional"),
            Requirement(id="REQ-2", text="Keep audit logs", req_type="compliance"),
        ],
        capabilities=[
            Capability(id="CAP-1", name="Orders", owning_department="Sales", requirement_ids=["REQ-1"]),
            Capability(id="CAP-2", name="Audit", owning_department="Compliance", requirement_ids=["REQ-2"]),
        ],
        processes=[
            Process(
                id="PROC-1",
                name="Order Flow",
                capability_ids=["CAP-1"],
                structured_steps=[
                    ProcessStep(step_id="S1", label="Create Order", actor="Sales", step_type="task"),
                    ProcessStep(step_id="S2", label="Confirm Stock", actor="Ops", step_type="decision"),
                ],
                transitions=[ProcessTransition(from_step_id="S1", to_step_id="S2")],
                bottleneck_hypotheses=[
                    BottleneckHypothesis(
                        hypothesis_id="BH-1",
                        step_ids=["S2"],
                        description="Stock sync lag",
                        status_label="fact",  # Forced by validator to hypothesis, needs verification
                    )
                ],
                mermaid_diagram='flowchart TD\n  S1["Create Order"] --> S2{"Confirm Stock"}',
            )
        ],
        assumptions=[Assumption(id="ASM-1", text="Single currency", confirmed_by_user=False)],
    )
    assert partial_model.processes[0].bottleneck_hypotheses[0].status_label == "hypothesis, needs verification"

    # Partial model passes at business_and_process stage (does NOT fail for missing App/Data/Infra/Security)
    stage_rep = validate_architecture_model(partial_model, stage="business_and_process", use_mermaid_cli=False)
    assert stage_rep.passed is True
    assert stage_rep.issues == []
    assert stage_rep.requirement_coverage == 1.0

    # Same partial model fails at full stage because capabilities lack apps and unconfirmed assumption isn't labeled
    full_rep = validate_architecture_model(partial_model, stage="full", use_mermaid_cli=False)
    assert full_rep.passed is False
    assert {i.validator_name for i in full_rep.issues} >= {"capability_support", "assumption_hygiene"}

    # Dangling requirement ID on capability is caught at business_and_process
    partial_model.capabilities[0].requirement_ids = ["REQ-MISSING"]
    bad_rep = validate_architecture_model(partial_model, stage="business_and_process", use_mermaid_cli=False)
    assert bad_rep.passed is False
    assert any(i.validator_name == "referential_integrity" and "REQ-MISSING" in i.message for i in bad_rep.issues)
    uncovered = [i for i in bad_rep.issues if i.validator_name == "requirement_coverage"]
    assert uncovered and uncovered[0].element_ids == ["REQ-1"]
    assert uncovered[0].responsible_layer == "business_arch"


def test_deterministic_mermaid_renderer_escapes_special_chars_and_blocks_injection() -> None:
    proc = Process(
        id="PROC-INJ",
        name="Malicious Labels",
        structured_steps=[
            ProcessStep(
                step_id="S1",
                label='Check "Order" [Item]\n(Fast) | {Urgent}',
                actor="Sales",
                step_type="task",
            ),
            ProcessStep(
                step_id="S2",
                label="A --> B; click A call alert()",
                actor="Risk",
                step_type="decision",
            ),
        ],
        transitions=[ProcessTransition(from_step_id="S1", to_step_id="S2", condition_label='Yes "OK" | Next')],
    )
    rendered = render_process_flowchart(proc)
    assert "\nclick " not in rendered.lower()
    assert "; click " not in rendered.lower()
    assert "call alert()" not in rendered.lower()
    res = validate_mermaid_structure(rendered, use_cli_if_available=False)
    assert res.valid is True, res.errors
    assert res.defined_nodes == ["S1", "S2"]
    assert res.referenced_nodes == ["S1", "S2"]


def test_bad_llm_diagram_triggers_exact_one_repair_retry_and_omits_on_second_failure() -> None:
    # Case A: First bad, repair returns valid -> 1 repair call, valid diagram returned
    repair_calls: list[str] = []

    class RepairOnceProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 10
        last_output_tokens = 20

        def generate_structured(self, *, role, user_prompt, response_model, **_kwargs):
            repair_calls.append(user_prompt)
            return response_model.model_validate(
                MermaidRepairOutput(mermaid_diagram='flowchart TD\n  S1["Start"] --> S2["Done"]').model_dump()
            ), 50

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    proc_bad = Process(
        id="PROC-R1",
        name="Broken Raw Diagram",
        raw_mermaid='flowchart TD\n  S1["Unclosed --> MissingNode',
    )
    diagram, issues, note = resolve_mermaid_with_repair(
        diagram_name="process:PROC-R1",
        process=proc_bad,
        llm=StudioLLMClient(_mock_settings(), provider=RepairOnceProvider()),
    )
    assert len(repair_calls) == 1
    assert "structural validation" in note.lower()
    assert issues == []
    assert "S1" in diagram

    # Case B: Both bad -> exact 1 repair attempt, omits diagram, records ValidationIssue
    second_calls: list[int] = []

    class StillBrokenProvider(RepairOnceProvider):
        def generate_structured(self, *, role, user_prompt, response_model, **_kwargs):
            second_calls.append(1)
            return response_model.model_validate(
                MermaidRepairOutput(mermaid_diagram="not valid mermaid -> broken").model_dump()
            ), 50

    omitted_diagram, issues_fail, fail_note = resolve_mermaid_with_repair(
        diagram_name="process:PROC-FAIL",
        process=proc_bad,
        llm=StudioLLMClient(_mock_settings(), provider=StillBrokenProvider()),
    )
    assert len(second_calls) == 1
    assert omitted_diagram == ""
    assert "structural validation" in fail_note.lower()
    assert len(issues_fail) == 1
    assert issues_fail[0].validator_name == "mermaid_structural_validation"
    assert issues_fail[0].responsible_layer == "business_process"


def test_max_processes_token_caps_bottlenecks_and_unconfirmed_assumptions(tmp_path, monkeypatch) -> None:
    import studio.rag.store as rag_store_mod

    monkeypatch.setattr(rag_store_mod, "PROFILES_DIR", tmp_path)
    seen_caps: list[tuple[str, int | None]] = []

    class CaptureCapsProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 10
        last_output_tokens = 20

        def generate_structured(self, *, role, response_model, max_output_tokens_override=None, **_kwargs):
            seen_caps.append((role, max_output_tokens_override))
            if role == "ea_business_arch":
                payload = BusinessArchitectureOutput(
                    departments=[DepartmentResponsibility(name="Ops", responsibilities="Fulfillment")],
                    capabilities=[
                        Capability(id="CAP-1", name="Orders", owning_department="Ops", requirement_ids=["REQ-1"])
                    ],
                    new_assumptions=[
                        Assumption(
                            id="ASM-NEW",
                            text="Shipping via 3PL carriers",
                            rationale="Not confirmed in brief",
                            confirmed_by_user=True,  # Node must force False
                        )
                    ],
                )
                return response_model.model_validate(payload.model_dump()), 100

            # Return 6 processes when max_processes=3 to verify truncation
            many_procs = [
                Process(
                    id=f"PROC-{i}",
                    name=f"Workflow {i}",
                    capability_ids=["CAP-1"],
                    structured_steps=[
                        ProcessStep(step_id="S1", label="Start", actor="Ops", step_type="task"),
                        ProcessStep(step_id="S2", label="Finish", actor="Ops", step_type="task"),
                    ],
                    transitions=[ProcessTransition(from_step_id="S1", to_step_id="S2")],
                    bottleneck_hypotheses=[
                        BottleneckHypothesis(
                            hypothesis_id=f"BH-{i}",
                            step_ids=["S2"],
                            description="Queue wait at S2",
                            status_label="definite fact",  # Forced to hypothesis, needs verification
                        )
                    ],
                )
                for i in range(1, 7)
            ]
            return response_model.model_validate(BusinessProcessOutput(processes=many_procs).model_dump()), 120

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings(
        max_processes=3,
        business_arch_max_output_tokens=1111,
        business_process_max_output_tokens=999,
    )
    llm = StudioLLMClient(cfg, provider=CaptureCapsProvider())
    state = {
        "run_id": "ea_caps",
        "brief": COMPLETE_BRIEF,
        "industry_id": "ecommerce",
        "profile_id": "apex_ecommerce",
        "tokens_used": 0,
        "token_budget": 120000,
        "architecture_model": ArchitectureModel(
            requirements=[Requirement(id="REQ-1", text="Process orders", req_type="functional")],
            assumptions=[Assumption(id="ASM-1", text="Unconfirmed baseline", confirmed_by_user=False)],
        ).model_dump(),
    }

    ba_out = business_architecture_node(state, llm, cfg)
    state.update(ba_out)
    bp_out = business_process_node(state, llm, cfg)

    assert seen_caps == [("ea_business_arch", 1111), ("ea_business_process", 999)]
    # Unconfirmed assumptions preserved & forced confirmed_by_user=False and flagged [UNCONFIRMED]
    asms = ba_out["architecture_model"]["assumptions"]
    assert all(a["confirmed_by_user"] is False and a["output_label"] == "[UNCONFIRMED]" for a in asms)
    # MAX_PROCESSES respected
    procs = bp_out["architecture_model"]["processes"]
    assert len(procs) == 3
    # Bottlenecks labeled as hypotheses referencing valid step IDs
    for p in procs:
        for bh in p["bottleneck_hypotheses"]:
            assert bh["status_label"] == "hypothesis, needs verification"
            assert bh["step_ids"] == ["S2"]


def test_ea_pipeline_stage_flow_and_mock_metrics_exclusion(tmp_path, monkeypatch) -> None:
    import studio.rag.store as rag_store_mod

    monkeypatch.setattr(rag_store_mod, "PROFILES_DIR", tmp_path)
    cfg = _mock_settings()

    paused = run_ea_orchestration(
        brief=COMPLETE_BRIEF,
        industry_id="ecommerce",
        profile_id="apex_ecommerce",
        settings=cfg,
        require_human_checkpoints=True,
    )
    resumed = resume_ea_after_assumptions(
        paused,
        confirmed_assumption_ids=["ASM-1"],
        settings=cfg,
    )
    done = run_ea_business_and_process(resumed, settings=cfg)

    assert done["checkpoint_stage"] == "layers_pending"
    assert any("layers pending" in log.lower() for log in done["agent_logs"])
    assert done["validation_report"]["stage"] == "business_and_process"
    assert done["validation_report"]["passed"] is True
    assert done["tokens_used"] > 0
    agents_ran = [t["agent"] for t in done["agent_telemetry"]]
    assert agents_ran == ["orchestrator", "business_architecture", "business_process"]

    # Confirm MOCK tagging in metrics, logs, and audit log — and exclusion from real metrics
    all_metrics = load_metrics()
    saved = next(m for m in all_metrics if m.run_id == done["run_id"])
    assert saved.mode == "MOCK"
    assert saved.is_mock is True
    assert done["run_id"] not in {m.run_id for m in filter_real_metrics(all_metrics)}
    assert done["run_id"] not in {m.run_id for m in load_real_metrics()}

    # Add one synthetic real metric to verify filter_real_metrics keeps real and excludes MOCK
    real_metric = RunMetric(
        run_id="ea_real_probe",
        pack_id="ecommerce",
        profile_id="apex_ecommerce",
        brief="Real run check",
        mode="gemini",
        is_mock=False,
        revision_rounds=1,
        initial_score=8,
        final_score=9,
        traceable_fact_ratio=1.0,
        estimated_tokens=1500,
        estimated_cost_usd=0.002,
        duration_seconds=3.2,
    )
    record_run_metric(real_metric)
    real_only = load_real_metrics()
    assert any(m.run_id == "ea_real_probe" for m in real_only)
    assert all(not m.is_mock and m.mode == "gemini" for m in real_only)

    audit = load_audit_log(limit=10)
    ea_audits = [a for a in audit if a.run_id == done["run_id"]]
    assert ea_audits and all(a.mode == "MOCK" for a in ea_audits)

    runs_log = [r for r in load_runs_log(limit=10) if r.get("run_id") == done["run_id"]]
    assert len(runs_log) == 1 and runs_log[0]["mode"] == "MOCK"
