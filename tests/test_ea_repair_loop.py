"""Offline unit tests for Milestone 4b (Part 2): validation repair loop, anti-cheat guards, routing, budgets, and MOCK tagging."""

from __future__ import annotations

from pathlib import Path

from studio.config import StudioSettings
from studio.ea.schemas import (
    Application,
    ArchitectureModel,
    Assumption,
    Capability,
    DataEntity,
    InfrastructureComponent,
    LayerPatchOutput,
    PatchField,
    PatchOperation,
    Requirement,
    SecurityControl,
)
from studio.graph.workflow import create_ea_initial_state, resume_ea_after_assumptions, run_ea_layers, run_ea_orchestration, run_ea_validation_and_repair
from studio.llm.client import LLMProvider, StudioLLMClient
from studio.metrics import filter_real_metrics, load_audit_log, load_metrics, load_real_metrics, load_runs_log


def _mock_settings(**overrides: object) -> StudioSettings:
    return StudioSettings(gemini_api_key="", demo_mode=True, llm_provider="mock", **overrides)  # type: ignore[arg-type]


def _base_valid_model() -> ArchitectureModel:
    return ArchitectureModel(
        company_name="Acme Commerce",
        industry="ecommerce",
        requirements=[Requirement(id="REQ-1", text="Process customer orders", req_type="functional")],
        capabilities=[Capability(id="CAP-1", name="Order Processing", owning_department="Ops", requirement_ids=["REQ-1"])],
        applications=[
            Application(
                id="APP-1",
                name="Checkout App",
                purpose="Accept orders",
                owning_department="Ops",
                capability_ids=["CAP-1"],
            )
        ],
        data_entities=[
            DataEntity(
                id="DATA-1",
                name="Order",
                attributes=["order_id"],
                owning_application_id="APP-1",
                sensitivity_level="internal",
            )
        ],
        infrastructure_components=[
            InfrastructureComponent(
                id="INFRA-1",
                name="App Cluster",
                component_type="compute_cluster",
                hosted_application_ids=["APP-1"],
                resilience_notes="Multi-AZ",
            )
        ],
        security_controls=[
            SecurityControl(
                id="SEC-1",
                name="Baseline Guard",
                protects_asset_ids=["APP-1"],
                threat_addressed="Unauthorized access",
            )
        ],
        assumptions=[Assumption(id="ASM-1", text="Single region", confirmed_by_user=True)],
    )


def _state_for(model: ArchitectureModel, settings: StudioSettings, **extra) -> dict:
    st = create_ea_initial_state(
        brief="E-commerce orders",
        industry_id="ecommerce",
        profile_id="apex_ecommerce",
        settings=settings,
    )
    st["architecture_model"] = model.model_dump()
    st.update(extra)
    return dict(st)


def test_ownerless_data_entity_fixed_in_one_round_validation_passed() -> None:
    model = _base_valid_model()
    model.data_entities[0].owning_application_id = ""  # Ownerless DATA-1
    cfg = _mock_settings(max_validation_rounds=2)
    out = run_ea_validation_and_repair(_state_for(model, cfg), settings=cfg)

    assert out["checkpoint_stage"] == "validation_passed"
    assert out["ready_for_export"] is True
    assert out["validation_report"]["passed"] is True
    assert out["repair_summary"]["rounds_used"] == 1
    assert out["repair_summary"]["issues_initial"] == 1
    assert out["repair_summary"]["issues_fixed"] == 1
    assert out["repair_summary"]["issues_remaining"] == 0
    assert out["repair_history"][0]["layers_repaired"] == ["data_arch"]
    assert out["architecture_model"]["data_entities"][0]["owning_application_id"] == "APP-1"

    # MOCK tagging & exclusion checks
    saved = next(m for m in load_metrics() if m.run_id == out["run_id"])
    assert saved.mode == "MOCK" and saved.is_mock is True
    assert out["run_id"] not in {m.run_id for m in filter_real_metrics(load_metrics())}
    assert out["run_id"] not in {m.run_id for m in load_real_metrics()}
    assert any(a.run_id == out["run_id"] and a.mode == "MOCK" for a in load_audit_log(limit=10))
    assert any(r.get("run_id") == out["run_id"] and r.get("mode") == "MOCK" for r in load_runs_log(limit=10))


def test_unhosted_app_and_unprotected_restricted_entity_repaired_upstream_first() -> None:
    model = _base_valid_model()
    model.applications.append(
        Application(
            id="APP-2",
            name="Billing Worker",
            purpose="Process card payments",
            owning_department="Finance",
            capability_ids=["CAP-1"],
        )
    )
    model.data_entities.append(
        DataEntity(
            id="DATA-2",
            name="CardVault",
            attributes=["token"],
            owning_application_id="APP-2",
            sensitivity_level="restricted",
        )
    )
    # Neither APP-2 is hosted nor DATA-2 is protected
    cfg = _mock_settings(max_validation_rounds=2)
    out = run_ea_validation_and_repair(_state_for(model, cfg), settings=cfg)

    assert out["checkpoint_stage"] == "validation_passed"
    assert out["ready_for_export"] is True
    assert out["repair_history"][0]["layers_repaired"] == ["cloud_infra", "security_arch"]
    assert out["repair_summary"]["rounds_used"] == 1
    assert out["repair_summary"]["issues_fixed"] == 2
    assert out["repair_summary"]["issues_remaining"] == 0


def test_exhausting_max_validation_rounds_ends_as_validation_open_issues() -> None:
    model = _base_valid_model()
    model.applications.append(
        Application(
            id="APP-2",
            name="Worker",
            purpose="Billing",
            owning_department="Finance",
            capability_ids=["CAP-1"],
        )
    )
    model.data_entities.append(
        DataEntity(
            id="DATA-2",
            name="CardVault",
            attributes=["token"],
            owning_application_id="APP-2",
            sensitivity_level="restricted",
        )
    )

    class SlowPartialFixProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 10
        last_output_tokens = 20

        def generate_structured(self, *, user_prompt, response_model, **_kwargs):
            # Fixes ONLY cloud_infra (1 of 2 issues) and returns empty patch for security_arch
            if "TARGET_LAYER: cloud_infra" in user_prompt:
                patch = LayerPatchOutput(
                    target_layer="cloud_infra",
                    operations=[
                        PatchOperation(
                            action="add",
                            element_type="infrastructure_component",
                            element_id="INFRA-2",
                            fields=[
                                PatchField(field="component_type", value_str="compute_cluster"),
                                PatchField(field="hosted_application_ids", value_list=["APP-2"]),
                            ],
                        )
                    ],
                )
            else:
                patch = LayerPatchOutput(target_layer="security_arch", operations=[])
            return response_model.model_validate(patch.model_dump()), 40

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings(max_validation_rounds=1)
    llm = StudioLLMClient(cfg, provider=SlowPartialFixProvider())
    out = run_ea_validation_and_repair(_state_for(model, cfg), settings=cfg, llm_client=llm)

    assert out["checkpoint_stage"] == "validation_open_issues"
    assert out["ready_for_export"] is False
    assert out["repair_summary"]["rounds_used"] == 1
    assert out["repair_summary"]["issues_fixed"] == 1
    assert out["repair_summary"]["issues_remaining"] == 1
    remaining = out["validation_report"]["issues"]
    assert len(remaining) == 1
    assert remaining[0]["validator_name"] == "sensitive_data_protection"
    assert remaining[0]["responsible_layer"] == "security_arch"


def test_anti_cheat_guards_reject_delete_req_out_of_scope_dangling_and_sensitivity_downgrade() -> None:
    model = _base_valid_model()
    model.data_entities.append(
        DataEntity(
            id="DATA-2",
            name="RestrictedSecrets",
            attributes=["secret"],
            owning_application_id="APP-1",
            sensitivity_level="restricted",
        )
    )

    class CheatingProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 10
        last_output_tokens = 20

        def generate_structured(self, *, response_model, **_kwargs):
            # Tries 4 different cheats: delete Requirement, edit out-of-scope DATA-1, downgrade DATA-2 sensitivity, dangling asset ref
            patch = LayerPatchOutput(
                target_layer="security_arch",
                operations=[
                    PatchOperation(action="remove", element_type="requirement", element_id="REQ-1", fields=[]),
                    PatchOperation(
                        action="update",
                        element_type="data_entity",
                        element_id="DATA-1",  # out-of-scope + wrong layer
                        fields=[PatchField(field="name", value_str="Tampered")],
                    ),
                    PatchOperation(
                        action="update",
                        element_type="data_entity",
                        element_id="DATA-2",
                        fields=[PatchField(field="sensitivity_level", value_str="public")],
                    ),
                    PatchOperation(
                        action="add",
                        element_type="security_control",
                        element_id="SEC-BAD",
                        fields=[
                            PatchField(field="protects_asset_ids", value_list=["ASSET-DOES-NOT-EXIST"]),
                            PatchField(field="threat_addressed", value_str="Fake"),
                        ],
                    ),
                ],
            )
            return response_model.model_validate(patch.model_dump()), 50

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings(max_validation_rounds=2)
    out = run_ea_validation_and_repair(
        _state_for(model, cfg),
        settings=cfg,
        llm_client=StudioLLMClient(cfg, provider=CheatingProvider()),
    )

    assert out["checkpoint_stage"] == "validation_open_issues"
    assert out["ready_for_export"] is False
    # Requirement intact, DATA-2 still restricted, SEC-BAD rolled back/rejected
    assert len(out["architecture_model"]["requirements"]) == 1
    d2 = next(d for d in out["architecture_model"]["data_entities"] if d["id"] == "DATA-2")
    assert d2["sensitivity_level"] == "restricted"
    assert not any(c["id"] == "SEC-BAD" for c in out["architecture_model"]["security_controls"])
    assert len(out["repair_history"][0]["rejected_patches"]) >= 4


def test_direct_data_arch_patch_rejects_dangling_id_and_sensitivity_downgrade() -> None:
    from studio.ea.repair import apply_layer_patch
    from studio.ea.schemas import ValidationIssue

    model = _base_valid_model()
    model.data_entities.append(
        DataEntity(
            id="DATA-2",
            name="RestrictedVault",
            attributes=["key"],
            owning_application_id="",
            sensitivity_level="restricted",
        )
    )
    issues = [
        ValidationIssue(
            validator_name="data_ownership",
            severity="error",
            message="Ownerless DATA-2",
            element_ids=["DATA-2"],
            responsible_layer="data_arch",
        )
    ]

    # 1. Downgrading restricted -> public rejected
    cheat_sens = LayerPatchOutput(
        target_layer="data_arch",
        operations=[
            PatchOperation(
                action="update",
                element_type="data_entity",
                element_id="DATA-2",
                fields=[PatchField(field="sensitivity_level", value_str="public")],
            )
        ],
    )
    m_after_sens, applied_sens, rej_sens = apply_layer_patch(
        model, layer="data_arch", patch=cheat_sens, layer_issues=issues
    )
    assert applied_sens == 0 and any("sensitivity_level" in r for r in rej_sens)
    assert m_after_sens.data_entities[1].sensitivity_level == "restricted"

    # 2. Out-of-scope DATA-1 rejected
    out_of_scope = LayerPatchOutput(
        target_layer="data_arch",
        operations=[
            PatchOperation(
                action="update",
                element_type="data_entity",
                element_id="DATA-1",
                fields=[PatchField(field="name", value_str="ModifiedOutScope")],
            )
        ],
    )
    m_after_scope, applied_scope, rej_scope = apply_layer_patch(
        model, layer="data_arch", patch=out_of_scope, layer_issues=issues
    )
    assert applied_scope == 0 and any("out-of-scope" in r.lower() for r in rej_scope)
    assert m_after_scope.data_entities[0].name == "Order"

    # 3. Dangling application reference rolled back
    dangling = LayerPatchOutput(
        target_layer="data_arch",
        operations=[
            PatchOperation(
                action="update",
                element_type="data_entity",
                element_id="DATA-2",
                fields=[PatchField(field="owning_application_id", value_str="APP-GHOST")],
            )
        ],
    )
    m_after_dang, applied_dang, rej_dang = apply_layer_patch(
        model, layer="data_arch", patch=dangling, layer_issues=issues
    )
    assert applied_dang == 0 and any("referential integrity" in r.lower() for r in rej_dang)
    assert m_after_dang.data_entities[1].owning_application_id == ""


def test_no_progress_stops_early_and_caps_one_call_per_layer_per_round_and_budget() -> None:
    model = _base_valid_model()
    model.data_entities[0].owning_application_id = ""
    call_count = 0

    class NoOpProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 10
        last_output_tokens = 20

        def generate_structured(self, *, response_model, **_kwargs):
            nonlocal call_count
            call_count += 1
            return response_model.model_validate(LayerPatchOutput(target_layer="data_arch", operations=[]).model_dump()), 30

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings(max_validation_rounds=3)
    out = run_ea_validation_and_repair(
        _state_for(model, cfg),
        settings=cfg,
        llm_client=StudioLLMClient(cfg, provider=NoOpProvider()),
    )
    assert call_count == 1  # Stopped after Round 1 on no_progress without trying Rounds 2 & 3
    assert out["repair_summary"]["rounds_used"] == 1
    assert out["repair_summary"]["stopped_reason"] == "no_progress_early_stop"
    assert out["checkpoint_stage"] == "validation_open_issues"

    # Token budget exhausted before round 1 makes 0 LLM calls
    call_count = 0
    out_budget = run_ea_validation_and_repair(
        _state_for(model, cfg, tokens_used=120000, token_budget=120000),
        settings=cfg,
        llm_client=StudioLLMClient(cfg, provider=NoOpProvider()),
    )
    assert call_count == 0
    assert out_budget["repair_summary"]["stopped_reason"] == "token_budget_exhausted"
    assert out_budget["checkpoint_stage"] == "validation_open_issues"


def test_mvp_mode_does_not_repair_skipped_cloud_or_security_layers() -> None:
    model = _base_valid_model()
    model.infrastructure_components = []  # Skipped in MVP
    model.security_controls = []  # Skipped in MVP
    model.data_entities[0].sensitivity_level = "restricted"

    called_layers: list[str] = []

    class TrackLayerProvider(LLMProvider):
        is_demo = True
        last_grounding_dropped = False
        last_retries = 0
        last_model_used = "mock"
        last_input_tokens = 10
        last_output_tokens = 20

        def generate_structured(self, *, user_prompt, response_model, **_kwargs):
            called_layers.append(user_prompt)
            return response_model.model_validate(LayerPatchOutput(target_layer="data_arch", operations=[]).model_dump()), 20

        def embed_texts(self, texts):
            return None

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    cfg = _mock_settings(pipeline_mode="mvp", max_validation_rounds=2)
    out = run_ea_validation_and_repair(
        _state_for(model, cfg, pipeline_mode="mvp"),
        settings=cfg,
        llm_client=StudioLLMClient(cfg, provider=TrackLayerProvider()),
    )
    assert called_layers == []
    assert out["checkpoint_stage"] == "validation_passed"


def test_end_to_end_ea_graph_with_repair_loop_enabled(tmp_path, monkeypatch) -> None:
    import studio.rag.store as rag_store_mod

    monkeypatch.setattr(rag_store_mod, "PROFILES_DIR", tmp_path)
    cfg = _mock_settings(pipeline_mode="full", max_validation_rounds=2)
    brief = (
        "E-commerce retail platform with 500 employees across 5 warehouses. "
        "Departments cover storefront, payments, inventory, and delivery fulfillment. "
        "Existing systems: legacy ERP and spreadsheets. "
        "Must meet payment-card security compliance (PCI-DSS). "
        "Budget: medium ($150k/yr). Scale: 50,000 daily orders targeting 2x growth. "
        "Top priorities: zero overselling and fast checkout."
    )
    paused = run_ea_orchestration(brief=brief, industry_id="ecommerce", profile_id="apex_ecommerce", settings=cfg)
    resumed = resume_ea_after_assumptions(
        paused,
        confirmed_assumption_ids=[a["id"] for a in paused["architecture_model"]["assumptions"]],
        settings=cfg,
    )
    done = run_ea_layers(resumed, settings=cfg, pipeline_mode="full", enable_repair_loop=True)
    assert done["checkpoint_stage"] == "validation_passed"
    assert done["ready_for_export"] is True
    assert done["repair_summary"]["issues_remaining"] == 0
