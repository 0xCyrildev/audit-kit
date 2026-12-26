#![forbid(unsafe_code)]

pub mod card;
pub mod json;
pub mod markdown;
pub mod sarif;
// Public so the golden test can hash captured stdout with the same SHA-256 the
// evidence card already uses, without adding a hashing dependency.
pub mod sha256;
pub mod text;

// The paths the renderers used before the workspace split. `engine` is the
// report module, which moved below the binary with the renderers that consume
// it.
pub use rg_ir::finding;
pub use rg_model::report as engine;
pub use rg_model::{claims, project};
pub use rg_rules::rules;

pub const TOOL: &str = "realism-gate";
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
pub const REPOSITORY: &str = "https://github.com/KhomDev/realism-gate";

pub fn sanitize(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for c in text.chars() {
        let whitespace = matches!(c, '\n' | '\r' | '\t' | '\u{2028}' | '\u{2029}');
        let bidi = matches!(
            c,
            '\u{061C}' | '\u{200E}' | '\u{200F}' | '\u{202A}'..='\u{202E}' | '\u{2066}'..='\u{2069}'
        );
        if whitespace {
            out.push(' ');
        } else if !c.is_control() && !bidi {
            out.push(c);
        }
    }
    out
}

pub fn rule_url(id: &str) -> String {
    format!("{REPOSITORY}/blob/main/docs/rules/{id}.md")
}
