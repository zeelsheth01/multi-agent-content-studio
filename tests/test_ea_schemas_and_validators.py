"""Offline unit tests for Enterprise Architect AI schemas, deterministic validators, Mermaid checks, and traceability."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

from studio.config import StudioSettings
from studio.ea.schemas import (
    Application,
    ArchitectureModel,
    Assumption,
    Capability,
    DataEntity,
    InfrastructureComponent,
    Integration,
    Process,
    Requirement,
    Risk,
    SecurityControl,
)
from studio.ea.validators import (
    build_traceability_matrix,
    compute_security_checklist_coverage,
    load_security_checklist,
    validate_architecture_model,
    validate_mermaid_structure,
)

VALID_FLOWCHART = """flowchart TD
  subgraph Core[Core Services]
    Portal[Web Portal] -->|HTTPS| API[Order API]
  end
  API --> DB[(Order DB)]
"""

VALID_ER = """erDiagram
  CUSTOMER {
    string customer_id PK
    string email
  }
  ORDER {
    string order_id PK
    string customer_id FK
  }
  CUSTOMER ||--o{ ORDER : places
"""

VALID_SEQUENCE = """sequenceDiagram
  participant User
  participant API
  participant DB
  User->>API: POST /orders
  alt valid payload
    API->>DB: INSERT order
    DB-->>API: 201 Created
  else invalid payload
    API-->>User: 400 Bad Request
  end
"""


def _build_valid_model() -> ArchitectureModel:
    return ArchitectureModel(
        company_name="Apex Retail Co",
        industry="ecommerce",
        requirements=[
            Requirement(id="REQ-1", text="Process customer orders online", req_type="functional"),
            Requirement(id="REQ-2", text="Protect stored payment metadata", req_type="compliance", source_ref="brief:pci"),
        ],
        capabilities=[
            Capability(id="CAP-1", name="Order Management", owning_department="Sales", requirement_ids=["REQ-1"]),
            Capability(
                id="CAP-2",
                name="Warehouse Physical Packing",
                owning_department="Operations",
                requirement_ids=["REQ-1"],
                manual=True,
            ),
        ],
        processes=[
            Process(
                id="PROC-1",
                name="Checkout Flow",
                steps=["Cart review", "Order submit", "Fulfill"],
                actors=["Customer", "Order System"],
                supporting_application_ids=["APP-1"],
                mermaid_diagram=VALID_FLOWCHART,
            )
        ],
        applications=[
            Application(
                id="APP-1",
                name="Storefront Portal",
                purpose="Accept customer carts and show order status",
                owning_department="Sales",
                capability_ids=["CAP-1"],
                integration_ids=["INT-1"],
            ),
            Application(
                id="APP-2",
                name="Order Service",
                purpose="Persist and fulfill orders",
                owning_department="Engineering",
                capability_ids=["CAP-1"],
                integration_ids=["INT-1"],
            ),
        ],
        data_entities=[
            DataEntity(
                id="DATA-1",
                name="OrderRecord",
                attributes=["order_id", "total_amount", "payment_token"],
                owning_application_id="APP-2",
                sensitivity_level="restricted",
            )
        ],
        integrations=[
            Integration(
                id="INT-1",
                source_application_id="APP-1",
                target_application_id="APP-2",
                protocol="REST/HTTPS",
                data_exchanged="Order payload",
            )
        ],
        infrastructure_components=[
            InfrastructureComponent(
                id="INFRA-1",
                name="Primary App Cluster",
                component_type="Container Cluster",
                hosted_application_ids=["APP-1", "APP-2"],
                resilience_notes="Multi-AZ active-active deployment",
            )
        ],
        security_controls=[
            SecurityControl(
                id="SEC-1",
                name="TLS + KMS Encryption at Rest",
                protects_asset_ids=["DATA-1", "APP-2"],
                requirement_ids=["REQ-2"],
                threat_addressed="Unauthorized disclosure of payment metadata",
            )
        ],
        risks=[
            Risk(
                id="RISK-1",
                description="Peak festival traffic spike",
                severity="medium",
                mitigation="Auto-scaling worker pool",
                owner="Platform Lead",
            )
        ],
        assumptions=[
            Assumption(id="ASM-1", text="5 regional warehouses operate 9am-9pm", confirmed_by_user=True),
        ],
        data_er_diagram=VALID_ER,
        deployment_diagram=VALID_FLOWCHART,
    )


def test_valid_model_passes_with_zero_issues_and_is_deterministic() -> None:
    model = _build_valid_model()
    report_a = validate_architecture_model(model, use_mermaid_cli=False)
    report_b = validate_architecture_model(model, use_mermaid_cli=False)

    assert report_a.passed is True
    assert report_a.issues == []
    assert report_a.requirement_coverage == 1.0
    assert report_a.cross_layer_consistency == 1.0
    assert report_a.mermaid_validity_rate == 1.0
    assert report_a.mermaid_validation_mode == "structural_python"
    assert report_a.model_dump() == report_b.model_dump()


def test_validator_requirement_coverage_failure() -> None:
    model = _build_valid_model()
    model.requirements.append(
        Requirement(id="REQ-ORPHAN", text="Generate monthly tax exports", req_type="functional")
    )
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    hits = [i for i in report.issues if i.validator_name == "requirement_coverage"]
    assert len(hits) == 1
    assert hits[0].element_ids == ["REQ-ORPHAN"]
    assert hits[0].responsible_layer == "business_arch"


def test_validator_capability_support_failure_and_manual_flag() -> None:
    model = _build_valid_model()
    model.capabilities.append(
        Capability(
            id="CAP-NOAPP",
            name="Automated Fraud Scoring",
            owning_department="Risk",
            requirement_ids=["REQ-1"],
            manual=False,
        )
    )
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    hits = [i for i in report.issues if i.validator_name == "capability_support"]
    assert len(hits) == 1
    assert hits[0].element_ids == ["CAP-NOAPP"]
    assert hits[0].responsible_layer == "software_arch"


def test_validator_application_ownership_failure() -> None:
    model = _build_valid_model()
    model.applications[0].owning_department = ""
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    hits = [i for i in report.issues if i.validator_name == "application_ownership"]
    assert len(hits) == 1
    assert hits[0].element_ids == ["APP-1"]
    assert hits[0].responsible_layer == "software_arch"


def test_validator_data_ownership_zero_and_multiple_owners() -> None:
    model_zero = _build_valid_model()
    model_zero.data_entities[0].owning_application_id = ""
    rep_zero = validate_architecture_model(model_zero, use_mermaid_cli=False)
    hits_zero = [i for i in rep_zero.issues if i.validator_name == "data_ownership"]
    assert len(hits_zero) == 1
    assert hits_zero[0].responsible_layer == "data_arch"

    model_multi = _build_valid_model()
    model_multi.data_entities[0].owning_application_ids = ["APP-1", "APP-2"]
    rep_multi = validate_architecture_model(model_multi, use_mermaid_cli=False)
    hits_multi = [i for i in rep_multi.issues if i.validator_name == "data_ownership"]
    assert len(hits_multi) == 1
    assert hits_multi[0].responsible_layer == "data_arch"


def test_validator_integration_validity_failure() -> None:
    model = _build_valid_model()
    model.integrations[0].target_application_id = "APP-MISSING"
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    ref_hits = [i for i in report.issues if i.validator_name == "referential_integrity"]
    int_hits = [i for i in report.issues if i.validator_name == "integration_validity"]
    assert ref_hits and int_hits
    assert int_hits[0].responsible_layer == "software_arch"


def test_validator_sensitive_data_protection_failure() -> None:
    model = _build_valid_model()
    model.security_controls[0].protects_asset_ids = ["APP-2"]  # Removed DATA-1
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    hits = [i for i in report.issues if i.validator_name == "sensitive_data_protection"]
    assert len(hits) == 1
    assert hits[0].element_ids == ["DATA-1"]
    assert hits[0].responsible_layer == "security_arch"


def test_validator_hosting_coverage_failure() -> None:
    model = _build_valid_model()
    model.infrastructure_components[0].hosted_application_ids = ["APP-1"]  # APP-2 unhosted
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    hits = [i for i in report.issues if i.validator_name == "hosting_coverage"]
    assert len(hits) == 1
    assert hits[0].element_ids == ["APP-2"]
    assert hits[0].responsible_layer == "cloud_infra"


def test_validator_mermaid_structural_failure_reports_layer() -> None:
    model = _build_valid_model()
    model.data_er_diagram = "erDiagram\n  CUSTOMER ||--o{ UNKNOWN : missing_def\n  CUSTOMER {\n    string id PK\n"
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    hits = [i for i in report.issues if i.validator_name == "mermaid_structural_validation"]
    assert len(hits) == 1
    assert hits[0].element_ids == ["data_er_diagram"]
    assert hits[0].responsible_layer == "data_arch"


def test_validator_assumption_hygiene_unconfirmed_must_be_labeled() -> None:
    model = _build_valid_model()
    model.assumptions = [Assumption(id="ASM-UNLABELED", text="Budget is $2k/mo", confirmed_by_user=False)]
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    hits = [i for i in report.issues if i.validator_name == "assumption_hygiene"]
    assert len(hits) == 1
    assert hits[0].element_ids == ["ASM-UNLABELED"]
    assert hits[0].responsible_layer == "orchestrator"

    # When explicitly labeled as unconfirmed, it passes
    model.assumptions[0].output_label = "[UNCONFIRMED]"
    report_ok = validate_architecture_model(model, use_mermaid_cli=False)
    assert not [i for i in report_ok.issues if i.validator_name == "assumption_hygiene"]


def test_referential_integrity_catches_duplicate_ids_and_dangling_refs() -> None:
    model = _build_valid_model()
    model.applications.append(
        Application(
            id="CAP-1",  # Duplicate ID with Capability CAP-1
            name="DupApp",
            purpose="Duplicate ID test",
            owning_department="Engineering",
            capability_ids=["CAP-DOES-NOT-EXIST"],
        )
    )
    report = validate_architecture_model(model, use_mermaid_cli=False)
    assert report.passed is False
    ref_hits = [i for i in report.issues if i.validator_name == "referential_integrity"]
    assert any("Duplicate element ID 'CAP-1'" in h.message for h in ref_hits)
    assert any("CAP-DOES-NOT-EXIST" in h.message for h in ref_hits)


def test_traceability_matrix_and_coverage_math() -> None:
    model = _build_valid_model()
    model.requirements.append(Requirement(id="REQ-3", text="Unmapped SLA target", req_type="non_functional"))

    rows, coverage = build_traceability_matrix(model)
    assert len(rows) == 3
    # 2 out of 3 requirements satisfied -> 0.6667
    assert coverage == 0.6667
    r1 = next(r for r in rows if r.requirement_id == "REQ-1")
    assert r1.satisfied is True
    assert r1.capability_ids == ["CAP-1", "CAP-2"]
    assert r1.application_ids == ["APP-1", "APP-2"]
    assert r1.data_entity_ids == ["DATA-1"]
    assert r1.infrastructure_ids == ["INFRA-1"]
    assert r1.security_control_ids == ["SEC-1"]

    r3 = next(r for r in rows if r.requirement_id == "REQ-3")
    assert r3.satisfied is False


def test_needs_verification_enforced_and_counted() -> None:
    req_comp = Requirement(
        id="REQ-C",
        text="Must meet PCI-DSS controls",
        req_type="compliance",
        needs_verification=False,  # Attempt override without source_ref
        source_ref=None,
    )
    app_vendor = Application(
        id="APP-V",
        name="Payments Gateway",
        purpose="Processes cards via Stripe",
        owning_department="Payments",
        capability_ids=["CAP-1"],
        vendor="Stripe",
        needs_verification=False,
        source_ref="",
    )
    infra_price = InfrastructureComponent(
        id="INF-P",
        component_type="Managed Cloud",
        hosted_application_ids=["APP-V"],
        pricing_note="$450/mo estimate",
        source_ref=None,
    )
    req_sourced = Requirement(
        id="REQ-S",
        text="Comply with GDPR",
        req_type="compliance",
        source_ref="user_doc:policy.pdf",
    )

    assert req_comp.needs_verification is True
    assert app_vendor.needs_verification is True
    assert infra_price.needs_verification is True
    assert req_sourced.needs_verification is False

    model = ArchitectureModel(
        requirements=[req_comp, req_sourced],
        applications=[app_vendor],
        infrastructure_components=[infra_price],
    )
    assert model.needs_verification_count == 3


def test_mermaid_structural_validation_valid_and_invalid_and_cli_hook(monkeypatch) -> None:
    for valid_block, expected_type in [
        (VALID_FLOWCHART, "flowchart"),
        (VALID_ER, "erDiagram"),
        (VALID_SEQUENCE, "sequenceDiagram"),
    ]:
        res = validate_mermaid_structure(valid_block, use_cli_if_available=False)
        assert res.valid is True, res.errors
        assert res.diagram_type == expected_type
        assert res.mode_used == "structural_python"

    bad_cases = [
        "",  # empty
        "not a diagram\n A --> B",  # invalid header
        'flowchart TD\n  A["Unclosed] --> B[Ok]',  # unclosed quote & bracket
        "flowchart TD\n  subgraph S1\n    A[Web] --> B[API]\n",  # unclosed subgraph
        "flowchart TD\n  A[Web] -> B[API]",  # invalid single arrow
        "flowchart TD\n  A[Web] --> MissingNode",  # undefined node ID
        "sequenceDiagram\n  participant A\n  A->>Ghost: Hello",  # undefined participant
        "erDiagram\n  CUSTOMER ||--||",  # malformed ER relation
    ]
    for bad in bad_cases:
        res = validate_mermaid_structure(bad, use_cli_if_available=False)
        assert res.valid is False, f"Expected failure for:\n{bad}"
        assert res.mode_used == "structural_python"

    # Optional mermaid-cli hook reports mermaid_cli when binary exists
    monkeypatch.setattr("studio.ea.validators.shutil.which", lambda _cmd: "/usr/local/bin/mmdc")
    monkeypatch.setattr(
        "studio.ea.validators.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    cli_res = validate_mermaid_structure(VALID_FLOWCHART, use_cli_if_available=True)
    assert cli_res.valid is True
    assert cli_res.mode_used == "mermaid_cli"

    # And reports failure when mmdc returns non-zero
    monkeypatch.setattr(
        "studio.ea.validators.subprocess.run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(args=["mmdc"], returncode=1, stdout="", stderr="Parse error"),
    )
    cli_fail = validate_mermaid_structure(VALID_FLOWCHART, use_cli_if_available=True)
    assert cli_fail.valid is False
    assert cli_fail.mode_used == "mermaid_cli"


def test_security_checklist_baseline_and_config_defaults() -> None:
    checklist = load_security_checklist()
    assert checklist["notice"] == "project baseline, not a compliance standard"
    assert "payments" in checklist["industry_addons"]
    assert "healthcare" in checklist["industry_addons"]

    model = _build_valid_model()
    cov, missing, notice = compute_security_checklist_coverage(model, industry="ecommerce")
    assert notice == "project baseline, not a compliance standard"
    assert 0.0 < cov < 1.0
    assert len(missing) > 0

    settings = StudioSettings()
    assert settings.max_validation_rounds == 2
    assert settings.min_requirement_coverage == 1.0
