mod extract;

pub use extract::{classify, Extractor, MAX_TEXT_BYTES};

use crate::render::text::sanitize;
use serde::{Deserialize, Serialize};
use std::sync::OnceLock;

pub const TAXONOMY_YAML: &str = include_str!("../../vocab/taxonomy.yaml");

pub const TAXONOMY_SCHEMA: &str = "priorart.taxonomy/v1";
pub const TAXONOMY_CLASSIFY_SCHEMA: &str = "priorart.taxonomy-classify/v1";
pub const TAXONOMY_VERSION: u32 = 1;
pub const ROOT_CAUSES: usize = 20;
pub const IMPACTS: usize = 5;
pub const ASSETS: usize = 5;
pub const ABSTAIN_NO_MECHANISM: &str = "no-mechanism";

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct Taxonomy {
    pub version: u32,
    pub root_causes: Vec<Class>,
    pub impacts: Vec<Class>,
    pub assets: Vec<Class>,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct Class {
    pub id: String,
    pub name: String,
    pub definition: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cues: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub anti_cues: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub symbols: Vec<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Deserialize, Serialize)]
pub struct Span {
    pub start_byte: usize,
    pub end_byte: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Deserialize, Serialize)]
pub struct Match {
    pub class: String,
    pub span: Span,
    pub term: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct MechanismSet {
    pub schema: String,
    pub root_causes: Vec<Match>,
    pub impacts: Vec<Match>,
    pub assets: Vec<Match>,
    pub abstain_reason: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct FileClassification {
    pub file: String,
    pub text_sha256: String,
    pub text_bytes: usize,
    pub mechanism: MechanismSet,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct ClassifyReport {
    pub schema: String,
    pub taxonomy_version: u32,
    pub taxonomy_source: String,
    pub results: Vec<FileClassification>,
}

impl ClassifyReport {
    pub fn new(results: Vec<FileClassification>) -> Self {
        Self {
            schema: TAXONOMY_CLASSIFY_SCHEMA.to_string(),
            taxonomy_version: TAXONOMY_VERSION,
            taxonomy_source: "vocab/taxonomy.yaml".to_string(),
            results,
        }
    }
}

fn parsed(yaml: &str) -> Taxonomy {
    serde_saphyr::from_str(yaml)
        .unwrap_or_else(|e| panic!("vendored vocabulary (taxonomy.yaml) did not parse: {e}"))
}

pub fn taxonomy() -> &'static Taxonomy {
    static DOC: OnceLock<Taxonomy> = OnceLock::new();
    DOC.get_or_init(|| parsed(TAXONOMY_YAML))
}

pub fn root_cause_ids() -> Vec<&'static str> {
    taxonomy()
        .root_causes
        .iter()
        .map(|c| c.id.as_str())
        .collect()
}

pub fn impact_ids() -> Vec<&'static str> {
    taxonomy().impacts.iter().map(|c| c.id.as_str()).collect()
}

pub fn asset_ids() -> Vec<&'static str> {
    taxonomy().assets.iter().map(|c| c.id.as_str()).collect()
}

pub fn class(id: &str) -> Option<&'static Class> {
    taxonomy()
        .root_causes
        .iter()
        .chain(taxonomy().impacts.iter())
        .chain(taxonomy().assets.iter())
        .find(|c| c.id == id)
}

pub fn render_text(report: &ClassifyReport) -> String {
    fn quoted(term: &str) -> String {
        format!("{:?}", sanitize(term))
    }
    let mut out = String::new();
    for (i, result) in report.results.iter().enumerate() {
        if i > 0 {
            out.push('\n');
        }
        out.push_str(&format!(
            "{}  bytes {}  sha256 {}\n",
            sanitize(&result.file),
            result.text_bytes,
            result.text_sha256
        ));
        let mechanism = &result.mechanism;
        for m in &mechanism.root_causes {
            out.push_str(&format!(
                "MECHANISM {:<26} {:<28} bytes {}-{}\n",
                sanitize(&m.class),
                quoted(&m.term),
                m.span.start_byte,
                m.span.end_byte
            ));
        }
        for m in &mechanism.impacts {
            out.push_str(&format!(
                "IMPACT    {:<26} {:<28} bytes {}-{}\n",
                sanitize(&m.class),
                quoted(&m.term),
                m.span.start_byte,
                m.span.end_byte
            ));
        }
        for m in &mechanism.assets {
            out.push_str(&format!(
                "ASSET     {:<26} {:<28} bytes {}-{}\n",
                sanitize(&m.class),
                quoted(&m.term),
                m.span.start_byte,
                m.span.end_byte
            ));
        }
        if let Some(reason) = &mechanism.abstain_reason {
            out.push_str(&format!("ABSTAIN   {}\n", sanitize(reason)));
        }
    }
    sanitize(&out)
}

#[cfg(test)]
mod tests;
