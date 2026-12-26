use crate::claims::{Binding, Table};
use rg_ir::finding::Finding;
use serde::Serialize;

#[derive(Debug, Clone, Serialize)]
pub struct ChangedSince {
    #[serde(rename = "ref")]
    pub git_ref: String,
    pub files: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct ParseError {
    pub file: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct SkippedTest {
    pub file: String,
    pub suite: String,
    pub test: String,
    pub reason: String,
}

#[derive(Debug, Clone, Serialize, Default)]
pub struct Summary {
    pub files: usize,
    pub suites: usize,
    pub tests: usize,
    pub errors: usize,
    pub warnings: usize,
    pub notes: usize,
    pub suppressed: usize,
    pub suppressions_ignored: usize,
    #[serde(default)]
    pub skipped: usize,
}

fn is_false(b: &bool) -> bool {
    !*b
}

#[derive(Debug, Clone, Serialize)]
pub struct Report {
    pub summary: Summary,
    pub declaration: Option<String>,
    pub config: Option<String>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub fragment: bool,
    pub changed_since: Option<ChangedSince>,
    pub findings: Vec<Finding>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub skipped_tests: Vec<SkippedTest>,
    pub parse_errors: Vec<ParseError>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub ignored_policy: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub claims: Option<Table>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub claim_binding: Option<Binding>,
}

impl Report {
    pub fn active(&self) -> impl Iterator<Item = &Finding> {
        self.findings.iter().filter(|f| f.is_active())
    }

    pub fn fails(&self, level: rg_ir::finding::Severity) -> bool {
        self.active().any(|f| f.gate >= level)
    }
}
