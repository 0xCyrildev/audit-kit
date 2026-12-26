use serde::{Deserialize, Serialize};

pub const DOSSIER_SCHEMA: &str = "priorart.dossier/v1";

pub const CHECK_SCHEMA: &str = "priorart.check/v1";

pub const REJECTIONS_SCHEMA: &str = "priorart.rejections-summary/v1";

// ------------------------------------------------------------------ dossier

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Dossier {
    pub schema: String,
    pub tool: ToolInfo,
    pub program: Program,
    pub sources: Vec<Source>,
    pub items: Vec<Item>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ToolInfo {
    pub name: String,
    pub version: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
pub struct Program {
    pub id: String,
    pub name: Option<String>,
    pub platform: Option<String>,
    pub url: Option<String>,
    pub scope_url: Option<String>,
    pub payout: Option<Payout>,
    pub prior_audits: Vec<PriorAudit>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Payout {
    pub tier_shape: String,
    pub floor_status: Option<String>,
    pub floor_severity: Option<String>,
    pub source_url: Option<String>,
    pub retrieved: Option<String>,
    pub section: Option<String>,
    pub quote: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
pub struct PriorAudit {
    pub firm: Option<String>,
    pub url: Option<String>,
    pub covers: Vec<String>,
    pub known_issues: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Source {
    pub id: String,
    pub kind: String,
    pub title: Option<String>,
    pub path: String,
    pub sha256: String,
    pub pages: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Item {
    pub id: String,
    pub source_id: String,
    pub kind: String,
    pub title: Option<String>,
    pub section: Option<String>,
    pub page: usize,
    pub quote: String,
    pub identifiers: Vec<String>,
    pub mechanism_class: Option<String>,
    pub clause_class: Option<String>,
    pub text: String,
}

// -------------------------------------------------------------------- check

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct CheckReport {
    pub schema: String,
    pub tool_version: String,
    pub finding: FindingRef,
    pub dossier: DossierRef,
    pub prior_art: Vec<PriorArt>,
    pub exclusions: Vec<ExclusionEvidence>,
    pub payout: PayoutEvidence,
    pub notes: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct FindingRef {
    pub path: String,
    pub sha256: String,
    pub identifiers: Vec<String>,
    pub claimed_severity: Option<String>,
    pub mechanism_class: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct DossierRef {
    pub path: String,
    pub schema: String,
    pub program_id: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct PriorArt {
    pub item_id: String,
    pub source_id: String,
    pub source_kind: String,
    pub source_title: Option<String>,
    pub path: String,
    pub page: usize,
    pub section: Option<String>,
    pub quote: String,
    pub shared_identifiers: Vec<String>,
    pub mechanism_class: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ExclusionEvidence {
    pub clause_class: Option<String>,
    pub precondition: String,
    pub clause: String,
    pub item_id: String,
    pub source_id: String,
    pub page: usize,
    pub section: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct PayoutEvidence {
    pub tier_shape: Option<String>,
    pub floor: Option<String>,
    pub claimed_severity: Option<String>,
    pub payable: Option<bool>,
    pub citation: Option<String>,
    pub section: Option<String>,
    pub quote: Option<String>,
    pub detail: Option<String>,
}

// -------------------------------------------------------------------- scope

pub const GATES: [GateSpec; 4] = [
    GateSpec {
        id: "G1",
        question: "Can it be paid?",
        checks: "the claimed severity against the program's payout tier shape and floor",
    },
    GateSpec {
        id: "G2",
        question: "Is it excluded?",
        checks: "the finding's preconditions against the program's exclusion clause classes",
    },
    GateSpec {
        id: "G3",
        question: "Is the root cause in scope?",
        checks: "the paths the finding cites against the in-scope file list",
    },
    GateSpec {
        id: "G4",
        question: "Has this been found?",
        checks: "prior audit coverage and ranked prior items sharing strong identifiers",
    },
];

#[derive(Debug, Clone, Copy)]
pub struct GateSpec {
    pub id: &'static str,
    pub question: &'static str,
    pub checks: &'static str,
}
