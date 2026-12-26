#![forbid(unsafe_code)]

pub mod anchors;
pub mod candidates;
pub mod check;
pub mod cli;
pub mod dossier;
pub mod error;
pub mod fetch;
pub mod gates;
pub mod init;
pub mod ledger;
#[path = "match/mod.rs"]
pub mod matching;
pub mod mcp;
pub mod model;
pub mod rejections;
pub mod render;
pub mod taxonomy;
pub mod vocab;

pub const TOOL: &str = "priorart";
