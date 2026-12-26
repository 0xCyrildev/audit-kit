use serde::Serialize;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Severity {
    Note,
    Warn,
    Error,
}

impl Severity {
    pub fn as_str(self) -> &'static str {
        match self {
            Severity::Note => "note",
            Severity::Warn => "warn",
            Severity::Error => "error",
        }
    }

    pub fn sarif_level(self) -> &'static str {
        match self {
            Severity::Note => "note",
            Severity::Warn => "warning",
            Severity::Error => "error",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Suppression {
    pub line: u32,
    pub reason: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct Finding {
    pub rule: &'static str,
    pub slug: &'static str,
    pub severity: Severity,
    #[serde(skip)]
    pub raised: Severity,
    #[serde(skip)]
    pub gate: Severity,
    pub file: String,
    pub line: u32,
    pub column: u32,
    pub suite: String,
    pub tests: Vec<String>,
    pub message: String,
    pub evidence: String,
    pub help: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub suppressed: Option<Suppression>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ignored_suppression: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ignored_reason: Option<String>,
}

impl Finding {
    pub fn is_active(&self) -> bool {
        self.suppressed.is_none()
    }
}

#[cfg(test)]
mod tests {
    use super::{Finding, Severity, Suppression};

    #[test]
    fn every_severity_has_its_text_spelling() {
        assert_eq!(Severity::Note.as_str(), "note");
        assert_eq!(Severity::Warn.as_str(), "warn");
        assert_eq!(Severity::Error.as_str(), "error");
        assert!(Severity::Note < Severity::Warn);
        assert!(Severity::Warn < Severity::Error);
    }

    #[test]
    fn every_severity_has_its_sarif_level() {
        assert_eq!(Severity::Note.sarif_level(), "note");
        assert_eq!(Severity::Warn.sarif_level(), "warning");
        assert_eq!(Severity::Error.sarif_level(), "error");
    }

    fn finding() -> Finding {
        Finding {
            rule: "RG01",
            slug: "attacker-holds-privilege",
            severity: Severity::Error,
            raised: Severity::Error,
            gate: Severity::Error,
            file: "tests/poc.t.sol".to_string(),
            line: 1,
            column: 1,
            suite: "Poc".to_string(),
            tests: vec!["test_attack".to_string()],
            message: "message".to_string(),
            evidence: "evidence".to_string(),
            help: "help",
            suppressed: None,
            ignored_suppression: None,
            ignored_reason: None,
        }
    }

    #[test]
    fn a_finding_is_active_unless_it_has_a_suppression() {
        assert!(finding().is_active());
        let mut suppressed = finding();
        suppressed.suppressed = Some(Suppression {
            line: 1,
            reason: "not reachable".to_string(),
        });
        assert!(!suppressed.is_active());
    }
}
