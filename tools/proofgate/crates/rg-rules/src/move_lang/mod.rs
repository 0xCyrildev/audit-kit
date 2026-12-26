pub mod rules;

pub use rg_frontend_move::parse_source;
pub use rg_ir::move_lang::{Call, File, TestFn};
pub use rules::check_test;
