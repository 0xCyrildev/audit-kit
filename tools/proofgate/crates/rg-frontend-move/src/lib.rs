#![forbid(unsafe_code)]

pub mod parse;

pub use parse::parse_source;
pub use rg_ir::ir;
pub use rg_ir::move_lang::{Call, File, TestFn};
