#![forbid(unsafe_code)]

pub mod bind;
pub mod changed;
pub mod cite;
pub mod cli;
pub mod config;
pub mod declaration;
pub mod engine;
mod git;
pub mod mcp;
pub mod mutate;
pub mod suppress;

pub use rg_exec as verify_fix;
pub use rg_frontend_sol::parse;
pub use rg_ir::finding::{Finding, Severity};
pub use rg_ir::{finding, ir};
pub use rg_model::project::Project;
pub use rg_model::{claims, identity, project, trace};
pub use rg_render as render;
pub use rg_rules::move_lang;
pub use rg_rules::rules;
pub use rg_rules::solana;

pub use engine::{Options, Report, analyze};
