"""Typed Pydantic schemas and LangGraph state for Enterprise Architect AI (Spec Section 9)."""

from __future__ import annotations

import re
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field, computed_field, model_validator

AudienceMode = Literal["business_owner", "software_architect", "both"]
PipelineMode = Literal["mvp", "full"]
ValidationStage = Literal["business_and_process", "software_arch", "mvp", "cloud_infra", "full"]
IntegrationProtocol = Literal[
    "REST",
    "GraphQL",
    "gRPC",
    "Event_Bus",
    "Webhook",
    "Batch_File",
    "SQL",
    "Internal_SDK",
]
ArchitectureStyle = Literal["monolith", "modular_monolith", "microservices", "event_driven"]
InfraComponentType = Literal[
    "web_gateway",
    "compute_cluster",
    "serverless_workers",
    "managed_database",
    "cache_tier",
    "message_broker",
    "object_store",
    "observability_stack",
    "ci_cd_pipeline",
]
EntityCardinality = Literal["one_to_one", "one_to_many", "many_to_one", "many_to_many"]
StorageType = Literal[
    "relational_sql",
    "document_nosql",
    "object_storage",
    "cache_kv",
    "analytics_warehouse",
]
ResponsibleLayer = Literal[
    "orchestrator",
    "business_arch",
    "business_process",
    "software_arch",
    "data_arch",
    "cloud_infra",
    "security_arch",
    "report_exporter",
]

# Deterministic patterns triggering needs_verification=True when source_ref is absent
_PRICING_CLAIM_RE = re.compile(
    r"(?:\$\s*\d|₹\s*\d|€\s*\d|£\s*\d|\b(?:usd|eur|inr|rs\.?)\s*[\d,]+|\b\d+(?:\.\d+)?\s*(?:per\s+month|/mo|per\s+year|/yr)|"
    r"\b(?:pricing\s+tier|license\s+fee|subscription\s+cost|monthly\s+cost|annual\s+cost|cost\s+estimate)\b)",
    re.IGNORECASE,
)
_VENDOR_CLAIM_RE = re.compile(
    r"\b(?:aws|amazon\s+web\s+services|azure|gcp|google\s+cloud|cloudflare|stripe|razorpay|"
    r"snowflake|databricks|okta|auth0|salesforce|sap|oracle|datadog|mongodb(?:\s+atlas)?|"
    r"postgres(?:ql)?|mysql|redis|kafka|kubernetes|eks|aks|gke|rds|dynamodb|firebase|supabase|django|fastapi|react)\b",
    re.IGNORECASE,
)
_COMPLIANCE_CLAIM_RE = re.compile(
    r"\b(?:pci[\s-]*dss|hipaa|gdpr|soc\s*2|iso\s*27001|dpdp|rbi|rera|fedramp|hitrust)\b",
    re.IGNORECASE,
)


class EAElementBase(BaseModel):
    """Shared base model enforcing unique element IDs and external verification tracking."""

    id: str = Field(min_length=1)
    needs_verification: bool = False
    source_ref: str | None = None

    def _has_source_ref(self) -> bool:
        return bool(self.source_ref and self.source_ref.strip())

    def _verification_text_blobs(self) -> list[str]:
        blobs: list[str] = []
        for fname, fval in self.__dict__.items():
            if fname in {"id", "source_ref", "mermaid_diagram"}:
                continue
            if isinstance(fval, str) and fval.strip():
                blobs.append(fval)
            elif isinstance(fval, list):
                blobs.extend(str(item) for item in fval if isinstance(item, str) and item.strip())
        return blobs

    def _is_pricing_vendor_or_compliance_element(self) -> bool:
        if getattr(self, "req_type", None) == "compliance":
            return True
        if str(getattr(self, "vendor", "") or "").strip():
            return True
        if str(getattr(self, "pricing_note", "") or "").strip():
            return True
        if str(getattr(self, "compliance_standard", "") or "").strip():
            return True
        combined = "\n".join(self._verification_text_blobs())
        return bool(
            _PRICING_CLAIM_RE.search(combined)
            or _VENDOR_CLAIM_RE.search(combined)
            or _COMPLIANCE_CLAIM_RE.search(combined)
        )

    @model_validator(mode="after")
    def _enforce_needs_verification(self) -> "EAElementBase":
        if self._is_pricing_vendor_or_compliance_element() and not self._has_source_ref():
            self.needs_verification = True
        return self


class Requirement(EAElementBase):
    """Business, technical, or compliance requirement extracted from the company brief."""

    text: str = Field(min_length=1)
    req_type: Literal["functional", "non_functional", "compliance"] = "functional"
    source: Literal["user", "assumed"] = "user"


class Capability(EAElementBase):
    """Business capability owned by a department and mapped to requirements."""

    name: str = Field(min_length=1)
    owning_department: str = Field(min_length=1)
    requirement_ids: list[str] = Field(default_factory=list)
    manual: bool = False


class DepartmentResponsibility(BaseModel):
    """Department and high-level responsibilities proposed by Business Architecture."""

    name: str = Field(min_length=1)
    responsibilities: str = Field(min_length=1)


class ProcessStep(BaseModel):
    """Structured workflow step produced by Business Process agent."""

    step_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    actor: str = ""
    step_type: Literal["task", "decision"] = "task"


class ProcessTransition(BaseModel):
    """Directed transition connecting two step IDs in a process."""

    from_step_id: str = Field(min_length=1)
    to_step_id: str = Field(min_length=1)
    condition_label: str = ""


class BottleneckHypothesis(BaseModel):
    """Unverified process bottleneck hypothesis referencing specific step IDs."""

    hypothesis_id: str = ""
    step_ids: list[str] = Field(default_factory=list)
    description: str = Field(min_length=1)
    status_label: str = "hypothesis, needs verification"

    @model_validator(mode="after")
    def _enforce_hypothesis_label(self) -> "BottleneckHypothesis":
        lower = self.status_label.lower()
        if "hypothesis" not in lower or "needs verification" not in lower:
            self.status_label = "hypothesis, needs verification"
        return self


class Process(EAElementBase):
    """Business workflow with steps, actors, supporting applications, and Mermaid view."""

    name: str = ""
    steps: list[str] = Field(default_factory=list)
    actors: list[str] = Field(default_factory=list)
    capability_ids: list[str] = Field(default_factory=list)
    supporting_application_ids: list[str] = Field(default_factory=list)
    structured_steps: list[ProcessStep] = Field(default_factory=list)
    transitions: list[ProcessTransition] = Field(default_factory=list)
    bottleneck_hypotheses: list[BottleneckHypothesis] = Field(default_factory=list)
    bottlenecks: list[str] = Field(default_factory=list)
    raw_mermaid: str = ""
    mermaid_diagram: str = ""
    mermaid_status_note: str = ""


class BusinessArchitectureOutput(BaseModel):
    """Structured output returned by `business_architecture_node`."""

    departments: list[DepartmentResponsibility] = Field(default_factory=list)
    capabilities: list[Capability] = Field(default_factory=list)
    new_assumptions: list[Assumption] = Field(default_factory=list)
    demo_mode_label: str = ""


class BusinessProcessOutput(BaseModel):
    """Structured output returned by `business_process_node`."""

    processes: list[Process] = Field(default_factory=list)
    demo_mode_label: str = ""


class MermaidRepairOutput(BaseModel):
    """Bounded single-retry Mermaid repair response."""

    mermaid_diagram: str = ""
    demo_mode_label: str = ""


class SoftwareIntegrationDraft(EAElementBase):
    """Structured integration output using a fixed protocol enum."""

    source_application_id: str = ""
    target_application_id: str = ""
    protocol: IntegrationProtocol = "REST"
    data_exchanged: str = ""


class StyleRecommendation(BaseModel):
    """Architecture style recommendation with trade-offs and driving requirement IDs."""

    recommended_style: ArchitectureStyle = "modular_monolith"
    tradeoffs: list[str] = Field(default_factory=list)
    driving_requirement_ids: list[str] = Field(default_factory=list)


class SoftwareArchitectureOutput(BaseModel):
    """Chunked structured output for `software_architecture_node`."""

    applications: list[Application] = Field(default_factory=list)
    integrations: list[SoftwareIntegrationDraft] = Field(default_factory=list)
    style_recommendation: StyleRecommendation = Field(default_factory=StyleRecommendation)
    has_more_items: bool = False
    demo_mode_label: str = ""


class EntityRelationship(BaseModel):
    """Structured logical relationship between two DataEntity IDs."""

    from_entity_id: str = Field(min_length=1)
    to_entity_id: str = Field(min_length=1)
    cardinality: EntityCardinality = "one_to_many"
    label: str = "relates_to"


class StorageChoice(BaseModel):
    """Storage technology rationale for a group of data entities."""

    entity_group: str = Field(min_length=1)
    entity_ids: list[str] = Field(default_factory=list)
    storage_type: StorageType = "relational_sql"
    rationale: str = Field(min_length=1)


class DataArchitectureOutput(BaseModel):
    """Chunked structured output for `data_architecture_node`."""

    data_entities: list[DataEntity] = Field(default_factory=list)
    relationships: list[EntityRelationship] = Field(default_factory=list)
    storage_choices: list[StorageChoice] = Field(default_factory=list)
    has_more_items: bool = False
    demo_mode_label: str = ""


class CloudInfraComponentDraft(EAElementBase):
    """Structured infrastructure node using a fixed infrastructure type enum."""

    name: str = ""
    component_type: InfraComponentType = "compute_cluster"
    hosted_application_ids: list[str] = Field(default_factory=list)
    resilience_notes: str = ""
    vendor: str = ""


class CloudInfraOutput(BaseModel):
    """Chunked structured output for `cloud_infra_node` (no cost numbers)."""

    infrastructure_components: list[CloudInfraComponentDraft] = Field(default_factory=list)
    scalability_notes: str = ""
    has_more_items: bool = False
    demo_mode_label: str = ""


class SecurityArchitectureOutput(BaseModel):
    """Chunked structured output for `security_architecture_node`."""

    security_controls: list[SecurityControl] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    has_more_items: bool = False
    demo_mode_label: str = ""


PatchElementType = Literal[
    "requirement",
    "capability",
    "process",
    "application",
    "data_entity",
    "integration",
    "infrastructure_component",
    "security_control",
    "risk",
    "assumption",
]


class PatchField(BaseModel):
    """Typed single-field update inside a `PatchOperation` (Gemini schema friendly)."""

    field: str = Field(min_length=1)
    value_str: str | None = None
    value_list: list[str] | None = None
    value_bool: bool | None = None


class PatchOperation(BaseModel):
    """Single targeted add/update/remove operation returned by a layer repair call."""

    action: Literal["add", "update", "remove"]
    element_type: PatchElementType
    element_id: str = Field(min_length=1)
    fields: list[PatchField] = Field(default_factory=list)


class LayerPatchOutput(BaseModel):
    """Small structured patch emitted by one layer during validation repair."""

    target_layer: ResponsibleLayer
    operations: list[PatchOperation] = Field(default_factory=list)
    demo_mode_label: str = ""


class RepairRoundTelemetry(BaseModel):
    """Per-round repair telemetry recorded by the validation repair loop."""

    round_number: int
    issues_before: int
    issues_after: int
    layers_repaired: list[str] = Field(default_factory=list)
    rejected_patches: list[str] = Field(default_factory=list)
    calls: int = 0
    tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0


class RepairRunSummary(BaseModel):
    """Per-run repair loop summary."""

    rounds_used: int = 0
    issues_initial: int = 0
    issues_fixed: int = 0
    issues_remaining: int = 0
    stopped_reason: str = ""


class Application(EAElementBase):
    """Software system supporting one or more capabilities and owned by a department."""

    name: str = ""
    purpose: str = Field(min_length=1)
    owning_department: str = ""
    capability_ids: list[str] = Field(default_factory=list)
    integration_ids: list[str] = Field(default_factory=list)
    architecture_style: str = ""
    vendor: str = ""
    pricing_note: str = ""


class DataEntity(EAElementBase):
    """Logical data entity with attributes, owning application, and sensitivity classification."""

    name: str = ""
    attributes: list[str] = Field(default_factory=list)
    owning_application_id: str = ""
    owning_application_ids: list[str] = Field(default_factory=list)
    sensitivity_level: Literal["public", "internal", "confidential", "restricted"] = "internal"
    is_sensitive: bool | None = None

    def effective_owners(self) -> list[str]:
        """Return all configured owning application IDs without collapsing multiple entries."""
        owners: list[str] = []
        if self.owning_application_id.strip():
            owners.append(self.owning_application_id.strip())
        for oid in self.owning_application_ids:
            cleaned = oid.strip()
            if cleaned and cleaned not in owners:
                owners.append(cleaned)
        return owners

    def marked_sensitive(self) -> bool:
        """Return True when explicitly flagged sensitive or classified confidential/restricted."""
        if self.is_sensitive is not None:
            return bool(self.is_sensitive)
        return self.sensitivity_level in {"confidential", "restricted"}


class Integration(EAElementBase):
    """System-to-system integration linking two existing applications."""

    source_application_id: str = ""
    target_application_id: str = ""
    protocol: str = ""
    data_exchanged: str = ""


class InfrastructureComponent(EAElementBase):
    """Cloud/platform hosting node mapping applications and resilience strategy."""

    name: str = ""
    component_type: str = Field(min_length=1)
    hosted_application_ids: list[str] = Field(default_factory=list)
    resilience_notes: str = ""
    vendor: str = ""
    pricing_note: str = ""


class SecurityControl(EAElementBase):
    """Security/compliance control protecting specific assets against threats."""

    name: str = ""
    protects_asset_ids: list[str] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    threat_addressed: str = Field(min_length=1)
    compliance_standard: str = ""


class Risk(EAElementBase):
    """Identified architectural or operational risk with mitigation and owner."""

    description: str = Field(min_length=1)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    mitigation: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    assessment_label: str = "assessment, needs expert review"

    @model_validator(mode="after")
    def _enforce_assessment_label(self) -> "Risk":
        lower = self.assessment_label.lower()
        if "assessment" not in lower or "needs expert review" not in lower:
            self.assessment_label = "assessment, needs expert review"
        return self


class Assumption(EAElementBase):
    """Explicit modeling assumption tracking user confirmation and output labeling."""

    text: str = Field(min_length=1)
    rationale: str = ""
    confirmed_by_user: bool = False
    labeled_in_output: bool = False
    output_label: str = ""


class ClarifyingQuestion(BaseModel):
    """Targeted question tied to a specific missing brief checklist item."""

    question_id: str = Field(min_length=1)
    checklist_item: str = Field(min_length=1)
    question: str = Field(min_length=1)
    why_needed: str = ""


class EvidenceEntry(BaseModel):
    """Typed checklist evidence entry (compatible with Gemini Developer API response_schema)."""

    checklist_item: str = Field(min_length=1)
    quote: str = ""


class OrchestratorOutput(BaseModel):
    """Structured output returned by `orchestrator_node` (never self-judges completeness)."""

    company_name: str = ""
    extracted_evidence: list[EvidenceEntry] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    clarifying_questions: list[ClarifyingQuestion] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    llm_claimed_complete: bool = False
    plan_steps: list[str] = Field(default_factory=list)
    demo_mode_label: str = ""

    @model_validator(mode="before")
    @classmethod
    def _coerce_legacy_evidence_dict(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("extracted_evidence"), dict):
            converted = [
                {"checklist_item": str(k), "quote": str(v)}
                for k, v in data["extracted_evidence"].items()
                if str(k).strip()
            ]
            data = {**data, "extracted_evidence": converted}
        return data

    def evidence_dict(self) -> dict[str, str]:
        """Return evidence items mapped `{checklist_item: quote}` for completeness check."""
        return {entry.checklist_item: entry.quote for entry in self.extracted_evidence}


class ArchitectureModel(BaseModel):
    """Shared typed Enterprise Architecture blueprint model (Spec Section 9)."""

    company_name: str = ""
    industry: str = "general"
    executive_summary: str = ""
    recommended_style: Literal["monolith", "modular_monolith", "microservices", "event_driven", "hybrid"] = (
        "modular_monolith"
    )
    style_tradeoffs: list[str] = Field(default_factory=list)
    style_driving_requirement_ids: list[str] = Field(default_factory=list)
    scalability_notes: str = ""
    ai_automation_opportunities: list[str] = Field(default_factory=list)
    departments: list[DepartmentResponsibility] = Field(default_factory=list)
    entity_relationships: list[EntityRelationship] = Field(default_factory=list)
    storage_choices: list[StorageChoice] = Field(default_factory=list)

    requirements: list[Requirement] = Field(default_factory=list)
    capabilities: list[Capability] = Field(default_factory=list)
    processes: list[Process] = Field(default_factory=list)
    applications: list[Application] = Field(default_factory=list)
    data_entities: list[DataEntity] = Field(default_factory=list)
    integrations: list[Integration] = Field(default_factory=list)
    infrastructure_components: list[InfrastructureComponent] = Field(default_factory=list)
    security_controls: list[SecurityControl] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)

    data_er_diagram: str = ""
    deployment_diagram: str = ""
    mermaid_diagrams: dict[str, str] = Field(default_factory=dict)

    def all_elements(self) -> list[tuple[ResponsibleLayer, EAElementBase]]:
        """Yield `(responsible_layer, element)` pairs across all 10 typed element collections."""
        grouped: list[tuple[ResponsibleLayer, list[Any]]] = [
            ("business_arch", self.requirements),
            ("business_arch", self.capabilities),
            ("business_process", self.processes),
            ("software_arch", self.applications),
            ("data_arch", self.data_entities),
            ("software_arch", self.integrations),
            ("cloud_infra", self.infrastructure_components),
            ("security_arch", self.security_controls),
            ("security_arch", self.risks),
            ("orchestrator", self.assumptions),
        ]
        result: list[tuple[ResponsibleLayer, EAElementBase]] = []
        for layer, items in grouped:
            for item in items:
                result.append((layer, item))
        return result

    @computed_field  # type: ignore[prop-decorator]
    @property
    def needs_verification_count(self) -> int:
        """Total count of elements flagged `needs_verification=True` across all layers."""
        return sum(1 for _layer, elem in self.all_elements() if elem.needs_verification)


class TraceabilityRow(BaseModel):
    """Requirement-to-component mapping row for blueprint traceability."""

    requirement_id: str
    requirement_text: str
    req_type: str
    capability_ids: list[str] = Field(default_factory=list)
    application_ids: list[str] = Field(default_factory=list)
    data_entity_ids: list[str] = Field(default_factory=list)
    infrastructure_ids: list[str] = Field(default_factory=list)
    security_control_ids: list[str] = Field(default_factory=list)
    satisfied: bool = False


class MermaidCheckResult(BaseModel):
    """Result of checking a single Mermaid block structurally (or via mermaid-cli)."""

    diagram_name: str
    diagram_type: str = ""
    valid: bool = True
    mode_used: Literal["structural_python", "mermaid_cli"] = "structural_python"
    errors: list[str] = Field(default_factory=list)
    defined_nodes: list[str] = Field(default_factory=list)
    referenced_nodes: list[str] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    """Single deterministic validation finding with responsible layer routing metadata."""

    validator_name: str
    severity: Literal["error", "warning"] = "error"
    message: str
    element_ids: list[str] = Field(default_factory=list)
    responsible_layer: ResponsibleLayer


class ValidationReport(BaseModel):
    """Aggregated output of referential integrity, Section 10 checks, and Mermaid structural checks."""

    stage: ValidationStage = "full"
    passed: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
    requirement_coverage: float = 0.0
    cross_layer_consistency: float = 0.0
    mermaid_validity_rate: float = 1.0
    mermaid_validation_mode: Literal["structural_python", "mermaid_cli"] = "structural_python"
    security_checklist_coverage: float = 0.0
    security_checklist_notice: str = "project baseline, not a compliance standard"
    needs_verification_count: int = 0
    traceability_matrix: list[TraceabilityRow] = Field(default_factory=list)
    mermaid_results: list[MermaidCheckResult] = Field(default_factory=list)


class ReviewRubricEA(BaseModel):
    """Architecture Review agent rubric dimensions (1-10)."""

    requirement_alignment: int = Field(ge=1, le=10)
    cross_layer_coherence: int = Field(ge=1, le=10)
    technical_tradeoffs: int = Field(ge=1, le=10)
    security_and_resilience: int = Field(ge=1, le=10)
    clarity_and_actionability: int = Field(ge=1, le=10)


class ReviewResult(BaseModel):
    """Architecture Review verdict paired with deterministic validator status."""

    score: int = Field(ge=1, le=10)
    rubric: ReviewRubricEA
    weaknesses: list[str] = Field(default_factory=list)
    recommended_fixes: list[str] = Field(default_factory=list)
    validation_gate_passed: bool = True
    approved: bool = False


class CriterionScore(BaseModel):
    """Single Architecture Review criterion rating citing specific element IDs."""

    score: int = Field(ge=1, le=10)
    reason: str = Field(min_length=1)
    cited_ids: list[str] = Field(default_factory=list)


class ArchReviewIssue(BaseModel):
    """Actionable review finding routed to a responsible layer."""

    severity: Literal["error", "warning"] = "error"
    responsible_layer: ResponsibleLayer
    element_ids: list[str] = Field(default_factory=list)
    instruction: str = Field(min_length=1)


class ArchReviewLLMOutput(BaseModel):
    """Structured output emitted by `REVIEWER_MODEL` (LLM overall ignored by code)."""

    cross_layer_coherence: CriterionScore
    tradeoff_rigor: CriterionScore
    security_and_risk_depth: CriterionScore
    clarity_for_audience: CriterionScore
    assumptions_completeness: CriterionScore
    issues: list[ArchReviewIssue] = Field(default_factory=list)
    llm_overall_score: int | None = None
    demo_mode_label: str = ""


class ArchReviewReport(BaseModel):
    """Code-verified review report; overall score computed strictly from sub-scores."""

    judgment_label: str = "model judgment, not validation"
    model_used: str = ""
    same_model_review: bool = False
    same_model_notice: str = ""
    overall_score: float = 0.0
    sub_scores: dict[str, CriterionScore] = Field(default_factory=dict)
    issues: list[ArchReviewIssue] = Field(default_factory=list)
    dropped_issue_count: int = 0
    review_quality_flags: list[str] = Field(default_factory=list)
    validation_passed: bool = False
    gate_passed: bool = False
    demo_mode_label: str = ""


class ReviewRoundTelemetry(BaseModel):
    """Per-round telemetry recorded by the Architecture Review revision loop."""

    round_number: int
    overall_score: float = 0.0
    issues_before: int = 0
    issues_after: int = 0
    dropped_nonexistent_ids: int = 0
    layers_repaired: list[str] = Field(default_factory=list)
    calls: int = 0
    tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    reviewer_model: str = ""
    gate_passed: bool = False


class ArchitectState(TypedDict, total=False):
    """Shared LangGraph state for Enterprise Architect AI runs."""

    run_id: str
    brief: str
    industry_id: str
    profile_id: str
    audience_mode: AudienceMode
    pipeline_mode: PipelineMode
    require_human_checkpoints: bool
    checkpoint_stage: str  # "", "awaiting_assumptions_approval", "awaiting_final_approval", "validation_failed", "completed"

    clarifying_questions: list[dict[str, Any]]
    open_questions: list[dict[str, Any]]
    user_answers: dict[str, str]
    assumptions_confirmed: bool
    rejected_assumption_ids: list[str]
    completeness_report: dict[str, Any]
    orchestrator_plan: dict[str, Any]

    max_validation_rounds: int
    validation_round: int
    max_revisions: int
    revision_round: int
    max_review_rounds: int
    review_round: int
    max_reviewer_calls_per_run: int
    reviewer_calls_used: int
    pass_threshold: int
    review_threshold: int
    token_budget: int
    tokens_used: int
    score_history: list[int]
    agent_logs: list[str]
    agent_telemetry: list[dict[str, Any]]

    architecture_model: dict[str, Any]
    pending_diagram_issues: list[dict[str, Any]]
    validation_report: dict[str, Any]
    repair_history: list[dict[str, Any]]
    repair_summary: dict[str, Any]
    cost_usd: float
    max_cost_usd: float
    review_result: dict[str, Any]
    review_history: list[dict[str, Any]]
    same_model_review: bool
    change_request_rounds_used: int
    open_issues_banner: bool
    final_approval_record: dict[str, Any]
    exporter_output: dict[str, Any]
    ready_for_export: bool
