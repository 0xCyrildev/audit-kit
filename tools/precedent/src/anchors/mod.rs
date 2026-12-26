#![forbid(unsafe_code)]

mod benchmark;
mod cite;
mod index;
mod prose;
mod resolve;

pub use benchmark::{bench, BenchOptions, BenchReport, CorpusReport, CorpusStatus};
pub use cite::{citation_tokens, citations, cites_code, Citation, CitationKind};
pub use index::{
    parse_repo, FileFact, IndexOptions, IndexSet, ParseFailure, RepoIndex, SymbolInfo,
};
pub use prose::{prose_citations, resolve_text_with_prose};
pub use resolve::resolve_text;

use serde::{Deserialize, Serialize};

pub const ANCHORS_SCHEMA: &str = "priorart.anchors/v1";
pub const ANCHORS_BENCH_SCHEMA: &str = "priorart.anchors-bench/v1";

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum AnchorKind {
    Contract,
    Function,
    StateVar,
    File,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct Span {
    pub start_byte: u32,
    pub end_byte: u32,
    pub start_line: u32,
    pub end_line: u32,
}

impl Span {
    pub const ZERO: Span = Span {
        start_byte: 0,
        end_byte: 0,
        start_line: 1,
        end_line: 1,
    };
}

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct Anchor {
    pub repo: String,
    pub commit: String,
    pub file: String,
    pub span: Span,
    pub kind: AnchorKind,
    pub symbol: String,
    pub confidence: u8,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum AbstainReason {
    NoCitation,
    RepoUnavailable,
    FileMissing,
    NotFound,
    Ambiguous,
    LineOutOfRange,
    ParseFailure,
    CommitMismatch,
    IoError,
}

impl AbstainReason {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::NoCitation => "no-citation",
            Self::RepoUnavailable => "repo-unavailable",
            Self::FileMissing => "file-missing",
            Self::NotFound => "not-found",
            Self::Ambiguous => "ambiguous",
            Self::LineOutOfRange => "line-out-of-range",
            Self::ParseFailure => "parse-failure",
            Self::CommitMismatch => "commit-mismatch",
            Self::IoError => "io-error",
        }
    }

    pub const fn priority(self) -> u8 {
        match self {
            Self::NoCitation => 0,
            Self::IoError => 10,
            Self::RepoUnavailable => 20,
            Self::CommitMismatch => 25,
            Self::ParseFailure => 30,
            Self::FileMissing => 40,
            Self::LineOutOfRange => 50,
            Self::Ambiguous => 60,
            Self::NotFound => 70,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct Abstention {
    pub citation: Option<String>,
    pub reason: AbstainReason,
    pub detail: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AnchorSet {
    pub schema: String,
    pub cites_code: bool,
    pub citations: Vec<Citation>,
    pub anchors: Vec<Anchor>,
    pub abstentions: Vec<Abstention>,
}

impl AnchorSet {
    pub fn resolved(&self) -> bool {
        !self.anchors.is_empty()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn span_and_reason_round_trip_through_json() {
        let span = Span {
            start_byte: 10,
            end_byte: 42,
            start_line: 2,
            end_line: 4,
        };
        let text = serde_json::to_string(&span).expect("serialise span");
        assert_eq!(
            serde_json::from_str::<Span>(&text).expect("parse span"),
            span
        );

        for reason in [
            AbstainReason::NoCitation,
            AbstainReason::RepoUnavailable,
            AbstainReason::FileMissing,
            AbstainReason::NotFound,
            AbstainReason::Ambiguous,
            AbstainReason::LineOutOfRange,
            AbstainReason::ParseFailure,
            AbstainReason::CommitMismatch,
            AbstainReason::IoError,
        ] {
            let text = serde_json::to_string(&reason).expect("serialise reason");
            let back: AbstainReason = serde_json::from_str(&text).expect("parse reason");
            assert_eq!(back, reason);
            assert!(!reason.as_str().is_empty());
        }
        for kind in [
            AnchorKind::Contract,
            AnchorKind::Function,
            AnchorKind::StateVar,
            AnchorKind::File,
        ] {
            let text = serde_json::to_string(&kind).expect("serialise kind");
            assert!(!text.is_empty());
            let back: AnchorKind = serde_json::from_str(&text).expect("parse kind");
            assert_eq!(back, kind);
        }
    }
}
