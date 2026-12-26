#![forbid(unsafe_code)]

mod anchor;
mod native;
mod solidity;
mod synutil;
pub mod target;

use serde::{Deserialize, Serialize};
use std::fmt;
use std::path::{Path, PathBuf};

pub use target::{
    MAX_SOURCE_FILE_BYTES, MAX_SOURCE_FILES, MAX_SOURCE_TOTAL_BYTES, MAX_WALK_DEPTH, TargetRoot,
};

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum Provenance {
    Idl,
    AnchorStruct,
    NativeCheck,
    SolidityModifier,
    SolidityBody,
}

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
pub struct Span {
    pub file: String,
    pub line: u32,
    pub column: u32,
    pub text: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Authority {
    Signer {
        account: String,
        spans: Vec<Span>,
        provenance: Provenance,
    },
    Role {
        name: String,
        spans: Vec<Span>,
        provenance: Provenance,
    },
    Owner {
        spans: Vec<Span>,
        provenance: Provenance,
    },
    None {
        spans: Vec<Span>,
        provenance: Provenance,
    },
    Unknown {
        reason: String,
        spans: Vec<Span>,
        provenance: Provenance,
    },
}

impl Authority {
    pub fn kind(&self) -> &'static str {
        match self {
            Authority::Signer { .. } => "signer",
            Authority::Role { .. } => "role",
            Authority::Owner { .. } => "owner",
            Authority::None { .. } => "none",
            Authority::Unknown { .. } => "unknown",
        }
    }

    pub fn name(&self) -> Option<&str> {
        match self {
            Authority::Signer { account, .. } => Some(account),
            Authority::Role { name, .. } => Some(name),
            Authority::Owner { .. } | Authority::None { .. } | Authority::Unknown { .. } => None,
        }
    }

    pub fn spans(&self) -> &[Span] {
        match self {
            Authority::Signer { spans, .. }
            | Authority::Role { spans, .. }
            | Authority::Owner { spans, .. }
            | Authority::None { spans, .. }
            | Authority::Unknown { spans, .. } => spans,
        }
    }

    pub fn provenance(&self) -> Provenance {
        match self {
            Authority::Signer { provenance, .. }
            | Authority::Role { provenance, .. }
            | Authority::Owner { provenance, .. }
            | Authority::None { provenance, .. }
            | Authority::Unknown { provenance, .. } => *provenance,
        }
    }

    pub fn is_unknown(&self) -> bool {
        matches!(self, Authority::Unknown { .. })
    }

    fn absorb(&mut self, other: &Authority) {
        if !same_requirement(self, other) {
            return;
        }
        let extra: Vec<Span> = other
            .spans()
            .iter()
            .filter(|span| !self.spans().contains(span))
            .cloned()
            .collect();
        match self {
            Authority::Signer { spans, .. }
            | Authority::Role { spans, .. }
            | Authority::Owner { spans, .. }
            | Authority::None { spans, .. }
            | Authority::Unknown { spans, .. } => spans.extend(extra),
        }
    }
}

fn same_requirement(a: &Authority, b: &Authority) -> bool {
    match (a, b) {
        (Authority::Signer { account: x, .. }, Authority::Signer { account: y, .. }) => x == y,
        (Authority::Role { name: x, .. }, Authority::Role { name: y, .. }) => x == y,
        (Authority::Owner { .. }, Authority::Owner { .. }) => true,
        (Authority::None { .. }, Authority::None { .. }) => true,
        (Authority::Unknown { reason: x, .. }, Authority::Unknown { reason: y, .. }) => x == y,
        _ => false,
    }
}

fn dedupe(mut authorities: Vec<Authority>) -> Vec<Authority> {
    let mut out: Vec<Authority> = Vec::new();
    for authority in authorities.drain(..) {
        match out
            .iter_mut()
            .find(|seen| same_requirement(seen, &authority))
        {
            Some(seen) => seen.absorb(&authority),
            None => out.push(authority),
        }
    }
    out
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PdaConstraint {
    pub account: String,
    pub seeds: Vec<String>,
    pub bump: Option<String>,
    pub binds_signer: Vec<String>,
    pub span: Span,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum ConstraintKind {
    HasOne { account: String },
    KeyEquals { left: String, right: String },
    OwnedBy { expression: String },
    AtAddress { expression: String },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AccountConstraint {
    pub account: String,
    pub kind: ConstraintKind,
    pub span: Span,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryPointKind {
    Instruction,
    Function,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
pub enum Language {
    #[serde(rename = "anchor")]
    Anchor,
    #[serde(rename = "native")]
    NativeSolana,
    #[serde(rename = "solidity")]
    Solidity,
}

impl Language {
    fn rank(self) -> u8 {
        match self {
            Language::Anchor => 0,
            Language::NativeSolana => 1,
            Language::Solidity => 2,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Language::Anchor => "anchor",
            Language::NativeSolana => "native",
            Language::Solidity => "solidity",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct EntryPoint {
    pub program: String,
    pub name: String,
    pub kind: EntryPointKind,
    pub authorities: Vec<Authority>,
    pub unknown_reasons: Vec<String>,
    pub source_span: Span,
    pub pdas: Vec<PdaConstraint>,
    pub constraints: Vec<AccountConstraint>,
    pub notes: Vec<String>,
}

impl EntryPoint {
    fn new(program: &str, name: &str, kind: EntryPointKind, source_span: Span) -> Self {
        Self {
            program: program.to_string(),
            name: name.to_string(),
            kind,
            authorities: Vec::new(),
            unknown_reasons: Vec::new(),
            source_span,
            pdas: Vec::new(),
            constraints: Vec::new(),
            notes: Vec::new(),
        }
    }

    fn with_authorities(mut self, authorities: Vec<Authority>, none: Authority) -> Self {
        let deduped = dedupe(authorities);
        self.authorities = if deduped.is_empty() {
            vec![none]
        } else {
            deduped
        };
        self
    }

    fn unknown(mut self, reason: String, span: Span, provenance: Provenance) -> Self {
        self.unknown_reasons.push(reason.clone());
        self.authorities = vec![Authority::Unknown {
            reason,
            spans: vec![span],
            provenance,
        }];
        self
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Program {
    pub name: String,
    pub id: Option<String>,
    pub language: Language,
    pub entry_points: Vec<EntryPoint>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ProgramModel {
    pub target: String,
    pub programs: Vec<Program>,
    pub notes: Vec<String>,
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ResolveOptions {
    pub commit: Option<String>,
}

impl ProgramModel {
    pub fn resolve(target: &Path) -> Result<Self, ProgramError> {
        Self::resolve_with(target, &ResolveOptions::default())
    }

    pub fn resolve_with(target: &Path, options: &ResolveOptions) -> Result<Self, ProgramError> {
        if let Some(commit) = &options.commit {
            return Err(ProgramError::Unsupported(format!(
                "pinned commit `{commit}` is not supported by the program model; check the commit \
                 out and pass that directory"
            )));
        }
        let root = TargetRoot::new(target)?;
        let inventory = root.inventory()?;
        let mut notes = inventory.notes;

        let mut rust_files: Vec<(String, String)> = Vec::new();
        for relative in &inventory.rust {
            match root.read(relative) {
                Ok(source) => rust_files.push((relative.clone(), source)),
                Err(error) => notes.push(format!("{relative}: {}", error.reason())),
            }
        }
        let mut solidity_files: Vec<(String, String)> = Vec::new();
        for relative in inventory
            .solidity
            .iter()
            .chain(inventory.solidity_deps.iter())
        {
            match root.read(relative) {
                Ok(source) => solidity_files.push((relative.clone(), source)),
                Err(error) => notes.push(format!("{relative}: {}", error.reason())),
            }
        }
        let mut idl_texts: Vec<(String, String)> = Vec::new();
        for relative in &inventory.idl {
            match root.read(relative) {
                Ok(text) => idl_texts.push((relative.clone(), text)),
                Err(error) => notes.push(format!("{relative}: {}", error.reason())),
            }
        }

        let (mut programs, anchor_notes) = anchor::collect(&rust_files, &idl_texts);
        notes.extend(anchor_notes);
        let (native_programs, native_notes) = native::collect(&rust_files);
        notes.extend(native_notes);
        let (solidity_programs, solidity_notes) =
            solidity::collect(&solidity_files, &inventory.solidity);
        notes.extend(solidity_notes);
        programs.extend(native_programs);
        programs.extend(solidity_programs);
        programs.retain(|program| !program.entry_points.is_empty());

        if programs.is_empty() {
            return Err(ProgramError::Unsupported(format!(
                "no Anchor program, native Solana handler or Solidity contract was found under \
                 the target `{}`",
                root.name()
            )));
        }

        for program in &mut programs {
            program.entry_points.sort_by(|a, b| {
                (
                    &a.source_span.file,
                    a.source_span.line,
                    a.source_span.column,
                    &a.name,
                )
                    .cmp(&(
                        &b.source_span.file,
                        b.source_span.line,
                        b.source_span.column,
                        &b.name,
                    ))
            });
        }
        programs.sort_by(|a, b| {
            (a.language.rank(), &a.name, &a.id).cmp(&(b.language.rank(), &b.name, &b.id))
        });
        notes.sort();
        notes.dedup();
        Ok(Self {
            target: root.name().to_string(),
            programs,
            notes,
        })
    }

    pub fn entry_point(&self, program: &str, name: &str) -> Option<&EntryPoint> {
        self.programs
            .iter()
            .find(|candidate| candidate.name == program || candidate.id.as_deref() == Some(program))
            .and_then(|candidate| {
                candidate
                    .entry_points
                    .iter()
                    .find(|entry| entry.name == name)
            })
    }

    pub fn entry_points(&self) -> impl Iterator<Item = &EntryPoint> {
        self.programs
            .iter()
            .flat_map(|program| &program.entry_points)
    }

    pub fn to_json_pretty(&self) -> String {
        serde_json::to_string_pretty(self).expect("ProgramModel is serialisable")
    }
}

#[derive(Debug)]
pub enum ProgramError {
    Io {
        path: PathBuf,
        source: std::io::Error,
    },
    Unsupported(String),
    OutsideTarget {
        path: String,
        root: PathBuf,
    },
    InputTooLarge {
        path: String,
        bytes: u64,
        limit: u64,
    },
    TotalTooLarge {
        bytes: u64,
        limit: u64,
    },
    TooManyFiles {
        limit: usize,
    },
    TooDeep {
        path: PathBuf,
        limit: usize,
    },
    NotRegular {
        path: String,
    },
    NotUtf8 {
        path: String,
    },
}

impl ProgramError {
    pub fn reason(&self) -> String {
        match self {
            ProgramError::Io { source, .. } => source.to_string(),
            ProgramError::Unsupported(message) => message.clone(),
            ProgramError::OutsideTarget { .. } => "outside the target root".to_string(),
            ProgramError::InputTooLarge { bytes, limit, .. } => {
                format!("{bytes} bytes is over the {limit}-byte per-file limit")
            }
            ProgramError::TotalTooLarge { bytes, limit } => {
                format!("the sources total {bytes} bytes, over the {limit}-byte total limit")
            }
            ProgramError::TooManyFiles { limit } => {
                format!("more than {limit} source files; that is the per-run file limit")
            }
            ProgramError::TooDeep { limit, .. } => {
                format!("directory nesting is deeper than the {limit}-level depth limit")
            }
            ProgramError::NotRegular { .. } => "not a regular file".to_string(),
            ProgramError::NotUtf8 { .. } => "not valid UTF-8".to_string(),
        }
    }
}

impl fmt::Display for ProgramError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ProgramError::Io { path, source } => write!(f, "{}: {source}", path.display()),
            ProgramError::Unsupported(message) => write!(f, "{message}"),
            ProgramError::OutsideTarget { path, .. } => {
                write!(f, "{path}: outside the target root")
            }
            ProgramError::InputTooLarge { path, bytes, limit } => write!(
                f,
                "{path}: {bytes} bytes is over the {limit}-byte per-file limit; it was not read"
            ),
            ProgramError::TotalTooLarge { bytes, limit } => write!(
                f,
                "the sources total {bytes} bytes, over the {limit}-byte total limit; the model \
                 was not built"
            ),
            ProgramError::TooManyFiles { limit } => {
                write!(
                    f,
                    "more than {limit} source files; that is the per-run file limit"
                )
            }
            ProgramError::TooDeep { path, limit } => write!(
                f,
                "{}: directory nesting is deeper than the {limit}-level depth limit",
                path.file_name()
                    .map(|name| name.to_string_lossy())
                    .unwrap_or_default()
            ),
            ProgramError::NotRegular { path } => {
                write!(f, "{path}: not a regular file; it was not read")
            }
            ProgramError::NotUtf8 { path } => {
                write!(f, "{path}: not valid UTF-8; it was not parsed")
            }
        }
    }
}

impl std::error::Error for ProgramError {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unknown_is_an_answer_with_a_reason() {
        let a = Authority::Unknown {
            reason: "inherited modifier not resolved".to_string(),
            spans: vec![Span {
                file: "src/a.sol".to_string(),
                line: 1,
                column: 1,
                text: "function f()".to_string(),
            }],
            provenance: Provenance::SolidityModifier,
        };
        assert!(a.is_unknown());
        assert_eq!(a.kind(), "unknown");
        assert_eq!(a.name(), None);
        assert_eq!(a.provenance(), Provenance::SolidityModifier);
        assert!(
            !Authority::None {
                spans: Vec::new(),
                provenance: Provenance::SolidityBody
            }
            .is_unknown()
        );
    }

    #[test]
    fn duplicates_merge_spans_in_discovery_order() {
        let first = Span {
            file: "src/lib.rs".to_string(),
            line: 3,
            column: 5,
            text: "Signer<'info>".to_string(),
        };
        let second = Span {
            file: "src/lib.rs".to_string(),
            line: 9,
            column: 5,
            text: "authority.is_signer".to_string(),
        };
        let merged = dedupe(vec![
            Authority::Signer {
                account: "authority".to_string(),
                spans: vec![first.clone()],
                provenance: Provenance::AnchorStruct,
            },
            Authority::Signer {
                account: "authority".to_string(),
                spans: vec![second.clone()],
                provenance: Provenance::NativeCheck,
            },
            Authority::Role {
                name: "admin".to_string(),
                spans: vec![first],
                provenance: Provenance::SolidityBody,
            },
        ]);
        assert_eq!(merged.len(), 2);
        assert_eq!(merged[0].spans(), &[first_span(), second]);
        assert_eq!(merged[0].provenance(), Provenance::AnchorStruct);
    }

    fn first_span() -> Span {
        Span {
            file: "src/lib.rs".to_string(),
            line: 3,
            column: 5,
            text: "Signer<'info>".to_string(),
        }
    }

    #[test]
    fn an_entry_point_carries_every_required_authority() {
        let span = first_span();
        let entry = EntryPoint::new("vault", "withdraw", EntryPointKind::Instruction, span)
            .with_authorities(
                vec![
                    Authority::Signer {
                        account: "authority".to_string(),
                        spans: vec![first_span()],
                        provenance: Provenance::AnchorStruct,
                    },
                    Authority::Role {
                        name: "keeper".to_string(),
                        spans: vec![first_span()],
                        provenance: Provenance::SolidityBody,
                    },
                ],
                Authority::None {
                    spans: vec![first_span()],
                    provenance: Provenance::AnchorStruct,
                },
            );
        assert_eq!(entry.authorities.len(), 2);
        assert!(!entry.authorities.iter().any(Authority::is_unknown));
    }

    #[test]
    fn an_empty_answer_is_the_explicit_none() {
        let span = first_span();
        let entry = EntryPoint::new("vault", "open", EntryPointKind::Function, span.clone())
            .with_authorities(
                Vec::new(),
                Authority::None {
                    spans: vec![span.clone()],
                    provenance: Provenance::SolidityBody,
                },
            );
        assert_eq!(entry.authorities.len(), 1);
        assert_eq!(entry.authorities[0].kind(), "none");
        assert_eq!(entry.authorities[0].spans()[0].line, 3);
    }

    #[test]
    fn a_failed_resolution_drops_known_authorities() {
        let span = first_span();
        let entry = EntryPoint::new("vault", "close", EntryPointKind::Function, span.clone())
            .with_authorities(
                vec![Authority::Signer {
                    account: "authority".to_string(),
                    spans: vec![span.clone()],
                    provenance: Provenance::SolidityModifier,
                }],
                Authority::None {
                    spans: vec![span.clone()],
                    provenance: Provenance::SolidityBody,
                },
            )
            .unknown(
                "modifier `onlyAdmin` not found".to_string(),
                span,
                Provenance::SolidityModifier,
            );
        assert_eq!(entry.authorities.len(), 1);
        assert!(entry.authorities[0].is_unknown());
        assert_eq!(entry.unknown_reasons.len(), 1);
    }

    #[test]
    fn lookup_accepts_a_program_name_or_id() {
        let span = first_span();
        let entry = EntryPoint::new("vault", "withdraw", EntryPointKind::Instruction, span)
            .with_authorities(
                Vec::new(),
                Authority::None {
                    spans: Vec::new(),
                    provenance: Provenance::AnchorStruct,
                },
            );
        let model = ProgramModel {
            target: "fixture".to_string(),
            programs: vec![Program {
                name: "vault".to_string(),
                id: Some("Vau1t1111111111111111111111111111111111111".to_string()),
                language: Language::Anchor,
                entry_points: vec![entry],
            }],
            notes: Vec::new(),
        };
        assert!(model.entry_point("vault", "withdraw").is_some());
        assert!(
            model
                .entry_point("Vau1t1111111111111111111111111111111111111", "withdraw")
                .is_some()
        );
        assert!(model.entry_point("vault", "close").is_none());
        assert!(model.entry_point("other", "withdraw").is_none());
    }

    #[test]
    fn a_pinned_commit_is_refused_rather_than_pretended() {
        let error = ProgramModel::resolve_with(
            Path::new("."),
            &ResolveOptions {
                commit: Some("deadbeef".to_string()),
            },
        )
        .unwrap_err();
        assert!(error.to_string().contains("not supported"));
    }
}
