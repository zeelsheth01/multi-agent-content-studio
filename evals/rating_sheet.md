# Blind Human Architecture Rating Sheet

Rate each blinded sample independently in `evals/human_ratings.csv` across coherence, tradeoff_rigor, security_depth, clarity, and assumption_completeness (1 to 5).

---
## Sample A

**Industry:** `education` | **Organization:** Vidya Hybrid Academy

### Executive Overview

Vidya Hybrid Academy (education) maps 1 requirements across 1 business capabilities, 1 workflows, 1 applications, 2 data entities, 5 infrastructure nodes, and 2 security controls using recommended style \`event_driven\`.

### Requirements & Assumptions

#### Requirements
| ID | Type | Source | Requirement | Needs Verification |
| --- | --- | --- | --- | --- |
| REQ-01 | non_functional | assumed | The system must support peak loads of 10,000 simultaneous students submitting MCQ assessments on Sundays. | Yes |

#### Assumptions
- `ASM-01` **[CONFIRMED]** Peak concurrent traffic of 10,000 users requires auto-scaling web and database tiers during Sunday [redacted] tests. — Rationale: Derived from the brief mentioning 10,000 simultaneous students submitting MCQ assessments.

#### Unanswered Clarifying Questions
_None._

### Business Architecture

#### Departments
- **Engineering:** Manage platform scalability, infrastructure, and reliability.

#### Capabilities
| ID | Capability | Owning Dept | Requirements | Manual |
| --- | --- | --- | --- | --- |
| CAP-01 | MCQ Assessment Scalability | Engineering | REQ-01 | No |

### Business Processes

#### `PROC-01` — MCQ Assessment Submission Workflow (Capabilities: CAP-01)

```mermaid
graph TD
STEP-01 --> STEP-02
STEP-02 --> STEP-03
```

**Bottleneck Hypotheses:**
- `HYP-01` (Steps: STEP-02, STEP-03) **[hypothesis, needs verification]** Peak load of 10,000 simultaneous submissions on Sundays may cause database write contention.

### Application Architecture

- **Recommended Style:** `event_driven`
- **Driving Requirements:** REQ-01
- **Trade-offs:**
  - High throughput and scalability for peak loads
  - Increased operational complexity

#### Applications
| ID | Application | Department | Capabilities | Vendor (Example) | Needs Verification |
| --- | --- | --- | --- | --- | --- |
| APP-01 | Assessment Engine — Handles MCQ submissions and grading | Engineering | CAP-01 | Custom | Yes |

#### Integrations
| ID | Source | Target | Protocol | Data Exchanged |
| --- | --- | --- | --- | --- |
| INT-01 | APP-01 | APP-01 | Event_Bus | Assessment Payload |

### Data Architecture

#### Data Entities
| ID | Entity | Owning App | Sensitivity | Attributes |
| --- | --- | --- | --- | --- |
| ENT-01 | AssessmentSubmission | APP-01 | internal | submission_id, user_id, assessment_id, submitted_at, [redacted] |
| ENT-02 | MCQQuestion | APP-01 | internal | question_id, assessment_id, question_text, options, correct_option |

#### Storage Choices
- **Assessment Group** (`relational_sql`, entities: ENT-01, ENT-02): Relational storage provides ACID compliance required for transactional grading and submission integrity.

#### Entity-Relationship Diagram
```mermaid
erDiagram
  ENT-01 {
    string entity_name "AssessmentSubmission"
    string submission_id PK
    string user_id
    string assessment_id
    string submitted_at
    string [redacted]
  }
  ENT-02 {
    string entity_name "MCQQuestion"
    string question_id PK
    string assessment_id
    string question_text
    string options
    string correct_option
  }
  ENT-01 }o--|| ENT-02 : submits answers for
```

### Cloud and Infrastructure Architecture

- **Scalability & Resilience Overview:** The architecture is designed to scale horizontally to support 10,000 simultaneous submissions through auto-scaling compute clusters and managed database read replicas.

| ID | Component | Type | Hosted Apps | Resilience Notes |
| --- | --- | --- | --- | --- |
| INFRA-01 | API Gateway | web_gateway | APP-01 | Deployed across multiple availability zones with auto-scaling to handle peak load. |
| INFRA-02 | Assessment Compute Cluster | compute_cluster | APP-01 | Horizontal pod autoscaling based on CPU and request queue depth. |
| INFRA-03 | Event Bus | message_broker | APP-01 | Multi-broker cluster with replication enabled for high durability and throughput. |
| INFRA-04 | Primary Database | managed_database | APP-01 | Multi-AZ deployment with automated failover and read replicas for scaling read operations. |
| INFRA-05 | Session Cache | cache_tier | APP-01 | Distributed in-memory cache configured with cluster mode and replica nodes. |

#### Deployment Diagram
```mermaid
flowchart TD
  subgraph INFRA-01["API Gateway web_gateway"]
    APP-01["Assessment Engine"]
  end
  subgraph INFRA-02["Assessment Compute Cluster compute_cluster"]
    INFRA-02_NODE["Assessment Compute Cluster compute_cluster"]
  end
  subgraph INFRA-03["Event Bus message_broker"]
    INFRA-03_NODE["Event Bus message_broker"]
  end
  subgraph INFRA-04["Primary Database managed_database"]
    INFRA-04_NODE["Primary Database managed_database"]
  end
  subgraph INFRA-05["Session Cache cache_tier"]
    INFRA-05_NODE["Session Cache cache_tier"]
  end
```

### Security Architecture

- **Uncovered Baseline Items:** Security Audit Logging &amp; Monitoring, Secrets &amp; Credential Management, API Gateway, Rate Limiting &amp; Input Validation, Backup, Recovery &amp; Resilience

#### Security Controls
| ID | Control | Protected Assets | Threat Addressed |
| --- | --- | --- | --- |
| SEC-01 | Data Protection and Encryption in Transit | ENT-01, ENT-02 | Unauthorized interception of student assessment data |
| SEC-02 | Role-Based Access Control | APP-01, ENT-01, ENT-02 | Privilege escalation and unauthorized grade modification |

#### Risk Register
| ID | Severity | Risk Description | Mitigation | Owner | Label |
| --- | --- | --- | --- | --- | --- |
| RSK-01 | high | Assessment submissions may be exposed if database access controls are misconfigured. | Implement strict least-privilege IAM policies and regular access reviews. | Security Team | assessment, needs expert review |
| RSK-02 | medium | Potential service degradation during peak examination periods. | Enable autoscaling on the compute cluster and rate limiting at the API gateway. | Infrastructure Team | assessment, needs expert review |

### Traceability Matrix


| Requirement | Capabilities | Applications | Data Entities | Infrastructure | Security Controls | Status |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-01 | CAP-01 | APP-01 | ENT-01, ENT-02 | INFRA-01, INFRA-02, INFRA-03, INFRA-04, INFRA-05 | SEC-01, SEC-02 | LINKED |

### Needs-Verification Register

| Element Type | Element ID | Source Ref / Note |
| --- | --- | --- |
| Requirement | REQ-01 | academy_notes.txt |
| Process | PROC-01 | REQ-01 |
| Application | APP-01 | No source_ref supplied |
| SecurityControl | SEC-01 | No source_ref supplied |
| SecurityControl | SEC-02 | No source_ref supplied |
| Risk | RSK-01 | No source_ref supplied |
| Risk | RSK-02 | No source_ref supplied |
| Assumption | ASM-01 | academy_notes.txt |

---
## Sample B

**Industry:** `saas_startup` | **Organization:** NovaFlow B2B SaaS

### Executive Overview

NovaFlow B2B SaaS (saas_startup) maps 4 requirements across 4 business capabilities, 1 workflows, 2 applications, 2 data entities, 3 infrastructure nodes, and 4 security controls using recommended style \`modular_monolith\`.

### Requirements & Assumptions

#### Requirements
| ID | Type | Source | Requirement | Needs Verification |
| --- | --- | --- | --- | --- |
| REQ-001 | functional | user | Support multi-tenant workspaces with proper isolation for enterprise buyers. | No |
| REQ-002 | functional | user | Implement subscription billing and customer onboarding workflows. | No |
| REQ-003 | compliance | user | Achieve SOC 2 compliance, implement SSO, and provide audit logs for enterprise buyers. | No |
| REQ-004 | non_functional | user | Maintain infrastructure and tooling costs within a lean budget capped at $3.5k/mo. | No |

#### Assumptions
- `ASM-001` **[CONFIRMED]** Tenant data isolation will use logical separation via tenant_id columns in PostgreSQL rather than database-per-tenant to stay within the $3.5k/mo budget. — Rationale: Database-per-tenant for 350+ customers scaling 5x would exceed the lean budget constraint.

#### Unanswered Clarifying Questions
_None._

### Business Architecture

#### Departments
- **Product Engineering:** Develop core product features, multi-tenant workspaces, infrastructure, and tools.
- **Sales &amp; Onboarding:** Handle customer onboarding workflows and subscription sales.
- **Customer Support:** Assist customers with usage and workspace management.
- **Finance:** Manage subscription billing, revenue, and budget caps.
- **Security:** Ensure SOC 2 compliance, implement SSO, and manage audit logs.

#### Capabilities
| ID | Capability | Owning Dept | Requirements | Manual |
| --- | --- | --- | --- | --- |
| CAP-001 | Multi-Tenant Workspaces | Product Engineering | REQ-001 | No |
| CAP-002 | Subscription Billing and Onboarding | Sales &amp; Onboarding | REQ-002 | No |
| CAP-003 | Security Compliance and SSO | Security | REQ-003 | No |
| CAP-004 | Cost Management and Infrastructure | Finance | REQ-004 | No |

### Business Processes

#### `PROC-001` — Customer Subscription and Onboarding Process (Capabilities: CAP-002)

```mermaid
flowchart TD
  STEP-001["Submit Subscription Request - Customer"]
  STEP-002{"Verify Payment Details - Sales System"}
  STEP-003["Provision Tenant Workspace - Platform Admin"]
  STEP-001 -->|Form Submitted| STEP-002
  STEP-002 -->|Payment Valid| STEP-003
```

**Bottleneck Hypotheses:**
- `HYP-001` (Steps: STEP-003) **[hypothesis, needs verification]** Manual workspace provisioning may cause delays in customer onboarding.

### Application Architecture

- **Recommended Style:** `modular_monolith`
- **Driving Requirements:** REQ-004
- **Trade-offs:**
  - Easier maintenance and lower infrastructure cost
  - May require refactoring if scaling needs drastically change

#### Applications
| ID | Application | Department | Capabilities | Vendor (Example) | Needs Verification |
| --- | --- | --- | --- | --- | --- |
| APP-001 | Workspace Core Service — Manages multi-tenant workspaces and logical data isolation. | Product Engineering | CAP-001 | Internal | Yes |
| APP-002 | Billing and Identity Service — Handles subscription billing, SSO, and cost management. | Product Engineering | CAP-002, CAP-003, CAP-004 | Internal | Yes |

#### Integrations
| ID | Source | Target | Protocol | Data Exchanged |
| --- | --- | --- | --- | --- |
| INT-001 | APP-001 | APP-002 | REST | Tenant metadata |

### Data Architecture

#### Data Entities
| ID | Entity | Owning App | Sensitivity | Attributes |
| --- | --- | --- | --- | --- |
| ENT-001 | Workspace | APP-001 | internal | workspace_id, name, created_at, status |
| ENT-002 | Tenant Subscription | APP-002 | confidential | subscription_id, workspace_id, plan_type, expires_at |

#### Storage Choices
- **Workspace Management** (`relational_sql`, entities: ENT-001, ENT-002): Relational storage ensures ACID compliance for tenant isolation and subscription records.

#### Entity-Relationship Diagram
```mermaid
erDiagram
  ENT-001 {
    string entity_name "Workspace"
    string workspace_id PK
    string name
    string created_at
    string status
  }
  ENT-002 {
    string entity_name "Tenant Subscription"
    string subscription_id PK
    string workspace_id
    string plan_type
    string expires_at
  }
  ENT-001 ||--o{ ENT-002 : has_subscription
```

### Cloud and Infrastructure Architecture

- **Scalability & Resilience Overview:** The architecture scales horizontally via compute auto-scaling groups and a managed database cluster.

| ID | Component | Type | Hosted Apps | Resilience Notes |
| --- | --- | --- | --- | --- |
| IC-001 | API Gateway | web_gateway | APP-001 | Deployed across multiple availability zones with automated failover and rate limiting. |
| IC-002 | Workspace Compute Cluster | compute_cluster | APP-001, APP-002 | Auto-scaling node groups managed via Kubernetes with horizontal pod autoscalers. |
| IC-003 | Primary Database | managed_database | APP-001 | Multi-AZ deployment with automated backups and read replicas for high availability. |

#### Deployment Diagram
```mermaid
flowchart TD
  subgraph IC-001["API Gateway web_gateway"]
    APP-001["Workspace Core Service"]
  end
  subgraph IC-002["Workspace Compute Cluster compute_cluster"]
    APP-002["Billing and Identity Service"]
  end
  subgraph IC-003["Primary Database managed_database"]
    IC-003_NODE["Primary Database managed_database"]
  end
  APP-001 -->|REST| APP-002
```

### Security Architecture

- **Uncovered Baseline Items:** Authorization &amp; Least Privilege (RBAC), Secrets &amp; Credential Management, API Gateway, Rate Limiting &amp; Input Validation, Backup, Recovery &amp; Resilience

#### Security Controls
| ID | Control | Protected Assets | Threat Addressed |
| --- | --- | --- | --- |
| CTRL-001 | TLS 1.3 Transport Encryption | ENT-001, ENT-002 | Man-in-the-middle attacks on sensitive data in transit |
| CTRL-002 | AES-256 Encryption at Rest | ENT-002 | Unauthorized physical or database access to confidential subscription data |
| CTRL-003 | Enterprise Single Sign-On (SSO) | none | Unauthorized access via compromised passwords |
| CTRL-004 | Comprehensive Audit Logging | none | Undetected unauthorized administrative or user actions |

#### Risk Register
| ID | Severity | Risk Description | Mitigation | Owner | Label |
| --- | --- | --- | --- | --- | --- |
| RISK-001 | high | Tenant subscription data lacks dedicated isolation checks in the core service layer. | Implement strict tenant-based authorization middleware across all endpoints. | Engineering | assessment, needs expert review |

### Traceability Matrix


| Requirement | Capabilities | Applications | Data Entities | Infrastructure | Security Controls | Status |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-001 | CAP-001 | APP-001 | ENT-001 | IC-001, IC-002, IC-003 | CTRL-001 | LINKED |
| REQ-002 | CAP-002 | APP-002 | ENT-002 | IC-002 | CTRL-001, CTRL-002 | LINKED |
| REQ-003 | CAP-003 | APP-002 | ENT-002 | IC-002 | CTRL-001, CTRL-002, CTRL-003, CTRL-004 | LINKED |
| REQ-004 | CAP-004 | APP-002 | ENT-002 | IC-002 | CTRL-001, CTRL-002 | LINKED |

### Needs-Verification Register

| Element Type | Element ID | Source Ref / Note |
| --- | --- | --- |
| Process | PROC-001 | REQ-002 |
| Application | APP-001 | No source_ref supplied |
| Application | APP-002 | No source_ref supplied |
| SecurityControl | CTRL-001 | No source_ref supplied |
| SecurityControl | CTRL-002 | No source_ref supplied |
| SecurityControl | CTRL-003 | No source_ref supplied |
| SecurityControl | CTRL-004 | No source_ref supplied |
| Risk | RISK-001 | No source_ref supplied |
| Assumption | ASM-001 | No source_ref supplied |

---
## Sample C

**Industry:** `healthcare` | **Organization:** CareFirst Outpatient Network

### Executive Overview

CareFirst Outpatient Network (healthcare) maps 3 requirements across 3 business capabilities, 1 workflows, 2 applications, 3 data entities, 6 infrastructure nodes, and 1 security controls using recommended style \`modular_monolith\`.

### Requirements & Assumptions

#### Requirements
| ID | Type | Source | Requirement | Needs Verification |
| --- | --- | --- | --- | --- |
| REQ-001 | compliance | user | Enforce strict HIPAA protected health information (PHI) privacy and audit logs. | No |
| REQ-002 | non_functional | user | Support 110,000 annual patient visits growing 25% per year. | No |
| REQ-003 | functional | user | Top priorities include patient consent auditability and zero chart loss. | No |

#### Assumptions
- `ASM-001` **[CONFIRMED]** Cloud-based EHR migration is permissible under their compliance framework to achieve the 6-month rollout timeline. — Rationale: The brief mentions an on-prem EHR and a constrained 6-month timeline, but does not specify if cloud solutions are acceptable.
- `ASM-002` **[UNCONFIRMED]** The 25% annual visit growth will be absorbed through cloud auto-scaling infrastructure without architectural redesign. — Rationale: Derived from REQ-002 annual visit growth projections.
- `ASM-003` **[UNCONFIRMED]** Zero chart loss requires synchronous multi-region database replication to achieve RPO=0 and RTO&lt;15 minutes. — Rationale: Derived from REQ-003 zero chart loss priority.

#### Unanswered Clarifying Questions
_None._

### Business Architecture

#### Departments
- **Clinical Care:** Deliver patient care, ensure zero chart loss, and maintain accurate clinical records.
- **Patient Scheduling:** Manage outpatient clinic schedules and support annual patient visit growth.
- **Billing &amp; Claims:** Handle financial transactions, insurance claims, and revenue cycle operations.
- **Compliance &amp; Privacy:** Enforce HIPAA regulations, PHI privacy, audit logs, and patient consent auditability.
- **IT:** Manage systems architecture, EHR infrastructure, and non-functional scalability.

#### Capabilities
| ID | Capability | Owning Dept | Requirements | Manual |
| --- | --- | --- | --- | --- |
| CAP-001 | HIPAA Privacy and Audit Logging | Compliance &amp; Privacy | REQ-001 | No |
| CAP-002 | Scalable Visit Infrastructure | IT | REQ-002 | No |
| CAP-003 | Consent Auditability and Zero Chart Loss | Clinical Care | REQ-003 | No |

### Business Processes

#### `PROC-001` — Patient Consent and Chart Management Process (Capabilities: CAP-003)

```mermaid
flowchart TD
  S1["Capture Patient Consent - Patient"]
  S2{"Verify Consent Auditability - Clinical Staff"}
  S3["Store Chart Securely - Clinical Staff"]
  S1 -->|Consent Provided| S2
  S2 -->|Valid| S3
```

**Bottleneck Hypotheses:**
- `H1` (Steps: S2) **[hypothesis, needs verification]** Manual consent verification may cause delays in chart processing.

### Application Architecture

- **Recommended Style:** `modular_monolith`
- **Driving Requirements:** REQ-001, REQ-002, REQ-003
- **Trade-offs:**
  - Faster rollout timeline for compliance
  - Easier management of zero chart loss transactions
  - Lower initial operational complexity compared to distributed microservices

#### Applications
| ID | Application | Department | Capabilities | Vendor (Example) | Needs Verification |
| --- | --- | --- | --- | --- | --- |
| APP-001 | EHR Core Platform — Manages patient visits, clinical charts, and zero chart loss guarantees. | Clinical Care | CAP-002, CAP-003 | GenericEHR Vendor | Yes |
| APP-002 | Compliance Audit Logger — Enforces strict HIPAA protected health information privacy and audit logs. | Compliance &amp; Privacy | CAP-001 | AuditShield | Yes |

#### Integrations
| ID | Source | Target | Protocol | Data Exchanged |
| --- | --- | --- | --- | --- |
| INT-001 | APP-001 | APP-002 | Event_Bus | HIPAA audit logs and consent events |

### Data Architecture

#### Data Entities
| ID | Entity | Owning App | Sensitivity | Attributes |
| --- | --- | --- | --- | --- |
| ENT-001 | Patient Record | APP-001 | restricted | patient_id, first_name, last_name, date_of_birth, created_at |
| ENT-002 | Clinical Chart | APP-001 | restricted | chart_id, patient_id, provider_id, notes, updated_at |
| ENT-003 | Audit Log | APP-002 | confidential | log_id, actor_id, action_type, timestamp, payload_hash |

#### Storage Choices
- **Clinical Core** (`relational_sql`, entities: ENT-001, ENT-002): ACID compliance required for zero chart loss guarantees.
- **Audit Storage** (`object_storage`, entities: ENT-003): Write-once-read-many (WORM) storage for immutable compliance logs.

#### Entity-Relationship Diagram
```mermaid
erDiagram
  ENT-001 {
    string entity_name "Patient Record"
    string patient_id PK
    string first_name
    string last_name
    string date_of_birth
    string created_at
  }
  ENT-002 {
    string entity_name "Clinical Chart"
    string chart_id PK
    string patient_id
    string provider_id
    string notes
    string updated_at
  }
  ENT-003 {
    string entity_name "Audit Log"
    string log_id PK
    string actor_id
    string action_type
    string timestamp
    string payload_hash
  }
  ENT-001 ||--o{ ENT-002 : has_charts
  ENT-001 ||--o{ ENT-003 : audited_by
```

### Cloud and Infrastructure Architecture

- **Scalability & Resilience Overview:** The infrastructure scales horizontally to support 25 percent annual growth in patient visits while maintaining HIPAA compliance and zero chart loss guarantees.

| ID | Component | Type | Hosted Apps | Resilience Notes |
| --- | --- | --- | --- | --- |
| COMP-001 | API Gateway | web_gateway | APP-001, APP-002 | Multi-region load balancing with auto-scaling to handle peak patient visit traffic. |
| COMP-002 | EHR Compute Cluster | compute_cluster | APP-001 | Configured with Kubernetes horizontal pod autoscalers and node redundancy across availability zones. |
| COMP-003 | Clinical Database | managed_database | APP-001 | Multi-AZ deployment with synchronous replication and automated point-in-time recovery for zero chart loss. |
| COMP-004 | Audit Log Workers | serverless_workers | APP-002 | Event-driven serverless functions with automatic retries and dead-letter queues. |
| COMP-005 | Integration Message Bus | message_broker | APP-001, APP-002 | Partitioned topic structure with high durability and replication factor of three. |
| COMP-006 | Secure Object Store | object_store | APP-001, APP-002 | Server-side encryption with versioning and lifecycle policies for long-term HIPAA compliance archives. |

#### Deployment Diagram
```mermaid
flowchart TD
  subgraph COMP-001["API Gateway web_gateway"]
    APP-001["EHR Core Platform"]
    APP-002["Compliance Audit Logger"]
  end
  subgraph COMP-002["EHR Compute Cluster compute_cluster"]
    COMP-002_NODE["EHR Compute Cluster compute_cluster"]
  end
  subgraph COMP-003["Clinical Database managed_database"]
    COMP-003_NODE["Clinical Database managed_database"]
  end
  subgraph COMP-004["Audit Log Workers serverless_workers"]
    COMP-004_NODE["Audit Log Workers serverless_workers"]
  end
  subgraph COMP-005["Integration Message Bus message_broker"]
    COMP-005_NODE["Integration Message Bus message_broker"]
  end
  subgraph COMP-006["Secure Object Store object_store"]
    COMP-006_NODE["Secure Object Store object_store"]
  end
  APP-001 -->|Event_Bus| APP-002
```

### Security Architecture

- **Uncovered Baseline Items:** Authorization &amp; Least Privilege (RBAC), Encryption in Transit (TLS), Security Audit Logging &amp; Monitoring, Secrets &amp; Credential Management, API Gateway, Rate Limiting &amp; Input Validation, Backup, Recovery &amp; Resilience

#### Security Controls
| ID | Control | Protected Assets | Threat Addressed |
| --- | --- | --- | --- |
| CTRL-001 | PHI Encryption &amp; Access Governance | ENT-001, ENT-002 | Unauthorized read/write access to restricted patient records (ENT-001, ENT-002) mitigating RSK-001 |

#### Risk Register
| ID | Severity | Risk Description | Mitigation | Owner | Label |
| --- | --- | --- | --- | --- | --- |
| RSK-001 | critical | Potential unauthorized read access to restricted patient records via EHR Core Platform | Enforce strict RBAC and column-level encryption for all clinical tables | Security Engineering | assessment, needs expert review |

### Traceability Matrix


| Requirement | Capabilities | Applications | Data Entities | Infrastructure | Security Controls | Status |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-001 | CAP-001 | APP-002 | ENT-003 | COMP-001, COMP-004, COMP-005, COMP-006 | CTRL-001 | LINKED |
| REQ-002 | CAP-002 | APP-001 | ENT-001, ENT-002 | COMP-001, COMP-002, COMP-003, COMP-005, COMP-006 | CTRL-001 | LINKED |
| REQ-003 | CAP-003 | APP-001 | ENT-001, ENT-002 | COMP-001, COMP-002, COMP-003, COMP-005, COMP-006 | CTRL-001 | LINKED |

### Needs-Verification Register

| Element Type | Element ID | Source Ref / Note |
| --- | --- | --- |
| Capability | CAP-002 | user |
| Process | PROC-001 | REQ-003 |
| Application | APP-001 | No source_ref supplied |
| Application | APP-002 | No source_ref supplied |
| Integration | INT-001 | No source_ref supplied |
| InfrastructureComponent | COMP-001 | No source_ref supplied |
| InfrastructureComponent | COMP-002 | No source_ref supplied |
| InfrastructureComponent | COMP-003 | No source_ref supplied |
| InfrastructureComponent | COMP-004 | No source_ref supplied |
| InfrastructureComponent | COMP-005 | No source_ref supplied |
| InfrastructureComponent | COMP-006 | No source_ref supplied |
| SecurityControl | CTRL-001 | No source_ref supplied |
| Risk | RSK-001 | No source_ref supplied |
| Assumption | ASM-001 | No source_ref supplied |
| Assumption | ASM-002 | No source_ref supplied |
| Assumption | ASM-003 | No source_ref supplied |

---
## Sample D

**Industry:** `healthcare` | **Organization:** CareFirst Outpatient Network

### Executive Overview

CareFirst Outpatient Network (healthcare) maps 3 requirements across 3 business capabilities, 1 workflows, 2 applications, 2 data entities, 4 infrastructure nodes, and 2 security controls using recommended style \`modular_monolith\`.

### Requirements & Assumptions

#### Requirements
| ID | Type | Source | Requirement | Needs Verification |
| --- | --- | --- | --- | --- |
| REQ-01 | compliance | user | Enforce strict HIPAA protected health information (PHI) privacy and audit logs. | No |
| REQ-02 | non_functional | user | Support 110,000 annual patient visits growing 25% per year. | No |
| REQ-03 | functional | user | Ensure patient consent auditability and zero chart loss. | No |

#### Assumptions
- `ASM-01` **[CONFIRMED]** Cloud migration is acceptable for non-PHI administrative workloads while core EHR remains hybrid. — Rationale: Brief mentions on-prem EHR and strict HIPAA requirements but does not specify cloud adoption stance.
- `ASM-02` **[UNCONFIRMED]** IT department can scale infrastructure by 25% annually to meet visit growth. — Rationale: Required to support rapid patient volume expansion.

#### Unanswered Clarifying Questions
_None._

### Business Architecture

#### Departments
- **Compliance &amp; Privacy:** Enforce HIPAA privacy, audit logs, and patient consent auditability.
- **Clinical Care:** Manage patient visits, zero chart loss, and clinical workflows.
- **IT:** Support scaling infrastructure for patient visit growth.

#### Capabilities
| ID | Capability | Owning Dept | Requirements | Manual |
| --- | --- | --- | --- | --- |
| CAP-01 | PHI Privacy and Audit Logging | Compliance &amp; Privacy | REQ-01 | No |
| CAP-02 | High-Volume Scaling Infrastructure | IT | REQ-02 | Yes |
| CAP-03 | Patient Consent and Chart Integrity | Clinical Care | REQ-03 | No |

### Business Processes

#### `PROC-01` — Patient Consent and Chart Management (Capabilities: CAP-03)

```mermaid
flowchart TD
  S1["Collect patient consent - Clinical Staff"]
  S2{"Verify chart integrity - Clinical Staff"}
  S3["Store in EHR - Clinical Staff"]
  S1 --> S2
  S2 -->|Valid| S3
```

**Bottleneck Hypotheses:**
- `H-01` (Steps: S2) **[hypothesis, needs verification]** Manual chart verification may cause delays during peak hours.

### Application Architecture

- **Recommended Style:** `modular_monolith`
- **Driving Requirements:** REQ-01, REQ-03
- **Trade-offs:**
  - Easier transactional consistency for clinical data
  - Requires disciplined module boundaries

#### Applications
| ID | Application | Department | Capabilities | Vendor (Example) | Needs Verification |
| --- | --- | --- | --- | --- | --- |
| APP-01 | EHR Core System — Manage patient records and consent | Clinical Care | CAP-03, CAP-01 | Epic Systems | Yes |
| APP-02 | Cloud Analytics Engine — Process high-volume scaling infrastructure | IT | CAP-02 | Snowflake | Yes |

#### Integrations
| ID | Source | Target | Protocol | Data Exchanged |
| --- | --- | --- | --- | --- |
| INT-01 | APP-01 | APP-02 | REST | De-identified patient visit metrics |

### Data Architecture

#### Data Entities
| ID | Entity | Owning App | Sensitivity | Attributes |
| --- | --- | --- | --- | --- |
| ENT-01 | Patient Record | APP-01 | restricted | patient_id, first_name, last_name, date_of_birth, gender |
| ENT-02 | Patient Consent | APP-01 | confidential | consent_id, patient_id, consent_type, status, timestamp |

#### Storage Choices
- **Clinical Records** (`relational_sql`, entities: ENT-01, ENT-02): Requires strong ACID compliance, transactional integrity, and strict access controls for protected health information.

#### Entity-Relationship Diagram
```mermaid
erDiagram
  ENT-01 {
    string entity_name "Patient Record"
    string patient_id PK
    string first_name
    string last_name
    string date_of_birth
    string gender
  }
  ENT-02 {
    string entity_name "Patient Consent"
    string consent_id PK
    string patient_id
    string consent_type
    string status
    string timestamp
  }
  ENT-01 ||--o{ ENT-02 : has_consents
```

### Cloud and Infrastructure Architecture

- **Scalability & Resilience Overview:** Infrastructure components are designed to scale horizontally to support the 25 percent annual growth rate in patient visits.

| ID | Component | Type | Hosted Apps | Resilience Notes |
| --- | --- | --- | --- | --- |
| INFRA-01 | API Gateway | web_gateway | APP-01 | Deployed across multiple availability zones with auto-scaling to handle traffic spikes. |
| INFRA-02 | Core Compute Cluster | compute_cluster | APP-01 | Configured with horizontal pod autoscaling based on CPU and memory thresholds. |
| INFRA-03 | Analytics Processing Engine | compute_cluster | APP-02 | Scales worker nodes dynamically to accommodate high-volume analytics jobs. |
| INFRA-04 | Primary Patient Database | managed_database | APP-01 | Multi-AZ deployment with automated failover and daily encrypted snapshots. |

#### Deployment Diagram
```mermaid
flowchart TD
  subgraph INFRA-01["API Gateway web_gateway"]
    APP-01["EHR Core System"]
  end
  subgraph INFRA-02["Core Compute Cluster compute_cluster"]
    INFRA-02_NODE["Core Compute Cluster compute_cluster"]
  end
  subgraph INFRA-03["Analytics Processing Engine compute_cluster"]
    APP-02["Cloud Analytics Engine"]
  end
  subgraph INFRA-04["Primary Patient Database managed_database"]
    INFRA-04_NODE["Primary Patient Database managed_database"]
  end
  APP-01 -->|REST| APP-02
```

### Security Architecture

- **Uncovered Baseline Items:** Authorization &amp; Least Privilege (RBAC), Encryption in Transit (TLS), Security Audit Logging &amp; Monitoring, Secrets &amp; Credential Management, API Gateway, Rate Limiting &amp; Input Validation, Backup, Recovery &amp; Resilience

#### Security Controls
| ID | Control | Protected Assets | Threat Addressed |
| --- | --- | --- | --- |
| CTRL-01 | PHI Access Governance | ENT-01, ENT-02 | Unauthorized access to sensitive patient health records and confidential consent forms. |
| CTRL-02 | Database Encryption at Rest | ENT-01 | Data exfiltration from primary patient database storage. |

#### Risk Register
| ID | Severity | Risk Description | Mitigation | Owner | Label |
| --- | --- | --- | --- | --- | --- |
| RISK-01 | high | Potential unauthorized disclosure of restricted patient records via cloud analytics queries. | Enforce strict data masking and tokenization before data ingestion into the analytics engine. | Security Engineering | assessment, needs expert review |

### Traceability Matrix


| Requirement | Capabilities | Applications | Data Entities | Infrastructure | Security Controls | Status |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-01 | CAP-01 | APP-01 | ENT-01, ENT-02 | INFRA-01, INFRA-02, INFRA-04 | CTRL-01, CTRL-02 | LINKED |
| REQ-02 | CAP-02 | APP-02 | none | INFRA-03 | CTRL-02 | LINKED |
| REQ-03 | CAP-03 | APP-01 | ENT-01, ENT-02 | INFRA-01, INFRA-02, INFRA-04 | CTRL-01, CTRL-02 | LINKED |

### Needs-Verification Register

| Element Type | Element ID | Source Ref / Note |
| --- | --- | --- |
| Capability | CAP-02 | REQ-02 |
| Process | PROC-01 | REQ-03 |
| Application | APP-01 | No source_ref supplied |
| Application | APP-02 | No source_ref supplied |
| SecurityControl | CTRL-01 | PHI-01 |
| SecurityControl | CTRL-02 | ENC-01 |
| Risk | RISK-01 | No source_ref supplied |
| Assumption | ASM-01 | No source_ref supplied |
| Assumption | ASM-02 | REQ-02 |

---
## Sample E

**Industry:** `saas_startup` | **Organization:** NovaFlow B2B SaaS

### Executive Overview

NovaFlow B2B SaaS (saas_startup) maps 4 requirements across 4 business capabilities, 1 workflows, 1 applications, 2 data entities, 4 infrastructure nodes, and 1 security controls using recommended style \`modular_monolith\`.

### Requirements & Assumptions

#### Requirements
| ID | Type | Source | Requirement | Needs Verification |
| --- | --- | --- | --- | --- |
| REQ-01 | functional | user | Support multi-tenant workspace isolation for 350 business customers scaling 5x. | No |
| REQ-02 | compliance | user | Implement enterprise SSO and comprehensive audit logs. | No |
| REQ-03 | compliance | user | Achieve SOC 2 compliance for enterprise buyers. | No |
| REQ-04 | non_functional | user | Maintain infrastructure costs within a lean budget capped at $3.5k/mo. | No |

#### Assumptions
- `ASM-01` **[CONFIRMED]** The existing Django monolithic application will be retained while refactoring data access layers for tenant isolation rather than an immediate rewrite to microservices. — Rationale: Given the 45-person team size and $3.5k/mo budget, a rewrite is infeasible; evolutionary refactoring of the monolith is assumed.
- `ASM-02` **[UNCONFIRMED]** Finance department will directly monitor cloud infrastructure expenses to maintain the $3.5k/mo cap. — Rationale: Ensures accountability for REQ-04.

#### Unanswered Clarifying Questions
_None._

### Business Architecture

#### Departments
- **Product Engineering:** Develops and maintains multi-tenant architecture, SSO, and security features.
- **Security:** Manages compliance, audit logs, and SOC 2 readiness.
- **Finance:** Oversees infrastructure costs and budget adherence.

#### Capabilities
| ID | Capability | Owning Dept | Requirements | Manual |
| --- | --- | --- | --- | --- |
| CAP-01 | Multi-Tenant Workspace Isolation | Product Engineering | REQ-01 | No |
| CAP-02 | Enterprise SSO and Audit Logging | Product Engineering | REQ-02 | No |
| CAP-03 | SOC 2 Compliance Management | Security | REQ-03 | No |
| CAP-04 | Infrastructure Cost Optimization | Finance | REQ-04 | No |

### Business Processes

#### `PROC-01` — Workspace Provisioning and Isolation (Capabilities: CAP-01)

```mermaid
flowchart TD
  S1["Receive tenant workspace creation request - Product Engineering"]
  S2["Isolate tenant workspace resources - Product Engineering"]
  S3{"Verify tenant isolation boundaries - Product Engineering"}
  S1 --> S2
  S2 -->|Resources allocated| S3
```

**Bottleneck Hypotheses:**
- `HYP-01` (Steps: S2) **[hypothesis, needs verification]** Manual isolation steps may cause delays as tenant volume scales 5x.

### Application Architecture

- **Recommended Style:** `modular_monolith`
- **Driving Requirements:** REQ-01, REQ-04, ASM-01
- **Trade-offs:**
  - Faster initial development and easier maintenance
  - Lower operational overhead compared to distributed systems
  - Potential scaling bottlenecks if modules are not cleanly decoupled

#### Applications
| ID | Application | Department | Capabilities | Vendor (Example) | Needs Verification |
| --- | --- | --- | --- | --- | --- |
| APP-01 | Core Workspace Platform — Provides multi-tenant workspace isolation and enterprise SSO. | Product Engineering | CAP-01, CAP-02 | Custom Django | Yes |

#### Integrations
| ID | Source | Target | Protocol | Data Exchanged |
| --- | --- | --- | --- | --- |
| INT-01 | APP-01 | APP-01 | REST | Workspace configuration and audit logs |

### Data Architecture

#### Data Entities
| ID | Entity | Owning App | Sensitivity | Attributes |
| --- | --- | --- | --- | --- |
| ENT-01 | Workspace | APP-01 | internal | workspace_id, name, status, created_at |
| ENT-02 | Tenant Configuration | APP-01 | confidential | config_id, workspace_id, settings_json |

#### Storage Choices
- **Workspace Management** (`relational_sql`, entities: ENT-01, ENT-02): Relational storage ensures ACID compliance for tenant isolation and workspace provisioning.

#### Entity-Relationship Diagram
```mermaid
erDiagram
  ENT-01 {
    string entity_name "Workspace"
    string workspace_id PK
    string name
    string status
    string created_at
  }
  ENT-02 {
    string entity_name "Tenant Configuration"
    string config_id PK
    string workspace_id
    string settings_json
  }
  ENT-01 ||--|| ENT-02 : has_configuration
```

### Cloud and Infrastructure Architecture

- **Scalability & Resilience Overview:** The infrastructure scales horizontally via auto-scaling groups on the compute layer and managed database replicas, ensuring performance remains stable under load while adhering strictly to resource constraints.

| ID | Component | Type | Hosted Apps | Resilience Notes |
| --- | --- | --- | --- | --- |
| INF-01 | API Gateway | web_gateway | APP-01 | Deployed across multiple availability zones with automated failover and rate limiting. |
| INF-02 | Kubernetes Compute Cluster | compute_cluster | APP-01 | Auto-scaling node groups configured with pod disruption budgets. |
| INF-03 | Managed Relational Database | managed_database | APP-01 | Multi-AZ deployment with automated daily backups and synchronous standby replication. |
| INF-04 | Redis Cache Tier | cache_tier | APP-01 | Cluster mode enabled with replica nodes for high availability and session persistence. |

#### Deployment Diagram
```mermaid
flowchart TD
  subgraph INF-01["API Gateway web_gateway"]
    APP-01["Core Workspace Platform"]
  end
  subgraph INF-02["Kubernetes Compute Cluster compute_cluster"]
    INF-02_NODE["Kubernetes Compute Cluster compute_cluster"]
  end
  subgraph INF-03["Managed Relational Database managed_database"]
    INF-03_NODE["Managed Relational Database managed_database"]
  end
  subgraph INF-04["Redis Cache Tier cache_tier"]
    INF-04_NODE["Redis Cache Tier cache_tier"]
  end
```

### Security Architecture

- **Uncovered Baseline Items:** Authorization &amp; Least Privilege (RBAC), Encryption in Transit (TLS), Security Audit Logging &amp; Monitoring, Secrets &amp; Credential Management, API Gateway, Rate Limiting &amp; Input Validation, Backup, Recovery &amp; Resilience

#### Security Controls
| ID | Control | Protected Assets | Threat Addressed |
| --- | --- | --- | --- |
| SEC-01 | Confidential Data Encryption at Rest | ENT-02, APP-01 | Unauthorized access to confidential tenant configuration data in storage. |

#### Risk Register
| ID | Severity | Risk Description | Mitigation | Owner | Label |
| --- | --- | --- | --- | --- | --- |
| RSK-01 | high | Potential exposure of sensitive tenant data stored in the managed relational database if misconfigured. | Enforce strict IAM roles, encryption at rest via KMS, and regular security audits. | Security Team | assessment, needs expert review |

### Traceability Matrix


| Requirement | Capabilities | Applications | Data Entities | Infrastructure | Security Controls | Status |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-01 | CAP-01 | APP-01 | ENT-01, ENT-02 | INF-01, INF-02, INF-03, INF-04 | SEC-01 | LINKED |
| REQ-02 | CAP-02 | APP-01 | ENT-01, ENT-02 | INF-01, INF-02, INF-03, INF-04 | SEC-01 | LINKED |
| REQ-03 | CAP-03 | none | none | none | none | **HIGHLIGHT: NO DOWNSTREAM LINK** |
| REQ-04 | CAP-04 | none | none | none | none | **HIGHLIGHT: NO DOWNSTREAM LINK** |

### Needs-Verification Register

| Element Type | Element ID | Source Ref / Note |
| --- | --- | --- |
| Capability | CAP-03 | No source_ref supplied |
| Process | PROC-01 | REQ-01 |
| Application | APP-01 | No source_ref supplied |
| SecurityControl | SEC-01 | ENT-02 |
| Risk | RSK-01 | INF-03 |
| Assumption | ASM-01 | No source_ref supplied |
| Assumption | ASM-02 | No source_ref supplied |
