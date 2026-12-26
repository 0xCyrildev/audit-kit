use realism_gate::claims::Claims;
use realism_gate::declaration::Declaration;

fn text(data: &[u8]) -> String {
    String::from_utf8_lossy(data).into_owned()
}

pub fn solidity(data: &[u8]) {
    let _ = realism_gate::parse::parse_source("fuzz.t.sol", &text(data));
}

pub fn rust(data: &[u8]) {
    let _ = realism_gate::solana::parse_rust::parse_source("fuzz.rs", &text(data));
}

pub fn typescript(data: &[u8]) {
    let _ = realism_gate::solana::parse_ts::parse_source("fuzz.ts", &text(data));
}

pub fn move_lang(data: &[u8]) {
    let _ = realism_gate::move_lang::parse_source(&text(data));
}

pub fn claims(data: &[u8]) {
    let t = text(data);
    let _ = Claims::parse(&t);
    if let Some(block) = realism_gate::claims::front_matter(&t) {
        let _ = Claims::parse(block);
    }
    let _ = realism_gate::claims::extract::inferred(&t);
}

pub fn declaration(data: &[u8]) {
    let _ = Declaration::parse(&text(data));
}

pub type Target = fn(&[u8]);

pub const TARGETS: &[(&str, Target)] = &[
    ("solidity", solidity),
    ("rust", rust),
    ("typescript", typescript),
    ("move", move_lang),
    ("claims", claims),
    ("declaration", declaration),
];
