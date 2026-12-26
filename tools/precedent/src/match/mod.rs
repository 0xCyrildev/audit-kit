use crate::model::Item;
use regex::Regex;
use std::collections::BTreeSet;
use std::sync::LazyLock;

pub const MIN_SHARED_IDENTIFIERS: usize = 2;

pub const DEFAULT_TOP_K: usize = 5;

pub const MAX_TOP_K: usize = 50;

pub const GENERIC_DF_PERCENT: usize = 20;

const STOP_IDENTS: &[&str] = &[
    "function",
    "mapping",
    "address",
    "uint256",
    "uint128",
    "uint64",
    "bytes32",
    "string",
    "memory",
    "calldata",
    "external",
    "internal",
    "public",
    "private",
    "view",
    "pure",
    "returns",
    "return",
    "require",
    "assert",
    "revert",
    "import",
    "pragma",
    "contract",
    "struct",
    "event",
    "error",
    "modifier",
    "constructor",
    "receive",
    "fallback",
    "override",
    "virtual",
    "constant",
    "immutable",
    "storage",
    "call",
    "staticcall",
    "delegatecall",
    "msg",
    "sender",
    "value",
    "this",
    "super",
    "true",
    "false",
    "none",
    "self",
    "uint",
    "int",
    "bytes",
    "bool",
    "from",
    "into",
    "data",
    "result",
    "amount",
    "owner",
    "user",
    "admin",
    "token",
    "vault",
    "pool",
    "state",
    "total",
    "current",
    "index",
    "fun",
    "mut",
    "let",
    "const",
    "type",
    "impl",
    "trait",
    "enum",
    "module",
    "move",
    "script",
    "test",
    "tests",
    "src",
    "lib",
];

// The inline-code delimiter is written as \x60 so this source file contains no
// raw backtick that a shell or an editor wrapper could mangle.
static PATH_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"(?i)\b(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_\-][A-Za-z0-9_.\-]*\.(?:sol|move|rs|cairo|vy|go|ts|js|md|txt)\b",
    )
    .expect("path")
});
static QUAL_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"\b[A-Za-z_][A-Za-z0-9_]*::[A-Za-z_][A-Za-z0-9_]*\b").expect("qual")
});
static SNAKE_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b").expect("snake"));
static CAMEL_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+\b").expect("camel"));
static TICK_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\x60([^\x60]{1,80})\x60").expect("tick"));
static CALL_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\b([A-Za-z_][A-Za-z0-9_]{4,})\s*\(").expect("call"));
static URL_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"(?i)\b[a-z][a-z0-9+.-]*://\S+").expect("url"));
static FILE_PATH_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?:[A-Za-z0-9_.\-]+/)*[A-Za-z0-9_\-][A-Za-z0-9_.\-]*\.[A-Za-z]{2,5}\b")
        .expect("file path")
});
static SEVERITY_LINE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"(?im)^\s*(?:#{1,6}\s*)?(?:[-*]\s+)?(?:\*\*|__)?\s*severity\s*(?:\*\*|__)?\s*[:\-\u{2013}|]\s*(?:\*\*|__)?\s*(critical|high|medium|low|informational|info)\b",
    )
    .expect("severity line")
});
static SEVERITY_ROW: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"(?i)\|\s*severity\s*\|\s*(?:\*\*)?\s*(critical|high|medium|low|informational|info)\b",
    )
    .expect("severity row")
});

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Severity {
    Informational,
    Low,
    Medium,
    High,
    Critical,
}

impl Severity {
    pub fn parse(s: &str) -> Option<Self> {
        match s.trim().to_lowercase().as_str() {
            "critical" | "crit" => Some(Severity::Critical),
            "high" => Some(Severity::High),
            "medium" | "med" => Some(Severity::Medium),
            "low" => Some(Severity::Low),
            "informational" | "info" | "none" => Some(Severity::Informational),
            _ => None,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Severity::Critical => "critical",
            Severity::High => "high",
            Severity::Medium => "medium",
            Severity::Low => "low",
            Severity::Informational => "informational",
        }
    }

    pub fn display(self) -> &'static str {
        match self {
            Severity::Critical => "Critical",
            Severity::High => "High",
            Severity::Medium => "Medium",
            Severity::Low => "Low",
            Severity::Informational => "Informational",
        }
    }
}

pub fn claimed_severity(text: &str) -> Option<Severity> {
    SEVERITY_LINE
        .captures(text)
        .or_else(|| SEVERITY_ROW.captures(text))
        .and_then(|c| Severity::parse(&c[1]))
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Profile {
    pub symbols: BTreeSet<String>,
    pub paths: BTreeSet<String>,
    display: std::collections::BTreeMap<String, String>,
}

struct Ident {
    key: String,
    original: String,
    path: bool,
}

impl Profile {
    pub fn from_text(text: &str) -> Self {
        let mut profile = Self::default();
        for raw in candidates(text) {
            if let Some(ident) = classify_ident(&raw) {
                profile.insert(ident);
            }
        }
        profile
    }

    pub fn from_parts(identifiers: &[String]) -> Self {
        let mut profile = Self::default();
        for id in identifiers {
            if let Some(ident) = classify_ident(id) {
                profile.insert(ident);
            }
        }
        profile
    }

    fn insert(&mut self, ident: Ident) {
        self.display
            .entry(ident.key.clone())
            .or_insert(ident.original);
        if ident.path {
            self.paths.insert(ident.key);
        } else {
            self.symbols.insert(ident.key);
        }
    }

    pub fn all_identifiers(&self) -> Vec<String> {
        let render = |set: &BTreeSet<String>| -> Vec<String> {
            set.iter()
                .map(|key| {
                    self.display
                        .get(key)
                        .cloned()
                        .unwrap_or_else(|| key.clone())
                })
                .collect()
        };
        let mut out = render(&self.symbols);
        out.extend(render(&self.paths));
        out
    }
}

fn is_path_ident(id: &str) -> bool {
    if id.contains('/') {
        return true;
    }
    const SOURCE_EXTS: [&str; 7] = ["sol", "move", "rs", "cairo", "vy", "go", "ts"];
    id.rsplit('.')
        .next()
        .is_some_and(|ext| id.contains('.') && SOURCE_EXTS.contains(&ext))
}

fn classify_ident(raw: &str) -> Option<Ident> {
    let t = raw
        .trim()
        .trim_matches(|c: char| c == '\u{60}' || c == '(' || c == ')' || c == ',');
    if t.is_empty() || t.chars().count() < 5 {
        return None;
    }
    let key = t.replace('\\', "/").to_lowercase();
    if STOP_IDENTS.contains(&key.as_str()) {
        return None;
    }
    let path = is_path_ident(&key);
    let strong = path
        || key.contains('_')
        || (t.chars().any(|c| c.is_uppercase()) && t.chars().any(|c| c.is_lowercase()))
        || key.chars().count() >= 14;
    strong.then(|| Ident {
        key,
        original: t.to_string(),
        path,
    })
}

fn candidates(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    for m in TICK_RE.find_iter(text) {
        let inner = m.as_str().trim_matches('\u{60}');
        for part in inner.split(|c: char| c.is_whitespace() || c == ',' || c == '(' || c == ')') {
            if !part.is_empty() {
                out.push(part.to_string());
            }
        }
    }
    for m in PATH_RE.find_iter(text) {
        out.push(m.as_str().to_string());
        if let Some(stem) = m.as_str().rsplit(['/', '\\']).next() {
            out.push(stem.to_string());
        }
    }
    for m in QUAL_RE.find_iter(text) {
        out.push(m.as_str().to_string());
    }
    for m in SNAKE_RE.find_iter(text) {
        out.push(m.as_str().to_string());
    }
    for m in CAMEL_RE.find_iter(text) {
        out.push(m.as_str().to_string());
    }
    for m in CALL_RE.captures_iter(text) {
        if let Some(g) = m.get(1) {
            out.push(g.as_str().to_string());
        }
    }
    out
}

pub fn collapse(s: &str) -> String {
    let one = s.split_whitespace().collect::<Vec<_>>().join(" ");
    let mut out: String = one.chars().take(220).collect();
    if one.chars().count() > 220 {
        out.push('\u{2026}');
    }
    out
}

pub const MAX_QUOTE_CHARS: usize = 320;

const NEGATION_CUES: [&str; 28] = [
    "no",
    "not",
    "never",
    "without",
    "cannot",
    "nor",
    "neither",
    "none",
    "zero",
    "non",
    "isn",
    "aren",
    "wasn",
    "weren",
    "doesn",
    "didn",
    "isn't",
    "aren't",
    "wasn't",
    "weren't",
    "doesn't",
    "didn't",
    "can't",
    "won't",
    "don't",
    "couldn't",
    "shouldn't",
    "wouldn't",
];

const POST_NEGATION_CUES: [&str; 21] = [
    "not", "never", "without", "cannot", "isn", "aren", "wasn", "weren", "doesn", "didn", "isn't",
    "aren't", "wasn't", "weren't", "doesn't", "didn't", "can't", "won't", "don't", "couldn't",
    "wouldn't",
];

fn after_window(low: &str, end: usize) -> &str {
    let mut right = end;
    for (i, c) in low[end..].char_indices() {
        if i > 16 || is_clause_break(c) {
            break;
        }
        right = end + i;
    }
    &low[end..right]
}

fn tokens(window: &str) -> impl Iterator<Item = String> + '_ {
    window
        .split(|c: char| !c.is_alphanumeric() && c != '\'')
        .map(|token| token.to_lowercase())
}

fn is_clause_break(c: char) -> bool {
    matches!(c, '.' | ';' | ',' | ':' | '!' | '?')
}

fn tokens_with_pos(window: &str) -> Vec<(String, usize)> {
    let mut out = Vec::new();
    let mut start: Option<usize> = None;
    for (i, c) in window.char_indices() {
        if c.is_alphanumeric() || c == '\'' {
            start.get_or_insert(i);
        } else if let Some(s) = start.take() {
            out.push((window[s..i].to_lowercase(), s));
        }
    }
    if let Some(s) = start {
        out.push((window[s..].to_lowercase(), s));
    }
    out
}

fn clause_negates(low: &str, start: usize) -> bool {
    let mut left = 0usize;
    for (i, c) in low[..start].char_indices().rev() {
        if is_clause_break(c) {
            left = i + c.len_utf8();
            break;
        }
    }
    let clause = &low[left..start];
    let toks = tokens_with_pos(clause);
    let visible_from = start.saturating_sub(24);
    let mut i = 0usize;
    while i < toks.len() {
        let (token, at) = &toks[i];
        if NEGATION_CUES.contains(&token.as_str()) {
            let paired_without =
                token == "without" && i > 0 && NEGATION_CUES.contains(&toks[i - 1].0.as_str())
                    || toks
                        .get(i + 1)
                        .is_some_and(|next| token != "without" && next.0 == "without");
            if !paired_without && left + at >= visible_from {
                return true;
            }
        }
        i += 1;
    }
    false
}

pub fn negated_near(low: &str, start: usize, end: usize) -> bool {
    if start > low.len()
        || end > low.len()
        || !low.is_char_boundary(start)
        || !low.is_char_boundary(end)
    {
        return false;
    }
    if clause_negates(low, start) {
        return true;
    }
    let after = after_window(low, end);
    tokens(after).any(|token| POST_NEGATION_CUES.contains(&token.as_str()))
}

pub fn contains_unnegated(haystack_low: &str, needle_low: &str) -> bool {
    if needle_low.is_empty() {
        return false;
    }
    let mut from = 0usize;
    while let Some(rel) = haystack_low[from..].find(needle_low) {
        let start = from + rel;
        let end = start + needle_low.len();
        if !negated_near(haystack_low, start, end) {
            return true;
        }
        from = start + needle_low.len();
        if from >= haystack_low.len() {
            break;
        }
    }
    false
}

pub fn find_unnegated(re: &Regex, text: &str) -> Option<String> {
    let low = text.to_lowercase();
    // Match against the lowercased text so the offsets used for the negation
    // window are always on its char boundaries.
    for m in re.find_iter(&low) {
        if !negated_near(&low, m.start(), m.end()) {
            return Some(m.as_str().to_string());
        }
    }
    None
}

pub fn evidence_quote(text: &str) -> String {
    let profile = Profile::from_text(text);
    let flat = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let sentences = sentences(&flat);
    let (candidate, anchor) = sentences
        .iter()
        .find_map(|s| {
            let low = s.to_lowercase();
            profile.symbols.iter().find_map(|id| {
                low.find(id.as_str()).map(|byte| {
                    // `anchor` is used as a character index below, so convert
                    // the byte offset; with non-ASCII text they differ.
                    (*s, Some(low[..byte].chars().count()))
                })
            })
        })
        .or_else(|| {
            sentences
                .iter()
                .find(|s| s.chars().count() >= 20)
                .map(|s| (*s, None))
        })
        .unwrap_or((flat.as_str(), None));
    if candidate.chars().count() <= MAX_QUOTE_CHARS {
        return candidate.trim().to_string();
    }
    let chars: Vec<char> = candidate.chars().collect();
    let anchor = anchor.unwrap_or(0).min(chars.len());
    let mut from = anchor.saturating_sub(120);
    // Move to a word boundary, but only a little: a long run with no
    // whitespace (a base64 blob, a repeated character) must not drag the
    // window back to the start of the sentence and blow the quote limit.
    let from_floor = from.saturating_sub(20);
    while from > from_floor && !chars[from - 1].is_whitespace() {
        from -= 1;
    }
    let mut to = (anchor + 200).min(chars.len());
    let to_ceiling = (to + 18).min(chars.len());
    while to < to_ceiling && !chars[to].is_whitespace() {
        to += 1;
    }
    let mut out = String::new();
    if from > 0 {
        out.push('\u{2026}');
    }
    out.extend(&chars[from..to]);
    if to < chars.len() {
        out.push('\u{2026}');
    }
    out
}

fn sentences(text: &str) -> Vec<&str> {
    let mut out = Vec::new();
    let bytes = text.as_bytes();
    let mut start = 0usize;
    let mut i = 0usize;
    while i < bytes.len() {
        if matches!(bytes[i], b'.' | b'!' | b'?') {
            let next_is_break = i + 1 >= bytes.len() || bytes[i + 1].is_ascii_whitespace();
            if next_is_break {
                let piece = text[start..=i].trim();
                if !piece.is_empty() {
                    out.push(piece);
                }
                start = i + 1;
            }
        }
        i += 1;
    }
    let tail = text[start.min(text.len())..].trim();
    if !tail.is_empty() {
        out.push(tail);
    }
    out
}

pub fn extract_paths(text: &str) -> Vec<String> {
    let no_urls = URL_RE.replace_all(text, " ");
    let mut out: Vec<String> = Vec::new();
    for m in FILE_PATH_RE.find_iter(&no_urls) {
        let p = m.as_str().trim_start_matches("./").replace('\\', "/");
        if !p.contains('/') {
            let ext = p.rsplit('.').next().unwrap_or("");
            if !matches!(ext, "sol" | "move" | "rs" | "cairo" | "vy" | "go") {
                continue;
            }
        }
        if !out.contains(&p) {
            out.push(p);
        }
    }
    out
}

fn glob_match(pattern: &str, path: &str) -> bool {
    let mut re = String::from("^");
    let chars: Vec<char> = pattern.chars().collect();
    let mut i = 0usize;
    while i < chars.len() {
        match chars[i] {
            '*' if chars.get(i + 1) == Some(&'*') => {
                // `**/` is zero or more whole directories: `src/**/*.sol`
                // matches `src/Vault.sol` as well as `src/a/Vault.sol`.
                if chars.get(i + 2) == Some(&'/') {
                    re.push_str("(?:.*/)?");
                    i += 3;
                    continue;
                }
                re.push_str(".*");
                i += 2;
                continue;
            }
            '*' => re.push_str("[^/]*"),
            '?' => re.push_str("[^/]"),
            other => re.push_str(&regex::escape(&other.to_string())),
        }
        i += 1;
    }
    re.push('$');
    Regex::new(&re).is_ok_and(|r| r.is_match(path))
}

pub fn in_scope(path: &str, entry: &str) -> bool {
    let p = path.trim_start_matches("./");
    let s = entry.trim().trim_start_matches("./").replace('\\', "/");
    if s.is_empty() {
        return false;
    }
    if s.contains('*') || s.contains('?') {
        return glob_match(&s, p) || glob_match(&format!("**/{s}"), p);
    }
    if s.ends_with('/') {
        return p.starts_with(&s) || p.contains(&format!("/{s}"));
    }
    p == s || p.ends_with(&format!("/{s}")) || s.ends_with(&format!("/{p}"))
}

pub fn mentions_word(text: &str, word: &str) -> bool {
    if word.chars().count() < 3 {
        return false;
    }
    Regex::new(&format!(r"(?i)\b{}\b", regex::escape(word))).is_ok_and(|r| r.is_match(text))
}

pub fn file_stem(entry: &str) -> Option<&str> {
    let name = entry.trim().rsplit(['/', '\\']).next()?;
    let stem = name.split('.').next()?;
    (stem.chars().count() >= 3 && !stem.contains('*')).then_some(stem)
}

#[derive(Debug, Clone)]
pub struct Ranked {
    pub index: usize,
    pub shared_identifiers: Vec<String>,
    pub shared_symbols: usize,
    pub specific_symbols: usize,
    pub shared_paths: usize,
    pub rarity: u64,
}

pub fn rank(items: &[Item], finding_text: &str, top_k: usize) -> Vec<Ranked> {
    let mine = Profile::from_text(finding_text);
    rank_with_profile(items, &mine, top_k)
}

pub fn rank_with_profile(items: &[Item], mine: &Profile, top_k: usize) -> Vec<Ranked> {
    if mine.symbols.len() < MIN_SHARED_IDENTIFIERS {
        return Vec::new();
    }
    let profiles: Vec<Profile> = items
        .iter()
        .map(|item| Profile::from_parts(&item.identifiers))
        .collect();
    // The share that decides whether a symbol is generic is measured over the
    // items that could be prior art for this finding: those sharing at least
    // one symbol with it. An item that shares nothing can never rank, and
    // letting it change the denominator would make the ranking depend on
    // unrelated files in the dossier.
    let relevant_total = profiles
        .iter()
        .filter(|theirs| !mine.symbols.is_disjoint(&theirs.symbols))
        .count();
    let mut df: std::collections::BTreeMap<String, usize> = std::collections::BTreeMap::new();
    for theirs in &profiles {
        for symbol in &theirs.symbols {
            *df.entry(symbol.clone()).or_insert(0) += 1;
        }
    }
    let is_specific = |id: &str| -> bool {
        let count = df.get(id).copied().unwrap_or(0);
        // A symbol named by at most two items is rare in absolute terms, which
        // keeps the rule usable on small dossiers (an audit plus its index).
        count <= 2 || count * 100 <= relevant_total * GENERIC_DF_PERCENT
    };
    let mut rows: Vec<Ranked> = Vec::new();
    for (index, theirs) in profiles.iter().enumerate() {
        let shared_symbols: Vec<String> = mine
            .symbols
            .intersection(&theirs.symbols)
            .cloned()
            .collect();
        if shared_symbols.len() < MIN_SHARED_IDENTIFIERS {
            continue;
        }
        let specific: Vec<&String> = shared_symbols.iter().filter(|id| is_specific(id)).collect();
        if specific.len() < MIN_SHARED_IDENTIFIERS {
            continue;
        }
        let rarity: u64 = specific
            .iter()
            .map(|id| (relevant_total + 1 - df.get(id.as_str()).copied().unwrap_or(0)) as u64)
            .sum();
        let shared_paths: Vec<String> = mine.paths.intersection(&theirs.paths).cloned().collect();
        let mut shared: Vec<String> = specific.iter().map(|s| (*s).clone()).collect();
        shared.extend(
            shared_symbols
                .iter()
                .filter(|id| !specific.contains(id))
                .cloned(),
        );
        shared.extend(shared_paths.iter().cloned());
        rows.push(Ranked {
            index,
            shared_symbols: shared_symbols.len(),
            specific_symbols: specific.len(),
            shared_paths: shared_paths.len(),
            shared_identifiers: shared,
            rarity,
        });
    }
    rows.sort_by(|a, b| {
        b.specific_symbols
            .cmp(&a.specific_symbols)
            .then_with(|| b.rarity.cmp(&a.rarity))
            .then_with(|| b.shared_symbols.cmp(&a.shared_symbols))
            .then_with(|| b.shared_paths.cmp(&a.shared_paths))
            // Fully tied rows are ordered by their own identifiers, not by the
            // dossier's document order, so two dossiers holding the same items
            // in a different order rank them the same way.
            .then_with(|| a.shared_identifiers.cmp(&b.shared_identifiers))
    });
    rows.truncate(top_k.max(1));
    rows
}

// ------------------------------------------------------- mechanism lexicon

pub fn mechanism_of(text: &str) -> Option<&'static str> {
    let low = text.to_lowercase();
    const TABLE: [(&str, &[&str]); 30] = [
        ("callback_reentrancy_window", &["reentran"]),
        (
            "oracle_bounds_or_staleness",
            &["oracle", "price feed", "stale price"],
        ),
        (
            "slippage_protection_missing",
            &["slippage", "min amount out", "minimum amount out"],
        ),
        ("rounding_direction", &["rounding", "round down", "truncat"]),
        (
            "liveness_block",
            &[
                "freeze",
                "frozen",
                "locked forever",
                "permanently locked",
                "liveness",
                "denial of service",
                "grief",
                "halt",
            ],
        ),
        (
            "panic_without_persisted_impact",
            &["panic", "aborts", "assertion failure"],
        ),
        ("replay_scope", &["replay", "nonce reuse"]),
        (
            "signature_context_binding",
            &["signature", "domain separator", "eip-712", "eip712"],
        ),
        (
            "privileged_path_bypass",
            &["privileged", "onlyowner", "capability", "admin role"],
        ),
        (
            "token_classification_assumption",
            &[
                "fee-on-transfer",
                "fee on transfer",
                "rebasing",
                "non-standard token",
            ],
        ),
        (
            "reward_dilution",
            &["dilution", "share price", "inflation attack", "reward per"],
        ),
        ("stale_cached_value", &["cached", "stale value"]),
        (
            "missing_zero_check",
            &["zero address", "zero amount", "zero-value"],
        ),
        (
            "unused_state_flag",
            &["unused flag", "flag is never", "state flag"],
        ),
        (
            "parameter_bound_missing",
            &["parameter", "missing bound", "no upper bound", "unbounded"],
        ),
        (
            "approval_or_allowance_overwrite",
            &["approval", "allowance", "permit"],
        ),
        (
            "missing_consent_or_authorisation",
            &[
                "authorization",
                "authorisation",
                "access control",
                "missing check",
            ],
        ),
        (
            "secret_material_exposure",
            &["secret", "private key", "mnemonic"],
        ),
        (
            "config_dependent",
            &["configuration", "config", "governance parameter"],
        ),
        (
            "accounting_order_of_operations",
            &["accounting", "ledger", "balance update", "bookkeeping"],
        ),
        (
            "incorrect_formula_or_constant",
            &["formula", "incorrect constant", "off-by-one", "off by one"],
        ),
        (
            "missing_input_validation",
            &["input validation", "unvalidated"],
        ),
        (
            "boundary_condition_off_by_one",
            &["boundary", "off-by-one", "off by one", "exactly equal"],
        ),
        ("key_binding_missing", &["key binding", "wrong key"]),
        (
            "cross_boundary_message_ordering",
            &["message ordering", "cross-chain message"],
        ),
        (
            "no_op_state_transition",
            &["no-op", "no op", "noop", "idempotent"],
        ),
        (
            "role_asymmetry",
            &["role asymmetry", "asymmetric role", "guardian"],
        ),
        (
            "accounting_bias_direction",
            &["accounting bias", "in one direction"],
        ),
        (
            "fee_base_or_ordering",
            &["fee base", "fee taken", "fee applied"],
        ),
        (
            "self_harm_precondition",
            &["self-harm", "self harm", "self-inflicted"],
        ),
    ];
    for (class, needles) in TABLE {
        if needles.iter().any(|n| contains_unnegated(&low, n)) {
            return Some(class);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::Item;

    fn item(id: &str, text: &str) -> Item {
        let profile = Profile::from_text(text);
        Item {
            id: id.to_string(),
            source_id: "src-0001".into(),
            kind: "audit-finding".into(),
            title: None,
            section: None,
            page: 1,
            quote: evidence_quote(text),
            identifiers: profile.all_identifiers(),
            mechanism_class: mechanism_of(text).map(str::to_string),
            clause_class: None,
            text: text.to_string(),
        }
    }

    #[test]
    fn shared_function_names_rank_and_plain_words_do_not() {
        let prior = item(
            "item-0001",
            "The settle_rebate helper rounds the rebate down twice, so a small rebate is paid as zero. claim_rebate then reports success.",
        );
        let draft = "The same defect: settle_rebate in the fee desk pays a small rebate as zero, and claim_rebate still succeeds.";
        let hits = rank(&[prior], draft, 5);
        assert_eq!(hits.len(), 1, "expected an identifier hit");
        assert!(hits[0]
            .shared_identifiers
            .iter()
            .any(|s| s.contains("settle_rebate")));

        let prose_a = "The attacker can withdraw funds from the vault and the user loses money because the protocol does not check the cached total before it updates the share price for the next depositor in the same block.";
        let prose_b = item("item-0002", "The user loses money because an attacker can withdraw funds from the vault when the protocol does not check the cached total before the share price updates for the next depositor.");
        assert!(
            rank(&[prose_b], prose_a, 5).is_empty(),
            "plain word overlap must not rank"
        );
    }

    #[test]
    fn identifiers_shared_by_most_items_are_generic() {
        // Ten items in one repository all name the same two contracts; a
        // finding that shares only those must not match any of them.
        let mut items: Vec<Item> = Vec::new();
        for i in 0..10 {
            items.push(item(
                &format!("item-{:04}", i + 1),
                "The LoanBook contract calls SwapDesk on every route.",
            ));
        }
        items.push(item(
            "item-0011",
            "A rare path: FeeAccountingMismatch fires inside FeeLedger.",
        ));
        let hits = rank(&items, "LoanBook and SwapDesk appear here", 5);
        assert!(
            hits.is_empty(),
            "symbols shared by most items are generic: {hits:?}"
        );
        let hits = rank(
            &items,
            "FeeAccountingMismatch and FeeLedger both appear here",
            5,
        );
        assert_eq!(hits.len(), 1, "{hits:?}");
        assert_eq!(hits[0].index, 10);
    }

    #[test]
    fn tied_rows_are_ordered_by_identifiers_not_document_order() {
        let text = "The alpha_beta and gamma_delta calls.";
        let mut items = vec![item("item-0001", text), item("item-0002", text)];
        for i in 0..8 {
            items.push(item(
                &format!("noise-{i}"),
                &format!("Unrelated text {i} with noise_symbol_{i}."),
            ));
        }
        let a = rank(&items, text, 5);
        let mut reversed = vec![items[1].clone(), items[0].clone()];
        reversed.extend(items[2..].iter().cloned());
        let b = rank(&reversed, text, 5);
        assert_eq!(a.len(), 2);
        assert_eq!(b.len(), 2);
        assert_eq!(
            a[0].shared_identifiers.join(","),
            b[0].shared_identifiers.join(","),
            "identical rows must rank by identity, not by position"
        );
    }

    #[test]
    fn a_path_alone_does_not_meet_the_threshold() {
        let prior = item(
            "item-0001",
            "The bug is in src/Vault.sol: distributeFees loses the refund.",
        );
        let draft = "src/Vault.sol is where the settle path lives.";
        assert!(
            rank(&[prior], draft, 5).is_empty(),
            "a shared path alone must not rank: paths are shared by every finding in a repo"
        );
    }

    #[test]
    fn one_shared_identifier_is_below_the_threshold() {
        let prior = item("item-0001", "The distributeFees call reverts.");
        let draft = "Only distributeFees is mentioned once, with settleFees.";
        assert!(rank(&[prior], draft, 5).is_empty());
    }

    #[test]
    fn the_top_k_caps_the_result() {
        let p = "The alpha_beta and gamma_delta calls.";
        let mut items: Vec<Item> = Vec::new();
        for i in 0..8 {
            items.push(item(
                &format!("item-{:04}", i + 1),
                &format!("Noise item {i} names noise_symbol_{i} only."),
            ));
        }
        items.push(item("item-0009", p));
        items.push(item("item-0010", p));
        let hits = rank(&items, p, 5);
        assert_eq!(hits.len(), 2, "{hits:?}");
        let capped = rank(&items, p, 1);
        assert_eq!(capped.len(), 1);
    }

    #[test]
    fn severity_comes_from_a_labelled_line_only() {
        assert_eq!(claimed_severity("Severity: High"), Some(Severity::High));
        assert_eq!(
            claimed_severity("| Severity | Medium |"),
            Some(Severity::Medium)
        );
        assert_eq!(claimed_severity("This is a high severity bug"), None);
        assert_eq!(Severity::High.label(), "high");
    }

    #[test]
    fn scope_matching_handles_globs_directories_and_bare_names() {
        assert!(in_scope("src/Vault.sol", "src/*.sol"));
        assert!(in_scope("a/b/src/Vault.sol", "src/"));
        assert!(in_scope("src/Vault.sol", "**/Vault.sol"));
        assert!(in_scope("Vault.sol", "src/Vault.sol"));
        assert!(!in_scope("test/Vault.t.sol", "src/"));
    }

    #[test]
    fn path_extraction_skips_urls() {
        let paths = extract_paths("see https://example.com/src/Vault.sol and src/Vault.sol:44");
        assert!(paths.iter().any(|p| p == "src/Vault.sol"));
        assert!(!paths.iter().any(|p| p.contains("example.com")));
    }

    #[test]
    fn mechanism_is_a_hint_and_unknown_is_none() {
        assert_eq!(
            mechanism_of("the oracle price is stale"),
            Some("oracle_bounds_or_staleness")
        );
        assert_eq!(mechanism_of("no oracle or price movement is needed"), None);
        assert_eq!(mechanism_of("nothing in the table"), None);
    }

    #[test]
    fn quotes_are_whole_sentences_and_never_cut_inside_an_identifier() {
        let text = "The consistency check in FeeLedger.distributeFees reverts with FeeAccountingMismatch when the fee index rounds up past the collected balance.";
        let quote = evidence_quote(text);
        assert!(quote.ends_with("collected balance."), "{quote}");
        assert!(quote.contains("FeeLedger.distributeFees"), "{quote}");
    }

    #[test]
    fn a_very_long_sentence_is_windowed_at_a_word_boundary() {
        let long = format!(
            "{} FeeAccountingMismatch {}",
            "word ".repeat(90),
            "tail ".repeat(90)
        );
        let quote = evidence_quote(&long);
        assert!(
            quote.chars().count() <= MAX_QUOTE_CHARS + 40,
            "window drifted too far: {}",
            quote.chars().count()
        );
        assert!(quote.contains("FeeAccountingMismatch"), "{quote}");
        assert!(
            quote.starts_with('\u{2026}') && quote.ends_with('\u{2026}'),
            "{quote}"
        );
    }

    #[test]
    fn multi_byte_text_never_panics_in_the_negation_window() {
        // A curly apostrophe immediately after the match used to land inside a
        // multi-byte character and panic on a byte slice (bench-eval, 2026-11-13).
        let text = "The reserve isn\u{2019}t funded; the oracle price is stale but there\u{2019}s no pause, and the admin can\u{2019}t fix it. \u{4e2d}\u{6587} text after the match.";
        assert!(contains_unnegated(&text.to_lowercase(), "oracle"));
        assert!(contains_unnegated(&text.to_lowercase(), "stale"));
        // "reserve isn't funded" is a negated statement about the reserve.
        assert!(!contains_unnegated(&text.to_lowercase(), "reserve"));
        let oracle = Regex::new(r"(?i)\b(oracle|price feed)\b").unwrap();
        let hits = find_unnegated(&oracle, text);
        assert!(hits.is_some(), "oracle is unnegated here");
        // And the whole ranking path on such a text.
        let prior = item(
            "item-0001",
            "The oracle price is stale and reserveisn\u{2019}t funded.",
        );
        let _ = rank(&[prior], text, 5);
    }

    #[test]
    fn negation_awareness_is_local_to_the_clause() {
        let text = "Attacker is any user; no role, no privileged call. The vault has no pause function; the oracle price is stale.";
        assert!(!contains_unnegated(&text.to_lowercase(), "role"));
        assert!(contains_unnegated(&text.to_lowercase(), "oracle"));
        assert!(contains_unnegated(&text.to_lowercase(), "any user"));
        assert!(!contains_unnegated(&text.to_lowercase(), "privileged"));
    }

    #[test]
    fn ascii_apostrophe_contractions_are_negation_cues() {
        for text in [
            "The reserve isn't funded.",
            "The reserve doesn't exist.",
            "The reserve can't be reached.",
            "The reserve won't be funded.",
        ] {
            assert!(
                !contains_unnegated(&text.to_lowercase(), "reserve"),
                "{text}"
            );
        }
        assert!(contains_unnegated("The reserve is funded.", "reserve"));
    }

    #[test]
    fn not_without_is_a_requirement_not_a_denial() {
        let text = "The attacker is not without a privileged role in this design.";
        assert!(contains_unnegated(&text.to_lowercase(), "role"), "{text}");
        assert!(
            contains_unnegated(&text.to_lowercase(), "privileged"),
            "{text}"
        );
        let pair = "This is never without an admin call.";
        assert!(contains_unnegated(&pair.to_lowercase(), "admin"), "{pair}");
        // A plain "without" still denies.
        assert!(!contains_unnegated(
            "the attacker is without a privileged role",
            "role"
        ));
    }

    #[test]
    fn a_quote_window_uses_character_positions_not_byte_offsets() {
        // 300 non-ASCII characters put the byte offset far ahead of the
        // character offset; the window must still land on the identifier.
        let prefix = "\u{e9}".repeat(300);
        let long = format!("{prefix} FeeAccountingMismatch {}", "tail ".repeat(100));
        let quote = evidence_quote(&long);
        assert!(quote.contains("FeeAccountingMismatch"), "{}", &quote[..]);
        assert!(
            quote.chars().count() <= MAX_QUOTE_CHARS + 40,
            "window drifted: {} chars",
            quote.chars().count()
        );
    }

    #[test]
    fn a_double_star_matches_zero_or_more_directories() {
        assert!(in_scope("src/Vault.sol", "src/**/*.sol"));
        assert!(in_scope("src/a/Vault.sol", "src/**/*.sol"));
        assert!(in_scope("src/a/b/Vault.sol", "src/**/*.sol"));
        assert!(in_scope("src/Vault.t.sol", "src/**/*.t.sol"));
        assert!(!in_scope("test/Vault.sol", "src/**/*.sol"));
        assert!(!in_scope("src/a/Vault.txt", "src/**/*.sol"));
    }

    #[test]
    fn adding_an_item_that_shares_nothing_does_not_change_the_top_k() {
        let mut items = Vec::new();
        for i in 0..2 {
            items.push(item(
                &format!("item-{:04}", i + 1),
                "Pool0.call0 and Pool1.call0 are both used.",
            ));
        }
        for i in 0..8 {
            items.push(item(
                &format!("noise-{i}"),
                &format!("Filler{i}.call{i} is unrelated."),
            ));
        }
        let finding = "# Finding\n\n`Pool0.call0` and `Pool1.call0` both fail.\n";
        let before = rank(&items, finding, DEFAULT_TOP_K);
        for i in 0..4 {
            items.push(item(
                &format!("extra-{i}"),
                &format!("Unrelated{i}.run{i} appears here."),
            ));
        }
        let after = rank(&items, finding, DEFAULT_TOP_K);
        assert_eq!(
            before.iter().map(|r| r.index).collect::<Vec<_>>(),
            after.iter().map(|r| r.index).collect::<Vec<_>>()
        );
    }

    // ------------------------------------------------ exact quote windows
    //
    // The tests below pin the window arithmetic in evidence_quote exactly
    // (start, end and both ellipses), so an off-by-one or a dropped boundary
    // walk changes the output. They were added for the cargo-mutants
    // survivors listed in docs/test-quality.md.

    fn window(text: &str, from: usize, to: usize) -> String {
        let chars: Vec<char> = text.chars().collect();
        let mut out = String::new();
        if from > 0 {
            out.push('\u{2026}');
        }
        out.extend(&chars[from..to]);
        if to < chars.len() {
            out.push('\u{2026}');
        }
        out
    }

    #[test]
    fn a_long_sentence_window_walks_to_the_word_boundaries_on_both_sides() {
        // 40 eleven-char units "abcdefghij " put the identifier at char 440;
        // the suffix units " klmnopqrst" start at 461.
        let text = format!(
            "{}FeeAccountingMismatch{}",
            "abcdefghij ".repeat(40),
            " klmnopqrst".repeat(40)
        );
        // from = 440 - 120 = 320 lands one char into a word (chars[319] is
        // the 'a' that starts unit 29), so it walks back to 319.
        // to = 440 + 200 = 640 lands on the 'm' of a suffix unit and walks
        // forward to the next space at 461 + 17 * 11 = 648.
        let quote = evidence_quote(&text);
        assert_eq!(quote, window(&text, 319, 648));
        assert_eq!(quote.chars().count(), 331);
        assert!(
            quote.starts_with("\u{2026}abcdefghij abcdefghij"),
            "{quote}"
        );
        assert!(quote.ends_with("klmnopqrst\u{2026}"), "{quote}");
    }

    #[test]
    fn a_window_in_an_unbroken_run_stops_at_the_walk_limits() {
        // 400 x, space, identifier at 401..422, space, 400 y. No whitespace
        // near either edge, so the walks stop at their limits: back 20 chars
        // from 281 to 261, forward 18 chars from 601 to 619.
        let text = format!(
            "{} FeeAccountingMismatch {}",
            "x".repeat(400),
            "y".repeat(400)
        );
        let quote = evidence_quote(&text);
        assert_eq!(quote, window(&text, 261, 619));
        assert_eq!(quote.chars().count(), 360);
    }

    #[test]
    fn a_window_that_reaches_the_start_has_no_leading_ellipsis() {
        // The identifier is at char 5, so the window starts at 0 and the
        // quote starts with the text itself. 5 + 200 = 205 is the 'm' of the
        // unit starting at 26 + 16 * 11 = 202; the next space is at 213.
        let text = format!("Lead FeeAccountingMismatch{}", " klmnopqrst".repeat(40));
        let quote = evidence_quote(&text);
        assert_eq!(quote, window(&text, 0, 213));
        assert!(quote.starts_with("Lead FeeAccountingMismatch"), "{quote}");
        assert!(quote.ends_with('\u{2026}'), "{quote}");
    }

    #[test]
    fn a_window_that_reaches_the_end_has_no_trailing_ellipsis() {
        // 467 chars; the window end 640 is clamped to 467.
        let text = format!("{}FeeAccountingMismatch tail.", "abcdefghij ".repeat(40));
        let quote = evidence_quote(&text);
        assert_eq!(quote, window(&text, 319, 467));
        assert!(quote.ends_with("FeeAccountingMismatch tail."), "{quote}");
    }

    #[test]
    fn without_an_identifier_the_first_sentence_of_twenty_chars_is_quoted() {
        assert_eq!(
            evidence_quote("Short one. This sentence has no identifiers at all."),
            "This sentence has no identifiers at all."
        );
    }

    #[test]
    fn sentences_split_after_terminators_and_keep_dotted_identifiers() {
        assert_eq!(
            sentences("A b. C d! E f? G"),
            vec!["A b.", "C d!", "E f?", "G"]
        );
        assert_eq!(
            sentences("Call Vault.withdraw now. Then stop."),
            vec!["Call Vault.withdraw now.", "Then stop."]
        );
        assert_eq!(sentences("Ends here."), vec!["Ends here."]);
        assert!(sentences("   ").is_empty());
    }

    #[test]
    fn a_double_star_without_a_slash_matches_across_directories() {
        // `**` not followed by `/` is `.*`, and matching continues with the
        // character after it.
        assert!(glob_match("/**x", "/a/bx"));
        assert!(glob_match("ab/**x", "ab/c/dx"));
        assert!(!glob_match("ab/**x", "ab/cy"));
        // A single `*` stays inside one directory and does not swallow the
        // character after it.
        assert!(glob_match("src/*.sol", "src/Vault.sol"));
        assert!(!glob_match("src/*.sol", "src/a/Vault.sol"));
        assert!(!glob_match("src/*.sol", "src/Vault.rs"));
    }

    #[test]
    fn every_severity_alias_parses() {
        assert_eq!(Severity::parse("critical"), Some(Severity::Critical));
        assert_eq!(Severity::parse(" Crit "), Some(Severity::Critical));
        assert_eq!(
            Severity::parse("informational"),
            Some(Severity::Informational)
        );
        assert_eq!(Severity::parse("info"), Some(Severity::Informational));
        assert_eq!(Severity::parse("none"), Some(Severity::Informational));
        assert_eq!(Severity::parse("severe"), None);
    }

    #[test]
    fn identifier_strength_and_trimming() {
        let ticked = classify_ident("\u{60}fee_split\u{60}").expect("snake case is strong");
        assert_eq!(ticked.original, "fee_split");
        let wrapped = classify_ident("(fee_split),").expect("wrapped snake case is strong");
        assert_eq!(wrapped.original, "fee_split");
        // Four characters is below the floor even when strong; five is enough.
        assert!(classify_ident("ab_c").is_none());
        assert!(classify_ident("abc_d").is_some());
    }

    #[test]
    fn ticked_candidates_split_on_every_separator() {
        let found = candidates("\u{60}fee_split rate_cap,cap_floor(min_bound)\u{60}");
        for part in ["fee_split", "rate_cap", "cap_floor", "min_bound"] {
            assert!(
                found.iter().any(|c| c == part),
                "{part} missing from {found:?}"
            );
        }
        assert!(
            found.iter().all(|c| !c.contains(' ')
                && !c.contains(',')
                && !c.contains('(')
                && !c.contains(')')),
            "{found:?}"
        );
    }

    #[test]
    fn collapse_caps_at_exactly_220_characters() {
        let at_cap = "a".repeat(220);
        assert_eq!(collapse(&at_cap), at_cap);
        let over = "b".repeat(221);
        assert_eq!(collapse(&over), format!("{}\u{2026}", "b".repeat(220)));
        let far_over = "c".repeat(230);
        assert!(collapse(&far_over).ends_with('\u{2026}'));
    }

    #[test]
    fn after_window_stops_at_sixteen_characters_and_at_clause_breaks() {
        assert_eq!(
            after_window("abcdefghijklmnopqrstuvwxyz", 0),
            "abcdefghijklmnop"
        );
        // The window ends one character before the break (and before the end of
        // the text): pinned as shipped; see the P3 gate packet.
        assert_eq!(after_window("abcdef, not here", 0), "abcde");
    }

    #[test]
    fn a_match_at_the_very_end_can_still_be_negated() {
        let low = "the price is not stale";
        assert!(negated_near(low, low.len(), low.len()));
        assert!(!negated_near(low, low.len() + 1, low.len() + 1));
    }

    #[test]
    fn a_negated_first_match_does_not_hide_a_later_plain_one() {
        assert!(contains_unnegated("not stale, but stale", "stale"));
        assert!(!contains_unnegated("never stale", "stale"));
    }

    #[test]
    fn mentions_word_needs_three_characters_and_a_whole_word() {
        assert!(mentions_word("the abc thing", "abc"));
        assert!(!mentions_word("ab", "ab"));
        assert!(!mentions_word("hello there", "world"));
    }

    #[test]
    fn file_stem_refuses_short_and_wildcard_stems() {
        assert_eq!(file_stem("src/LoanBook.sol"), Some("LoanBook"));
        assert_eq!(file_stem("src/ab.sol"), None);
        assert_eq!(file_stem("src/Loan*.sol"), None);
    }

    #[test]
    fn a_symbol_in_three_of_twenty_relevant_items_is_still_specific() {
        // 3 * 100 <= 20 * GENERIC_DF_PERCENT (400): rare_three_sym is specific.
        let mut items = vec![item(
            "item-0001",
            "anchor_symbol and rare_three_sym and solo_one_sym appear.",
        )];
        for i in 1..3 {
            items.push(item(
                &format!("item-{:04}", i + 1),
                "anchor_symbol and rare_three_sym appear.",
            ));
        }
        for i in 3..20 {
            items.push(item(
                &format!("item-{:04}", i + 1),
                "anchor_symbol appears alone.",
            ));
        }
        let hits = rank(&items, "anchor_symbol, rare_three_sym, solo_one_sym", 5);
        assert_eq!(hits.len(), 1, "{hits:?}");
        assert_eq!(hits[0].index, 0);
        assert_eq!(hits[0].specific_symbols, 2, "{hits:?}");
    }

    #[test]
    fn a_leading_without_does_not_look_before_the_clause() {
        assert!(!contains_unnegated("without stale", "stale"));
        assert!(contains_unnegated("stale. without", "stale"));
    }

    #[test]
    fn a_clause_break_at_the_first_byte_is_stepped_over() {
        assert!(clause_negates(".not ", 5));
        assert!(!clause_negates("not. ", 5));
    }

    #[test]
    fn a_position_inside_a_character_is_not_negated() {
        // Byte 1 is inside the two-byte character; byte 2 is its end.
        assert!(!negated_near("\u{e9}", 1, 2));
        assert!(!negated_near("\u{e9}", 0, 1));
        assert!(!negated_near("ab", 3, 3));
    }
}
