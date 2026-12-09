"""Offline tests for Milestone 4a: Software, Data, Cloud, Security agents, chunking, stage validation, and PIPELINE_MODE."""

from __future__ import annotations

from pathlib import Path

from studio.config import StudioSettings
from studio.ea.agents import cloud_infra_node, data_architecture_node, security_architecture_node, software_architecture_node
from studio.ea.diagrams import render_deployment_diagram, render_er_diagram
from studio.ea.schemas import (
    Application,
    ArchitectureModel,
    Assumption,
    Capability,
    DataEntity,
    EntityRelationship,
    InfrastructureComponent,
    Integration,
    Requirement,
    SoftwareArchitectureOutput,
    StyleRecommendation,
)
from studio.ea.validators import compute_security_checklist_coverage, validate_architecture_model, validate_mermaid_structure
from studio.graph.workflow import resume_ea_after_assumptions, run_ea_layers, run_ea_orchestration
from studio.llm.client import LLMProvider, StudioLLMClient
from studio.metrics import filter_real_metrics, load_audit_log, load_metrics, load_real_metrics, load_runs_log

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


def test_full_pipeline_runs_all_layers_and_passes_full_validation(tmp_path, monkeypatch) -> None:
    import studio.rag.store as rag_store_mod

    monkeypatch.setattr(rag_store_mod, "PROFILES_DIR", tmp_path)
    cfg = _mock_settings(pipeline_mode="full")

    paused = run_ea_orchestration(
        brief=COMPLETE_BRIEF,
        industry_id="ecommerce",
        profile_id="apex_ecommerce",
        settings=cfg,
        require_human_checkpoints=True,
    )
    resumed = resume_ea_after_assumptions(
        paused,
        confirmed_assumption_ids=[a["id"] for a in paused["architecture_model"]["assumptions"]],
        settings=cfg,
    )
    done = run_ea_layers(resumed, settings=cfg, pipeline_mode="full")

    assert done["checkpoint_stage"] == "validation_report_ready"
    agents = [t["agent"] for t in done["agent_telemetry"]]
    assert agents == [
        "orchestrator",
        "business_architecture",
        "business_process",
        "software_architecture",
        "data_architecture",
        "cloud_infra",
        "security_architecture",
    ]
    rep = done["validation_report"]
    assert rep["stage"] == "full"
    assert rep["passed"] is True, rep["issues"]
    assert rep["requirement_coverage"] == 1.0
    assert rep["cross_layer_consistency"] == 1.0
    assert rep["mermaid_validity_rate"] == 1.0
    assert rep["security_checklist_coverage"] > 0.0
    assert rep["security_checklist_notice"] == "project baseline, not a compliance standard"

    model = done["architecture_model"]
    assert model["recommended_style"] == "modular_monolith"
    assert model["style_driving_requirement_ids"]
    assert model["data_er_diagram"].startswith("erDiagram")
    assert model["deployment_diagram"].startswith("flowchart TD")
    assert all(r["assessment_label"] == "assessment, needs expert review" for r in model["risks"])
    # Vendor example APP-2 without source_ref must be flagged needs_verification=True, no pricing_note
    vendor_app = next(a for a in model["applications"] if a["vendor"])
    assert vendor_app["needs_verification"] is True
    assert vendor_app["pricing_note"] == ""

    # All telemetry/metrics/audit/logs remain MOCK and excluded from real metrics
    saved = next(m for m in load_metrics() if m.run_id == done["run_id"])
    assert saved.mode == "MOCK" and saved.is_mock is True
    assert done["run_id"] not in {m.run_id for m in filter_real_metrics(load_metrics())}
    assert done["run_id"] not in {m.run_id for m in load_real_metrics()}
    audit_hits = [a for a in load_audit_log(limit=20) if a.run_id == done["run_id"]]
    assert audit_hits and all(a.mode == "MOCK" for a in audit_hits)
    run_logs = [r for r in load_runs_log(limit=20) if r.get("run_id") == done["run_id"]]
    assert len(run_logs) == 1 and run_logs[0]["mode"] == "MOCK"


def test_mvp_pipeline_skips_cloud_and_security_and_passes_mvp_validation(tmp_path, monkeypatch) -> None:
    import studio.rag.store as rag_store_mod

    monkeypatch.setattr(rag_store_mod, "PROFILES_DIR", tmp_path)
    cfg = _mock_settings(pipeline_mode="mvp")

    done = run_ea_orchestration(
        brief=COMPLETE_BRIEF,
        industry_id="ecommerce",
        profile_id="apex_ecommerce",
        settings=cfg,
        pipeline_mode="mvp",
        require_human_checkpoints=False,
    )
    assert done["checkpoint_stage"] == "validation_report_ready"
    agents = [t["agent"] for t in done["agent_telemetry"]]
    assert agents == [
        "orchestrator",
        "business_architecture",
        "business_process",
        "software_architecture",
        "data_architecture",
    ]
    assert done["architecture_model"]["infrastructure_components"] == []
    assert done["architecture_model"]["security_controls"] == []
    rep = done["validation_report"]
    assert rep["stage"] == "mvp"
    assert rep["passed"] is True, rep["issues"]


def test_stage_aware_validation_progression_from_partial_to_full() -> None:
    model = ArchitectureModel(
        requirements=[Requirement(id="REQ-1", text="Process orders", req_type="functional")],
        capabilities=[Capability(id="CAP-1", name="Orders", owning_department="Ops", requirement_ids=["REQ-1"])],
        applications=[
            Application(
                id="APP-1",
                name="Storefront",
                purpose="Handle orders",
                owning_department="Ops",
                capability_ids=["CAP-1"],
            )
        ],
        data_entities=[
            DataEntity(
                id="DATA-1",
                name="CustomerCard",
                attributes=["card_id"],
                owning_application_id="APP-1",
                sensitivity_level="restricted",
            )
        ],
        assumptions=[Assumption(id="ASM-1", text="Initial scale assumption", confirmed_by_user=True)],
    )

    assert validate_architecture_model(model, stage="software_arch", use_mermaid_cli=False).passed is True
    assert validate_architecture_model(model, stage="mvp", use_mermaid_cli=False).passed is True
    # Cloud stage catches missing hosting coverage
    cloud_rep = validate_architecture_model(model, stage="cloud_infra", use_mermaid_cli=False)
    assert cloud_rep.passed is False
    assert {i.validator_name for i in cloud_rep.issues} == {"hosting_coverage"}
    # Full stage catches BOTH hosting_coverage and sensitive_data_protection
    full_rep = validate_architecture_model(model, stage="full", use_mermaid_cli=False)
    assert full_rep.passed is False
    assert {i.validator_name for i in full_rep.issues} == {"hosting_coverage", "sensitive_data_protection"}


def test_per_agent_token_caps_chunking_and_json_retry() -> None:
    seen_calls: list[tuple[str, int | None]] = []
    chunk_counter = 0

    class ChunkAndRetryProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 20
        last_output_tokens = 40

        def generate_structured(self, *, role, user_prompt, response_model, max_output_tokens_override=None, **_kwargs):
            nonlocal chunk_counter
            seen_calls.append((role, max_output_tokens_override))
            if role == "ea_software_arch":
                chunk_counter += 1
                if chunk_counter == 1:
                    raise ValueError("Simulated truncated JSON")
                if chunk_counter == 2:
                    payload = SoftwareArchitectureOutput(
                        applications=[
                            Application(
                                id="APP-1",
                                name="App 1",
                                purpose="P1",
                                owning_department="Ops",
                                capability_ids=["CAP-1"],
                            ),
                            Application(
                                id="APP-2",
                                name="App 2",
                                purpose="P2",
                                owning_department="Ops",
                                capability_ids=["CAP-1"],
                            ),
                        ],
                        integrations=[],
                        style_recommendation=StyleRecommendation(recommended_style="monolith"),
                        has_more_items=True,
                    )
                    return response_model.model_validate(payload.model_dump()), 100
                payload2 = SoftwareArchitectureOutput(
                    applications=[
                        Application(
                            id="APP-3",
                            name="App 3",
                            purpose="P3",
                            owning_department="Ops",
                            capability_ids=["CAP-1"],
                        ),
                    ],
                    integrations=[],
                    has_more_items=False,
                )
                return response_model.model_validate(payload2.model_dump()), 80
            from studio.llm.demo_responses import build_demo_response

            return response_model.model_validate(build_demo_response(role, user_prompt)), 100

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings(
        layer_max_items=2,
        software_arch_max_output_tokens=1111,
        data_arch_max_output_tokens=2222,
        cloud_infra_max_output_tokens=3333,
        security_arch_max_output_tokens=4444,
    )
    llm = StudioLLMClient(cfg, provider=ChunkAndRetryProvider())
    state = {
        "run_id": "ea_chunk_test",
        "industry_id": "ecommerce",
        "tokens_used": 0,
        "token_budget": 120000,
        "pending_diagram_issues": [],
        "architecture_model": ArchitectureModel(
            requirements=[Requirement(id="REQ-1", text="Process orders", req_type="functional")],
            capabilities=[Capability(id="CAP-1", name="Orders", owning_department="Ops", requirement_ids=["REQ-1"])],
        ).model_dump(),
    }

    s_out = software_architecture_node(state, llm, cfg)
    state.update(s_out)
    assert len(s_out["architecture_model"]["applications"]) == 3
    assert seen_calls == [
        ("ea_software_arch", 1111),  # 1st failed -> retry once
        ("ea_software_arch", 1111),  # retry succeeded (chunk 0 -> has_more_items=True)
        ("ea_software_arch", 1111),  # chunk 1 -> merged APP-3
    ]

    d_out = data_architecture_node(state, llm, cfg)
    state.update(d_out)
    c_out = cloud_infra_node(state, llm, cfg)
    state.update(c_out)
    sec_out = security_architecture_node(state, llm, cfg)

    assert ("ea_data_arch", 2222) in seen_calls
    assert ("ea_cloud_infra", 3333) in seen_calls
    assert ("ea_security_arch", 4444) in seen_calls
    assert sec_out["architecture_model"]["security_controls"]


def test_second_json_failure_records_validation_issue_instead_of_crashing() -> None:
    class AlwaysTruncatedProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 0
        last_output_tokens = 0

        def generate_structured(self, **_kwargs):
            raise ValueError("EOF while parsing JSON")

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings()
    llm = StudioLLMClient(cfg, provider=AlwaysTruncatedProvider())
    out = software_architecture_node(
        {
            "run_id": "ea_json_fail",
            "tokens_used": 0,
            "token_budget": 120000,
            "pending_diagram_issues": [],
            "architecture_model": ArchitectureModel().model_dump(),
        },
        llm,
        cfg,
    )
    issues = out["pending_diagram_issues"]
    assert len(issues) == 1
    assert issues[0]["validator_name"] == "layer_json_generation"
    assert issues[0]["responsible_layer"] == "software_arch"


def test_deterministic_er_and_deployment_renderers_sanitize_labels() -> None:
    apps = [
        Application(
            id="APP-1",
            name='Checkout "Portal" [v2]\n(Public)',
            purpose="Storefront",
            owning_department="Ops",
            capability_ids=["CAP-1"],
        ),
        Application(
            id="APP-2",
            name="A --> B; click A call alert()",
            purpose="Ledger",
            owning_department="Ops",
            capability_ids=["CAP-1"],
        ),
    ]
    entities = [
        DataEntity(
            id="DATA-1",
            name='Order "Header" [2026]',
            attributes=["order_id", "total amount ($)", "status"],
            owning_application_id="APP-1",
            sensitivity_level="internal",
        ),
        DataEntity(
            id="DATA-2",
            name="Payment\nAudit",
            attributes=["audit_id", "order_id"],
            owning_application_id="APP-2",
            sensitivity_level="restricted",
        ),
    ]
    rels = [
        EntityRelationship(
            from_entity_id="DATA-1",
            to_entity_id="DATA-2",
            cardinality="one_to_many",
            label="logs; click X call hack()",
        )
    ]
    infra = [
        InfrastructureComponent(
            id="INFRA-1",
            name='Cluster [Prod] "Primary"',
            component_type="compute_cluster",
            hosted_application_ids=["APP-1", "APP-2"],
            resilience_notes="Multi-AZ",
        )
    ]
    integs = [
        Integration(
            id="INT-1",
            source_application_id="APP-1",
            target_application_id="APP-2",
            protocol="REST",
            data_exchanged="Orders",
        )
    ]

    er = render_er_diagram(entities, rels)
    dep = render_deployment_diagram(infra, apps, integs)

    er_check = validate_mermaid_structure(er, diagram_name="er", use_cli_if_available=False)
    dep_check = validate_mermaid_structure(dep, diagram_name="dep", use_cli_if_available=False)
    assert er_check.valid is True, er_check.errors
    assert dep_check.valid is True, dep_check.errors
    assert "call alert()" not in dep.lower()


def test_vendor_product_and_pricing_text_force_needs_verification() -> None:
    app_prod = Application(
        id="APP-P1",
        name="Orders Service",
        purpose="Backed by PostgreSQL and Redis for fast checkout",
        owning_department="Ops",
        capability_ids=["CAP-1"],
        needs_verification=False,
        source_ref=None,
    )
    infra_price = InfrastructureComponent(
        id="INF-P1",
        component_type="managed_database",
        hosted_application_ids=["APP-P1"],
        resilience_notes="Estimated $120 per month licensing cost",
        needs_verification=False,
        source_ref="",
    )
    app_sourced = Application(
        id="APP-P2",
        name="Gateway",
        purpose="Uses PostgreSQL per user architecture notes",
        owning_department="Ops",
        capability_ids=["CAP-1"],
        source_ref="user_brief:section_2",
    )
    assert app_prod.needs_verification is True
    assert infra_price.needs_verification is True
    assert app_sourced.needs_verification is False


def test_security_checklist_hand_computed_and_industry_addons_exclusive() -> None:
    from studio.ea.schemas import SecurityControl

    # Generic baseline has 8 controls; payments adds 2 (total 10); healthcare adds 2 (total 10).
    base_model = ArchitectureModel(
        industry="saas_startup",
        security_controls=[
            SecurityControl(
                id="SEC-1",
                name="OAuth Auth & RBAC",
                protects_asset_ids=["APP-1"],
                threat_addressed="Unauthorized access; also uses PCI tokenization and PHI consent logs",
            )
        ],
    )
    # Only authn_mfa + authz_rbac (2 of 8 = 0.25) apply; payments & healthcare keywords ignored for saas_startup!
    cov_saas, _, notice = compute_security_checklist_coverage(base_model, industry="saas_startup")
    assert notice == "project baseline, not a compliance standard"
    assert cov_saas == 0.25

    # For banking_payments: 2 generic + 2 payments add-ons (tokenization, pci/payment) = 4 of 10 = 0.40
    cov_pay, _, _ = compute_security_checklist_coverage(base_model, industry="banking_payments")
    assert cov_pay == 0.4

    # For healthcare: 2 generic + 2 healthcare add-ons (phi, consent) = 4 of 10 = 0.40
    cov_hc, _, _ = compute_security_checklist_coverage(base_model, industry="healthcare")
    assert cov_hc == 0.4


def test_single_call_respects_layer_max_items_cap() -> None:
    class OversizedLayerProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 10
        last_output_tokens = 20

        def generate_structured(self, *, response_model, **_kwargs):
            apps = [
                Application(
                    id=f"APP-{i}",
                    name=f"App {i}",
                    purpose="Service",
                    owning_department="Ops",
                    capability_ids=["CAP-1"],
                )
                for i in range(1, 11)
            ]
            payload = SoftwareArchitectureOutput(applications=apps, has_more_items=False)
            return response_model.model_validate(payload.model_dump()), 100

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings(layer_max_items=3)
    out = software_architecture_node(
        {
            "run_id": "ea_cap_limit",
            "tokens_used": 0,
            "token_budget": 120000,
            "pending_diagram_issues": [],
            "architecture_model": ArchitectureModel(
                capabilities=[Capability(id="CAP-1", name="Orders", owning_department="Ops", requirement_ids=["REQ-1"])]
            ).model_dump(),
        },
        StudioLLMClient(cfg, provider=OversizedLayerProvider()),
        cfg,
    )
    assert len(out["architecture_model"]["applications"]) == 3
