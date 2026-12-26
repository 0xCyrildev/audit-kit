use oxc_allocator::Allocator;
use oxc_ast::ast::*;
use oxc_parser::Parser;
use oxc_span::{GetSpan, SourceType, Span};
use rg_ir::ir::{Expr, ExprKind, Lit, Pos, Stmt, StmtKind, Unit};
use rg_ir::solana::ir::{Dialect, File, Function, Prior};
use std::borrow::Cow;
use std::collections::{BTreeMap, BTreeSet};

const MARKERS: &[&str] = &["@solana/", "anchor", "bankrun", "litesvm"];

fn is_solana_package(source: &str) -> bool {
    source.starts_with("@solana/")
        || [
            "@coral-xyz/anchor",
            "@project-serum/anchor",
            "solana-bankrun",
            "anchor-bankrun",
            "litesvm",
            "anchor-litesvm",
        ]
        .iter()
        .any(|p| source == *p || source.strip_prefix(p).is_some_and(|r| r.starts_with('/')))
}

fn is_bankrun(source: &str) -> bool {
    matches!(source, "solana-bankrun" | "anchor-bankrun")
}

const SOLANA_SHAPES: &[&str] = &[
    "program.methods",
    "program.account.",
    "program.programId",
    "LAMPORTS_PER_SOL",
    "SystemProgram",
    "Keypair.generate",
    "PublicKey",
    "findProgramAddress",
    "sendAndConfirmTransaction",
    "TransactionInstruction",
    "banksClient",
];

const FOREIGN_PACKAGES: &[&str] = &[
    "hardhat",
    "ethers",
    "viem",
    "web3",
    "wagmi",
    "@nomicfoundation",
    "@nomiclabs",
    "@openzeppelin",
    "@ethersproject",
    "@aptos-labs",
    "@mysten",
    "near-api-js",
    "@near-js",
    "near-workspaces",
    "starknet",
    "@polkadot",
    "@cosmjs",
    "@ton",
];

fn is_foreign_package(source: &str) -> bool {
    FOREIGN_PACKAGES
        .iter()
        .any(|p| source == *p || source.strip_prefix(p).is_some_and(|r| r.starts_with('/')))
}

fn module_sources<'b>(body: &'b [Statement<'_>]) -> Vec<&'b str> {
    let mut out = Vec::new();
    for s in body {
        match s {
            Statement::ImportDeclaration(d) => out.push(d.source.value.as_str()),
            Statement::VariableDeclaration(d) => out.extend(
                d.declarations
                    .iter()
                    .filter_map(|decl| decl.init.as_ref().and_then(required_module)),
            ),
            _ => {}
        }
    }
    out
}

fn reads_as_solana_test(lower: &Lower<'_>, body: &[Statement<'_>], text: &str) -> bool {
    let sources = module_sources(body);
    if sources.iter().any(|s| is_foreign_package(s)) {
        return false;
    }
    if !SOLANA_SHAPES.iter().any(|m| text.contains(m)) {
        return false;
    }
    // A file with no import at all cannot run as a module: it is a fragment.
    // Its top-level statements are read as one test, as a script's are.
    if sources.is_empty() {
        return true;
    }
    body.iter().any(|s| match s {
        Statement::ExpressionStatement(e) => match e.expression.without_parentheses() {
            Expression::CallExpression(call) => {
                matches!(lower.mocha_call(call), Some(Mocha::Test | Mocha::Describe))
            }
            _ => false,
        },
        _ => false,
    })
}

fn looks_like_rust(text: &str) -> bool {
    const OPENERS: &[&str] = &[
        "#[test]",
        "#[tokio::test",
        "#[cfg(test)]",
        "fn ",
        "pub fn ",
        "async fn ",
        "use solana_",
        "use anchor_",
        "use litesvm",
        "use mollusk",
    ];
    text.lines()
        .map(str::trim_start)
        .any(|l| OPENERS.iter().any(|o| l.starts_with(o)))
}

fn repair_fragment(text: &str, source_type: SourceType, guard: bool) -> Option<String> {
    let elided = blank_elisions(text);
    let undiffed = blank_diff_marks(text);
    let both = elided.as_deref().and_then(blank_diff_marks);
    for candidate in [elided, undiffed, both].into_iter().flatten() {
        let candidate = if guard {
            neutralize_annotations(&candidate).into_owned()
        } else {
            candidate
        };
        let allocator = Allocator::default();
        let parsed = Parser::new(&allocator, &candidate, source_type).parse();
        if parsed.diagnostics.errors().next().is_none() {
            return Some(candidate);
        }
    }
    None
}

fn blank_elisions(text: &str) -> Option<String> {
    let bytes = text.as_bytes();
    let mut out: Option<Vec<u8>> = None;
    let mut i = 0;
    while i < bytes.len() {
        // Three dots, not four, or one `…` (three bytes in UTF-8).
        let dots = bytes[i..].starts_with(b"...") && !bytes[i + 3..].starts_with(b".");
        if !dots && !bytes[i..].starts_with("\u{2026}".as_bytes()) {
            i += 1;
            continue;
        }
        let width = 3;
        let before = bytes[..i]
            .iter()
            .rev()
            .find(|b| !matches!(b, b' ' | b'\t'))
            .copied();
        let after = bytes[i + width..]
            .iter()
            .find(|b| !matches!(b, b' ' | b'\t'))
            .copied();
        let opens = matches!(
            before,
            None | Some(b'{' | b'(' | b'[' | b',' | b'\n' | b'\r')
        );
        let closes = matches!(
            after,
            None | Some(b'}' | b')' | b']' | b',' | b'\n' | b'\r')
        );
        if opens && closes {
            let v = out.get_or_insert_with(|| bytes.to_vec());
            v[i..i + width].fill(b' ');
        }
        i += width;
    }
    out.and_then(|v| String::from_utf8(v).ok())
}

fn blank_diff_marks(text: &str) -> Option<String> {
    let added = text
        .lines()
        .filter(|l| l.starts_with('+') && !l.starts_with("+++ "))
        .count();
    if added < 2 {
        return None;
    }
    let mut v = text.as_bytes().to_vec();
    let mut start = 0;
    while start < v.len() {
        let end = v[start..]
            .iter()
            .position(|&b| b == b'\n')
            .map_or(v.len(), |p| start + p);
        let line = &v[start..end];
        let header = line.starts_with(b"+++ ")
            || line.starts_with(b"--- ")
            || line.starts_with(b"@@")
            || line.starts_with(b"diff --git");
        if header || line.first() == Some(&b'-') {
            v[start..end]
                .iter_mut()
                .filter(|b| **b != b'\r')
                .for_each(|b| *b = b' ');
        } else {
            let run = line.iter().take_while(|&&b| b == b'+').count();
            v[start..start + run].fill(b' ');
        }
        start = end + 1;
    }
    String::from_utf8(v).ok().filter(|s| s != text)
}

pub fn is_script_path(path: &str) -> bool {
    const EXTENSIONS: &[&str] = &[".ts", ".mts", ".cts", ".js", ".mjs", ".cjs"];
    let lower = path.to_ascii_lowercase();
    !lower.ends_with(".d.ts") && EXTENSIONS.iter().any(|e| lower.ends_with(e))
}

pub fn parse_source(path: &str, source: &str) -> Option<Unit> {
    parse_inner(path, source, true, true)
}

pub fn parse_fragment(path: &str, source: &str) -> Option<Unit> {
    parse_inner(path, source, false, true)
}

fn parse_inner(path: &str, source: &str, require_solana: bool, guard: bool) -> Option<Unit> {
    let text = source.strip_prefix('\u{feff}').unwrap_or(source);
    if require_solana
        && !MARKERS.iter().any(|m| text.contains(m))
        && !SOLANA_SHAPES.iter().any(|m| text.contains(m))
        // A Rust test saved under a script name is reported, not skipped: it
        // fails to parse, and the error names the language.
        && !looks_like_rust(text)
    {
        return None;
    }
    let source_type = SourceType::from_path(path).unwrap_or_else(|_| SourceType::ts());
    let allocator = Allocator::default();
    let repair_allocator = Allocator::default();
    // oxc reads the guarded text; the lowering quotes and positions the
    // original. The guard changes no byte offset, so every span fits both.
    let guarded = if guard {
        neutralize_annotations(text)
    } else {
        Cow::Borrowed(text)
    };
    let first = Parser::new(&allocator, &guarded, source_type).parse();
    // A fragment pasted into an issue often elides code (`{ ... }`) or is a
    // diff (`+` before each added line). When the text does not parse, the
    // repair blanks those marks, and it is kept only when the result parses
    // with no error. It changes no byte offset either.
    let repaired = if first.diagnostics.errors().next().is_some() {
        repair_fragment(&guarded, source_type, guard)
    } else {
        None
    };
    let parsed = match &repaired {
        Some(r) => Parser::new(&repair_allocator, r, source_type).parse(),
        None => first,
    };
    let mut lower = Lower::new(text);
    let mut errors: Vec<String> = parsed
        .diagnostics
        .errors()
        .take(3)
        .map(|d| {
            let at = lower.pos_at(d.labels.first().map_or(0, |l| l.offset()));
            format!("error: {} (line {}, column {})", d.message, at.line, at.col)
        })
        .collect();
    if let Some(first) = errors.first_mut()
        && looks_like_rust(text)
    {
        first.push_str(
            "; the file reads as Rust, not TypeScript or JavaScript: check it under a .rs name",
        );
    }
    let imports_solana = lower.imports(&parsed.program.body);
    if require_solana
        && !imports_solana
        && errors.is_empty()
        && !reads_as_solana_test(&lower, &parsed.program.body, text)
    {
        return None;
    }
    let file = lower.program(&parsed.program.body);
    Some(Unit {
        path: path.to_string(),
        source: source.to_string(),
        contracts: Vec::new(),
        solana: Some(file),
        move_file: None,
        errors,
    })
}

pub fn neutralize_annotations(text: &str) -> Cow<'_, str> {
    const ANNOTATIONS: &[&[u8]] = &[b"__PURE__", b"__NO_SIDE_EFFECTS__"];
    let bytes = text.as_bytes();
    let mut out: Option<Vec<u8>> = None;
    let mut i = 0;
    while i + 1 < bytes.len() {
        let line = match (bytes[i], bytes[i + 1]) {
            (b'/', b'/') => true,
            (b'/', b'*') => false,
            _ => {
                i += 1;
                continue;
            }
        };
        let mut j = i + 2;
        while j < bytes.len()
            && bytes[j].is_ascii_whitespace()
            && !(line && matches!(bytes[j], b'\n' | b'\r'))
        {
            j += 1;
        }
        if j < bytes.len()
            && matches!(bytes[j], b'@' | b'#')
            && ANNOTATIONS.iter().any(|a| bytes[j + 1..].starts_with(a))
        {
            out.get_or_insert_with(|| bytes.to_vec())[j] = b' ';
        }
        i += 1;
    }
    match out {
        // One ASCII byte replaced by another keeps the text UTF-8, so the
        // fallback never runs; it is there so this function cannot panic.
        Some(v) => String::from_utf8(v).map_or(Cow::Borrowed(text), Cow::Owned),
        None => Cow::Borrowed(text),
    }
}

pub fn snake(name: &str) -> String {
    if !name.chars().any(|c| c.is_ascii_uppercase())
        || !name.chars().any(|c| c.is_ascii_lowercase())
    {
        return name.to_string();
    }
    let chars: Vec<char> = name.chars().collect();
    let mut out = String::with_capacity(name.len() + 4);
    for (i, &c) in chars.iter().enumerate() {
        if c.is_ascii_uppercase() {
            let boundary = i > 0 && {
                let prev = chars[i - 1];
                let next_lower = chars.get(i + 1).is_some_and(|n| n.is_ascii_lowercase());
                prev.is_ascii_lowercase()
                    || prev.is_ascii_digit()
                    || (prev.is_ascii_uppercase() && next_lower)
            };
            if boundary && !out.ends_with('_') {
                out.push('_');
            }
            out.push(c.to_ascii_lowercase());
        } else {
            out.push(c);
        }
    }
    out
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Mocha {
    Describe,
    Test,
    Before,
    BeforeEach,
    Ignored,
}

fn mocha_kind(name: &str) -> Option<Mocha> {
    Some(match name {
        "describe" | "context" | "suite" => Mocha::Describe,
        "it" | "test" | "specify" => Mocha::Test,
        "before" | "beforeAll" => Mocha::Before,
        "beforeEach" => Mocha::BeforeEach,
        "after" | "afterAll" | "afterEach" | "xit" | "xtest" | "xdescribe" | "xcontext" => {
            Mocha::Ignored
        }
        _ => return None,
    })
}

#[derive(Debug, Default)]
struct Block {
    parent: Option<usize>,
    path: String,
    body: Option<usize>,
    before: Vec<usize>,
    before_each: Vec<usize>,
}

struct TestRef {
    function: usize,
    block: usize,
    setup: bool,
}

struct Lower<'s> {
    src: &'s str,
    lines: Vec<usize>,
    imported: BTreeMap<String, String>,
    values: BTreeSet<String>,
    functions: Vec<Function>,
    blocks: Vec<Block>,
    tests: Vec<TestRef>,
    pending: Vec<Stmt>,
}

fn nothing(pos: Pos) -> Expr {
    Expr {
        kind: ExprKind::Other(Vec::new()),
        text: String::new(),
        pos,
    }
}

fn is_nothing(e: &Expr) -> bool {
    matches!(&e.kind, ExprKind::Other(items) if items.is_empty()) && e.text.is_empty()
}

#[derive(Clone, Copy)]
enum Body<'a, 'b> {
    Stmts(&'b [Statement<'a>]),
    Expr(&'b Expression<'a>),
}

fn arrow_body<'a, 'b>(b: &'b ArrowFunctionBody<'a>) -> Body<'a, 'b> {
    match b {
        ArrowFunctionBody::FunctionBody(f) => Body::Stmts(&f.statements),
        other => other.as_expression().map_or(Body::Stmts(&[]), Body::Expr),
    }
}

fn fn_body<'a, 'b>(f: Option<&'b FunctionBody<'a>>) -> Body<'a, 'b> {
    Body::Stmts(f.map_or(&[][..], |b| &b.statements[..]))
}

fn callback<'a, 'b>(call: &'b CallExpression<'a>) -> Option<Body<'a, 'b>> {
    call.arguments
        .iter()
        .rev()
        .find_map(|a| match a.as_expression()? {
            Expression::ArrowFunctionExpression(f) => Some(arrow_body(&f.body)),
            Expression::FunctionExpression(f) => Some(fn_body(f.body.as_deref())),
            _ => None,
        })
}

pub fn is_setup_title(title: &str) -> bool {
    const STEMS: &[&str] = &[
        "setup",
        "init",
        "initialize",
        "initialise",
        "create",
        "deploy",
        "bootstrap",
        "prepare",
        "fund",
        "configure",
        "mint",
        "airdrop",
    ];
    const LEADING: &[&str] = &["it", "is", "are", "should", "can", "will", "the", "a", "we"];
    let words = rg_ir::words(title);
    let mut rest = words.iter().skip_while(|w| LEADING.contains(&w.as_str()));
    let Some(verb) = rest.next() else {
        return false;
    };
    let inflected = |stem: &str| {
        ["", "s", "d", "ed", "es"]
            .iter()
            .any(|suffix| *verb == format!("{stem}{suffix}"))
    };
    STEMS.iter().any(|s| inflected(s))
        || (verb.starts_with("set") && rest.next().is_some_and(|w| w == "up"))
}

const CONFIG_WORDS: &[&str] = &[
    "set",
    "update",
    "config",
    "configure",
    "init",
    "initialize",
    "initialise",
    "create",
    "deploy",
    "fund",
    "mint",
    "airdrop",
    "bootstrap",
    "prepare",
    "setup",
];

fn instruction_configures(name: &str) -> bool {
    rg_ir::words(name)
        .iter()
        .any(|w| CONFIG_WORDS.contains(&w.as_str()))
}

const EXPLOIT_TITLE_WORDS: &[&str] = &[
    "exploit",
    "attack",
    "insecure",
    "vulnerable",
    "drain",
    "steal",
    "exploits",
    "attacks",
];

fn title_claims_attack(title: &str) -> bool {
    rg_ir::words(title)
        .iter()
        .any(|w| EXPLOIT_TITLE_WORDS.contains(&w.as_str()))
}

fn body_only_configures(body: &[Stmt]) -> bool {
    let mut text = String::new();
    let mut names = Vec::new();
    let mut instructions = Vec::new();
    for s in body {
        match &s.kind {
            StmtKind::Expr(e) | StmtKind::Return(Some(e)) => {
                walk_body(e, &mut text, &mut names, &mut instructions)
            }
            StmtKind::Decl { init: Some(e), .. } => {
                walk_body(e, &mut text, &mut names, &mut instructions)
            }
            _ => {}
        }
    }
    let low = text.to_ascii_lowercase();
    if ["attacker", "exploit", "drain", "steal", "victim"]
        .iter()
        .any(|w| low.contains(w))
    {
        return false;
    }
    if !instructions.is_empty() {
        return instructions.iter().all(|n| instruction_configures(n));
    }
    names.iter().any(|n| instruction_configures(n))
}

fn walk_body(e: &Expr, text: &mut String, names: &mut Vec<String>, instructions: &mut Vec<String>) {
    text.push_str(&e.text);
    text.push(' ');
    if let ExprKind::Call { callee, .. } = &e.kind {
        let name = match &callee.kind {
            ExprKind::Member(_, m) => m.clone(),
            ExprKind::Ident(p) | ExprKind::Type(p) => {
                p.rsplit("::").next().unwrap_or(p).to_string()
            }
            _ => String::new(),
        };
        let is_instruction = match &callee.kind {
            // `program.methods.initialize(..)`: receiver is `<x>.methods`.
            ExprKind::Member(base, _) => {
                matches!(&base.kind, ExprKind::Member(_, m) if m == "methods")
            }
            // `Program::methods::initialize(..)`: receiver is a path.
            ExprKind::Ident(p) => p.contains("::methods::"),
            _ => false,
        };
        if is_instruction {
            instructions.push(name.clone());
        }
        if !name.is_empty() {
            names.push(name);
        }
    }
    for c in e.children() {
        walk_body(c, text, names, instructions);
    }
}

fn comparison(name: &str) -> Option<&'static str> {
    Some(match name {
        "equal" | "equals" | "eq" | "eql" | "strictEqual" | "deepEqual" | "deepStrictEqual"
        | "toBe" | "toEqual" | "toStrictEqual" => "==",
        "notEqual" | "notStrictEqual" | "notDeepEqual" | "notDeepStrictEqual" => "!=",
        "above" | "gt" | "greaterThan" | "isAbove" | "toBeGreaterThan" => ">",
        "least" | "gte" | "greaterThanOrEqual" | "isAtLeast" | "toBeGreaterThanOrEqual" => ">=",
        "below" | "lt" | "lessThan" | "isBelow" | "toBeLessThan" => "<",
        "most" | "lte" | "lessThanOrEqual" | "isAtMost" | "toBeLessThanOrEqual" => "<=",
        _ => return None,
    })
}

fn truthiness(name: &str) -> Option<bool> {
    match name {
        "ok" | "isOk" | "isTrue" | "true" | "toBeTruthy" => Some(true),
        "notOk" | "isNotOk" | "isFalse" | "false" | "toBeFalsy" => Some(false),
        _ => None,
    }
}

fn negate(op: &str) -> &'static str {
    match op {
        "==" => "!=",
        "!=" => "==",
        ">" => "<=",
        ">=" => "<",
        "<" => ">=",
        _ => ">",
    }
}

fn comparison_method(name: &str) -> Option<&'static str> {
    Some(match name {
        "gt" | "gtn" => ">",
        "gte" | "gten" => ">=",
        "lt" | "ltn" => "<",
        "lte" | "lten" => "<=",
        "eq" | "eqn" | "equals" => "==",
        _ => return None,
    })
}

const CONVERSIONS: &[&str] = &[
    "toNumber", "toString", "toBase58", "toBigInt", "toJSON", "valueOf",
];

impl<'s> Lower<'s> {
    fn new(src: &'s str) -> Lower<'s> {
        let lines = std::iter::once(0)
            .chain(src.match_indices('\n').map(|(i, _)| i + 1))
            .collect();
        Lower {
            src,
            lines,
            imported: BTreeMap::new(),
            values: BTreeSet::new(),
            functions: Vec::new(),
            blocks: Vec::new(),
            tests: Vec::new(),
            pending: Vec::new(),
        }
    }

    fn pos_at(&self, offset: u32) -> Pos {
        let offset = (offset as usize).min(self.src.len());
        let line = self.lines.partition_point(|&s| s <= offset).max(1);
        let start = self.lines[line - 1];
        let col = self.src.get(start..offset).map_or(0, |s| s.chars().count());
        Pos {
            line: line as u32,
            col: col as u32 + 1,
        }
    }

    fn pos(&self, span: Span) -> Pos {
        self.pos_at(span.start)
    }

    fn text(&self, span: Span) -> String {
        self.src
            .get(span.start as usize..span.end as usize)
            .unwrap_or_default()
            .to_string()
    }

    fn expr_of(&self, kind: ExprKind, span: Span) -> Expr {
        Expr {
            kind,
            text: self.text(span),
            pos: self.pos(span),
        }
    }

    // ----- imports -----------------------------------------------------

    fn imports(&mut self, body: &[Statement<'_>]) -> bool {
        let mut solana = false;
        for s in body {
            match s {
                Statement::ImportDeclaration(d) => {
                    let source = d.source.value.as_str();
                    solana |= is_solana_package(source);
                    for spec in d.specifiers.iter().flatten() {
                        let (local, namespace) = match spec {
                            ImportDeclarationSpecifier::ImportSpecifier(s) => (&s.local, false),
                            ImportDeclarationSpecifier::ImportDefaultSpecifier(s) => {
                                (&s.local, false)
                            }
                            ImportDeclarationSpecifier::ImportNamespaceSpecifier(s) => {
                                (&s.local, true)
                            }
                        };
                        let name = local.name.as_str();
                        // `import { program, provider } from "./utils"`: the
                        // suite's own module exports values, not namespaces,
                        // so `program.methods.withdraw()` stays a method chain.
                        if !namespace
                            && source.starts_with('.')
                            && name.starts_with(|c: char| c.is_ascii_lowercase())
                        {
                            self.values.insert(name.to_string());
                        }
                        self.imported.insert(name.to_string(), source.to_string());
                    }
                }
                Statement::VariableDeclaration(d) => {
                    for decl in &d.declarations {
                        if let Some(source) = decl.init.as_ref().and_then(required_module) {
                            solana |= is_solana_package(source);
                            for name in binding_names(&decl.id) {
                                self.imported.insert(name, source.to_string());
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        solana
    }

    fn path_of(&self, e: &Expression<'_>) -> Option<String> {
        match e.without_parentheses() {
            Expression::Identifier(id) => {
                let name = id.name.as_str();
                ((self.imported.contains_key(name) && !self.values.contains(name))
                    || name.starts_with(|c: char| c.is_ascii_uppercase()))
                .then(|| name.to_string())
            }
            Expression::StaticMemberExpression(m) => self
                .path_of(&m.object)
                .map(|p| format!("{p}::{}", m.property.name.as_str())),
            _ => None,
        }
    }

    fn imported_from(&self, name: &str) -> Option<&str> {
        self.imported.get(name).map(String::as_str)
    }

    // ----- structure ---------------------------------------------------

    fn program(mut self, body: &[Statement<'_>]) -> File {
        self.blocks.push(Block::default());
        let mut top = Vec::new();
        for s in body {
            self.structural(s, 0, &mut top);
        }
        self.finish_block(0, top, "");
        if self.tests.is_empty() {
            // A script, not a mocha suite: read it as one test. The body is
            // the top-level statements, which include the call to main();
            // main's body is inlined there like any helper. When the file has
            // no top-level code, main itself is the test.
            let body_runs = self.blocks[0].body.is_some_and(|f| {
                self.functions[f]
                    .body
                    .iter()
                    .any(|s| matches!(s.kind, StmtKind::Expr(_)))
            });
            let function = if body_runs {
                self.blocks[0].body
            } else {
                self.functions
                    .iter()
                    .position(|f| f.name == "main" && !f.method)
            };
            if let Some(function) = function {
                let f = &mut self.functions[function];
                f.test = true;
                f.hook = false;
                // The file has no test: the boundary is the tool's, so RG08
                // must not say the script "asserts nothing".
                f.synthetic = true;
                if f.name.is_empty() {
                    f.name = "script".to_string();
                }
                f.header = if f.name == "main" {
                    "async function main()".to_string()
                } else {
                    "script (top level)".to_string()
                };
                self.tests.push(TestRef {
                    function,
                    block: 0,
                    setup: false,
                });
            }
        }
        let before_lists: Vec<(usize, Vec<Prior>)> = self
            .tests
            .iter()
            .enumerate()
            .map(|(i, t)| (t.function, self.before(i)))
            .collect();
        for (f, before) in before_lists {
            self.functions[f].before = before;
        }
        File {
            dialect: Dialect::TypeScript,
            functions: self.functions,
            consts: Vec::new(),
        }
    }

    fn ancestors(&self, block: usize) -> Vec<usize> {
        let mut chain = vec![block];
        while let Some(p) = self.blocks[*chain.last().expect("non-empty")].parent {
            chain.push(p);
        }
        chain.reverse();
        chain
    }

    fn before(&self, test: usize) -> Vec<Prior> {
        let chain = self.ancestors(self.tests[test].block);
        let own = self.tests[test].function;
        let setup = |function: usize| Prior {
            function,
            setup: true,
        };
        let mut out: Vec<Prior> = Vec::new();
        // A script's own top-level body is the test, not its setup.
        out.extend(
            chain
                .iter()
                .filter_map(|&b| self.blocks[b].body)
                .filter(|&f| f != own)
                .map(setup),
        );
        for &b in &chain {
            out.extend(self.blocks[b].before.iter().copied().map(setup));
        }
        out.extend(self.tests[..test].iter().map(|t| Prior {
            function: t.function,
            setup: t.setup,
        }));
        for &b in &chain {
            out.extend(self.blocks[b].before_each.iter().copied().map(setup));
        }
        out
    }

    fn finish_block(&mut self, block: usize, body: Vec<Stmt>, header: &str) {
        if body.is_empty() {
            return;
        }
        let f = self.push_function(Function {
            name: header.to_string(),
            module: self.blocks[block].path.clone(),
            hook: true,
            header: header.to_string(),
            pos: body[0].pos,
            body,
            ..Function::default()
        });
        self.blocks[block].body = Some(f);
    }

    fn push_function(&mut self, f: Function) -> usize {
        self.functions.push(f);
        self.functions.len() - 1
    }

    fn structural(&mut self, s: &Statement<'_>, block: usize, out: &mut Vec<Stmt>) {
        if let Statement::ExpressionStatement(es) = s
            && let Expression::CallExpression(call) = es.expression.without_parentheses()
            && let Some(kind) = self.mocha_call(call)
        {
            self.mocha(kind, call, block);
            return;
        }
        self.stmt(s, out);
    }

    fn mocha_call(&self, call: &CallExpression<'_>) -> Option<Mocha> {
        let kind = match call.callee.without_parentheses() {
            Expression::Identifier(id) => mocha_kind(id.name.as_str())?,
            Expression::StaticMemberExpression(m) => {
                let Expression::Identifier(id) = &m.object else {
                    return None;
                };
                let base = mocha_kind(id.name.as_str())?;
                match m.property.name.as_str() {
                    "only" => base,
                    "skip" | "todo" => Mocha::Ignored,
                    _ => return None,
                }
            }
            _ => return None,
        };
        callback(call).is_some().then_some(kind)
    }

    fn title(&self, call: &CallExpression<'_>) -> String {
        match call.arguments.first().and_then(Argument::as_expression) {
            Some(Expression::StringLiteral(s)) => s.value.as_str().to_string(),
            Some(Expression::TemplateLiteral(t)) if t.expressions.is_empty() => t
                .quasis
                .first()
                .map(|q| q.value.raw.as_str().to_string())
                .unwrap_or_default(),
            Some(e) => self.text(e.span()),
            None => String::new(),
        }
    }

    fn mocha(&mut self, kind: Mocha, call: &CallExpression<'_>, block: usize) {
        let Some(cb) = callback(call) else { return };
        let title = self.title(call);
        let callee = self.text(call.callee.span());
        let path = self.blocks[block].path.clone();
        match kind {
            Mocha::Ignored => {}
            Mocha::Describe => {
                let child = self.blocks.len();
                self.blocks.push(Block {
                    parent: Some(block),
                    path: if path.is_empty() {
                        title.clone()
                    } else {
                        format!("{path} > {title}")
                    },
                    ..Block::default()
                });
                let mut body = Vec::new();
                match cb {
                    Body::Stmts(stmts) => {
                        for s in stmts {
                            self.structural(s, child, &mut body);
                        }
                    }
                    Body::Expr(e) => self.push_expr(e, &mut body),
                }
                self.finish_block(child, body, &format!("{callee}({title:?})"));
            }
            Mocha::Test | Mocha::Before | Mocha::BeforeEach => {
                let body = self.isolated(cb);
                let body_setup = body_only_configures(&body);
                let test = kind == Mocha::Test;
                let header = if test {
                    format!("{callee}({title:?})")
                } else {
                    format!("{callee}(..)")
                };
                let f = self.push_function(Function {
                    name: if test { title.clone() } else { header.clone() },
                    module: path,
                    test,
                    hook: !test,
                    header,
                    body,
                    pos: self.pos(call.span),
                    ..Function::default()
                });
                match kind {
                    Mocha::Test => self.tests.push(TestRef {
                        function: f,
                        block,
                        setup: (is_setup_title(&title) || body_setup)
                            && !title_claims_attack(&title),
                    }),
                    Mocha::Before => self.blocks[block].before.push(f),
                    _ => self.blocks[block].before_each.push(f),
                }
            }
        }
    }

    fn lower_body(&mut self, body: Body<'_, '_>, out: &mut Vec<Stmt>) {
        match body {
            Body::Stmts(stmts) => self.stmts(stmts, out),
            Body::Expr(e) => self.push_expr(e, out),
        }
    }

    fn isolated(&mut self, body: Body<'_, '_>) -> Vec<Stmt> {
        let saved = std::mem::take(&mut self.pending);
        let mut out = Vec::new();
        self.lower_body(body, &mut out);
        out.append(&mut self.pending);
        self.pending = saved;
        out
    }

    // ----- helpers -----------------------------------------------------

    fn helper(
        &mut self,
        name: &str,
        params: &FormalParameters<'_>,
        body: Body<'_, '_>,
        span: Span,
    ) -> usize {
        let body = self.isolated(body);
        let names: Vec<String> = params
            .items
            .iter()
            .map(|p| match &p.pattern {
                BindingPattern::BindingIdentifier(id) => id.name.as_str().to_string(),
                _ => String::new(),
            })
            .collect();
        let required = params
            .items
            .iter()
            .take_while(|p| p.initializer.is_none() && !p.optional)
            .count();
        let header = self
            .text(span)
            .lines()
            .next()
            .unwrap_or_default()
            .trim()
            .to_string();
        self.push_function(Function {
            name: snake(name),
            params: names,
            required,
            variadic: params.rest.is_some(),
            header,
            body,
            pos: self.pos(span),
            ..Function::default()
        })
    }

    fn function_decl(&mut self, f: &oxc_ast::ast::Function<'_>) {
        let name = f.id.as_ref().map_or("default", |id| id.name.as_str());
        self.helper(name, &f.params, fn_body(f.body.as_deref()), f.span);
    }

    fn class(&mut self, class: &Class<'_>) {
        let Some(name) = class.id.as_ref().map(|id| id.name.as_str().to_string()) else {
            return;
        };
        // Field initializers run when an instance is constructed.
        let mut fields = Vec::new();
        for el in &class.body.body {
            if let ClassElement::PropertyDefinition(p) = el
                && !p.r#static
                && let (Some(key), Some(value)) = (p.key.static_name(), &p.value)
            {
                let target = Expr {
                    kind: ExprKind::Member(
                        Box::new(Expr {
                            kind: ExprKind::Ident("self".to_string()),
                            text: "this".to_string(),
                            pos: self.pos(p.span),
                        }),
                        key.to_string(),
                    ),
                    text: format!("this.{key}"),
                    pos: self.pos(p.span),
                };
                let value = self.expr(value);
                let stmt = Stmt {
                    pos: self.pos(p.span),
                    kind: StmtKind::Expr(
                        self.expr_of(ExprKind::Assign(Box::new(target), Box::new(value)), p.span),
                    ),
                };
                fields.extend(std::mem::take(&mut self.pending));
                fields.push(stmt);
            }
        }
        let mut constructed = false;
        for el in &class.body.body {
            let ClassElement::MethodDefinition(m) = el else {
                continue;
            };
            let Some(key) = m.key.static_name() else {
                continue;
            };
            let ctor = m.kind == MethodDefinitionKind::Constructor;
            let fname = if ctor { "new" } else { key.as_ref() };
            let f = self.helper(
                fname,
                &m.value.params,
                fn_body(m.value.body.as_deref()),
                m.span,
            );
            let method = &mut self.functions[f];
            method.owner = Some(name.clone());
            method.method = !ctor && !m.r#static;
            if ctor {
                constructed = true;
                method.body.splice(0..0, std::mem::take(&mut fields));
            }
        }
        if !constructed && !fields.is_empty() {
            self.functions.push(Function {
                name: "new".to_string(),
                owner: Some(name),
                header: "constructor()".to_string(),
                pos: fields[0].pos,
                body: fields,
                ..Function::default()
            });
        }
    }

    // ----- statements --------------------------------------------------

    fn push(&mut self, kind: StmtKind, span: Span, out: &mut Vec<Stmt>) {
        out.append(&mut self.pending);
        out.push(Stmt {
            kind,
            pos: self.pos(span),
        });
    }

    fn push_expr(&mut self, e: &Expression<'_>, out: &mut Vec<Stmt>) {
        let x = self.expr(e);
        if is_nothing(&x) {
            out.append(&mut self.pending);
        } else {
            self.push(StmtKind::Expr(x), e.span(), out);
        }
    }

    fn stmt(&mut self, s: &Statement<'_>, out: &mut Vec<Stmt>) {
        if let Some(d) = s.as_declaration() {
            self.declaration(d, out);
            return;
        }
        match s {
            Statement::ExpressionStatement(es) => self.push_expr(&es.expression, out),
            Statement::ExportNamedDeclaration(_)
            | Statement::ExportAllDeclaration(_)
            | Statement::ExportFromDeclaration(_)
            | Statement::ImportDeclaration(_) => {}
            Statement::ExportDeclaration(e) => {
                self.declaration(&e.declaration, out);
            }
            Statement::ExportDefaultDeclaration(e) => match &e.declaration {
                ExportDefaultDeclarationKind::FunctionDeclaration(f) => self.function_decl(f),
                ExportDefaultDeclarationKind::ClassDeclaration(c) => self.class(c),
                _ => {}
            },
            Statement::BlockStatement(b) => self.stmts(&b.body, out),
            Statement::IfStatement(i) => {
                if i.alternate.is_none() && always_fails(&i.consequent) {
                    let cond = self.expr(&i.test);
                    let negated = Expr {
                        kind: ExprKind::Unary("!".to_string(), Box::new(cond)),
                        text: format!("!({})", self.text(i.test.span())),
                        pos: self.pos(i.test.span()),
                    };
                    let assert = self.macro_call("assert!", vec![negated], i.span);
                    self.push(StmtKind::Expr(assert), i.span, out);
                    return;
                }
                self.push_expr(&i.test, out);
                self.stmt(&i.consequent, out);
                if let Some(alt) = &i.alternate {
                    self.stmt(alt, out);
                }
            }
            Statement::ForStatement(f) => {
                match &f.init {
                    Some(ForStatementInit::VariableDeclaration(d)) => self.var_decl(d, out),
                    Some(init) => {
                        if let Some(e) = init.as_expression() {
                            self.push_expr(e, out);
                        }
                    }
                    None => {}
                }
                if let Some(t) = &f.test {
                    self.push_expr(t, out);
                }
                self.stmt(&f.body, out);
                if let Some(u) = &f.update {
                    self.push_expr(u, out);
                }
            }
            Statement::ForOfStatement(f) => {
                self.push_expr(&f.right, out);
                self.stmt(&f.body, out);
            }
            Statement::ForInStatement(f) => {
                self.push_expr(&f.right, out);
                self.stmt(&f.body, out);
            }
            Statement::WhileStatement(w) => {
                self.push_expr(&w.test, out);
                self.stmt(&w.body, out);
            }
            Statement::DoWhileStatement(w) => {
                self.stmt(&w.body, out);
                self.push_expr(&w.test, out);
            }
            Statement::TryStatement(t) => {
                self.stmts(&t.block.body, out);
                if let Some(h) = &t.handler {
                    self.stmts(&h.body.body, out);
                }
                if let Some(f) = &t.finalizer {
                    self.stmts(&f.body, out);
                }
            }
            Statement::SwitchStatement(sw) => {
                self.push_expr(&sw.discriminant, out);
                for case in &sw.cases {
                    self.stmts(&case.consequent, out);
                }
            }
            Statement::LabeledStatement(l) => self.stmt(&l.body, out),
            Statement::ReturnStatement(r) => {
                let value = r.argument.as_ref().map(|a| self.expr(a));
                self.push(StmtKind::Return(value), r.span, out);
            }
            Statement::ThrowStatement(t) => self.push(StmtKind::Revert, t.span, out),
            _ => {}
        }
    }

    fn stmts(&mut self, stmts: &[Statement<'_>], out: &mut Vec<Stmt>) {
        for s in stmts {
            self.stmt(s, out);
        }
    }

    fn declaration(&mut self, d: &Declaration<'_>, out: &mut Vec<Stmt>) {
        match d {
            Declaration::VariableDeclaration(v) => self.var_decl(v, out),
            Declaration::FunctionDeclaration(f) => self.function_decl(f),
            Declaration::ClassDeclaration(c) => self.class(c),
            _ => {}
        }
    }

    fn var_decl(&mut self, d: &VariableDeclaration<'_>, out: &mut Vec<Stmt>) {
        for decl in &d.declarations {
            let Some(init) = &decl.init else {
                // `let vault: PublicKey;`, assigned later in a hook.
                continue;
            };
            if required_module(init).is_some() {
                continue;
            }
            // `const { Keypair, SystemProgram } = anchor.web3`: aliases of an
            // imported namespace.
            if let BindingPattern::ObjectPattern(_) = &decl.id
                && let Some(base) = self.path_of(init)
            {
                for name in binding_names(&decl.id) {
                    self.imported.insert(name, base.clone());
                }
                continue;
            }
            // `const send = async (ix, signers) => { .. }` is a helper.
            if let BindingPattern::BindingIdentifier(id) = &decl.id {
                match init.without_parentheses() {
                    Expression::ArrowFunctionExpression(f) => {
                        self.helper(id.name.as_str(), &f.params, arrow_body(&f.body), decl.span);
                        continue;
                    }
                    Expression::FunctionExpression(f) => {
                        self.helper(
                            id.name.as_str(),
                            &f.params,
                            fn_body(f.body.as_deref()),
                            decl.span,
                        );
                        continue;
                    }
                    _ => {}
                }
            }
            let ty = decl
                .type_annotation
                .as_ref()
                .map(|t| self.text(t.type_annotation.span()))
                .unwrap_or_default();
            let vars = binding_names(&decl.id)
                .into_iter()
                .map(|n| (n, ty.clone()))
                .collect();
            let init = self.expr(init);
            self.push(
                StmtKind::Decl {
                    vars,
                    init: Some(init),
                },
                decl.span,
                out,
            );
        }
    }

    // ----- expressions -------------------------------------------------

    fn exprs(&mut self, args: &[Argument<'_>]) -> Vec<Expr> {
        args.iter()
            .map(|a| match a {
                Argument::SpreadElement(s) => self.expr(&s.argument),
                other => self.expr(other.to_expression()),
            })
            .collect()
    }

    fn expr(&mut self, e: &Expression<'_>) -> Expr {
        let span = e.span();
        match e {
            Expression::BooleanLiteral(b) => self.expr_of(ExprKind::Lit(Lit::Bool(b.value)), span),
            Expression::NumericLiteral(_) | Expression::BigIntLiteral(_) => {
                self.expr_of(ExprKind::Lit(Lit::Number), span)
            }
            Expression::StringLiteral(s) => {
                self.expr_of(ExprKind::Lit(Lit::Str(s.value.as_str().to_string())), span)
            }
            Expression::TemplateLiteral(t) if t.expressions.is_empty() => {
                let value = t
                    .quasis
                    .first()
                    .map(|q| q.value.raw.as_str().to_string())
                    .unwrap_or_default();
                self.expr_of(ExprKind::Lit(Lit::Str(value)), span)
            }
            Expression::TemplateLiteral(t) => {
                let parts = t.expressions.iter().map(|x| self.expr(x)).collect();
                self.expr_of(ExprKind::Other(parts), span)
            }
            Expression::NullLiteral(_) | Expression::RegExpLiteral(_) => {
                self.expr_of(ExprKind::Lit(Lit::Other), span)
            }
            Expression::Identifier(id) if id.name.as_str() == "undefined" => {
                self.expr_of(ExprKind::Lit(Lit::Other), span)
            }
            Expression::Identifier(id) => {
                self.expr_of(ExprKind::Ident(id.name.as_str().to_string()), span)
            }
            Expression::ThisExpression(_) => {
                self.expr_of(ExprKind::Ident("self".to_string()), span)
            }
            Expression::Super(_) => self.expr_of(ExprKind::Ident("super".to_string()), span),
            Expression::ParenthesizedExpression(p) => self.expr(&p.expression),
            Expression::AwaitExpression(a) => self.expr(&a.argument),
            Expression::TSAsExpression(x) => self.expr(&x.expression),
            Expression::TSSatisfiesExpression(x) => self.expr(&x.expression),
            Expression::TSTypeAssertion(x) => self.expr(&x.expression),
            Expression::TSNonNullExpression(x) => self.expr(&x.expression),
            Expression::TSInstantiationExpression(x) => self.expr(&x.expression),
            Expression::ChainExpression(c) => match &c.expression {
                ChainElement::CallExpression(call) => self.call(call, span),
                ChainElement::TSNonNullExpression(x) => self.expr(&x.expression),
                other => match other.as_member_expression() {
                    Some(m) => self.member(m),
                    None => nothing(self.pos(span)),
                },
            },
            Expression::StaticMemberExpression(_)
            | Expression::ComputedMemberExpression(_)
            | Expression::PrivateFieldExpression(_) => {
                if let Some(a) = self.assertion(e) {
                    return a;
                }
                match e.as_member_expression() {
                    Some(m) => self.member(m),
                    None => nothing(self.pos(span)),
                }
            }
            Expression::CallExpression(c) => match self.assertion(e) {
                Some(a) => a,
                None => self.call(c, span),
            },
            Expression::NewExpression(n) => self.new_expr(n),
            Expression::ArrayExpression(a) => {
                let items = a
                    .elements
                    .iter()
                    .filter_map(|el| match el {
                        ArrayExpressionElement::SpreadElement(s) => Some(&s.argument),
                        ArrayExpressionElement::Elision(_) => None,
                        other => other.as_expression(),
                    })
                    .collect::<Vec<_>>();
                let items = items.into_iter().map(|x| self.expr(x)).collect();
                self.expr_of(ExprKind::Array(items), span)
            }
            Expression::ObjectExpression(o) => self.object(o),
            Expression::BinaryExpression(b) => {
                let op = match b.operator.as_str() {
                    "===" => "==",
                    "!==" => "!=",
                    other => other,
                };
                let (l, r) = (self.expr(&b.left), self.expr(&b.right));
                self.expr_of(
                    ExprKind::Binary(Box::new(l), op.to_string(), Box::new(r)),
                    span,
                )
            }
            Expression::LogicalExpression(b) => {
                let (l, r) = (self.expr(&b.left), self.expr(&b.right));
                let op = b.operator.as_str().to_string();
                self.expr_of(ExprKind::Binary(Box::new(l), op, Box::new(r)), span)
            }
            Expression::UnaryExpression(u) => {
                let inner = self.expr(&u.argument);
                self.expr_of(
                    ExprKind::Unary(u.operator.as_str().to_string(), Box::new(inner)),
                    span,
                )
            }
            Expression::ConditionalExpression(c) => {
                let (t, a, b) = (
                    self.expr(&c.test),
                    self.expr(&c.consequent),
                    self.expr(&c.alternate),
                );
                self.expr_of(
                    ExprKind::Ternary(Box::new(t), Box::new(a), Box::new(b)),
                    span,
                )
            }
            Expression::AssignmentExpression(a) => {
                let value = self.expr(&a.right);
                let target = match a.left.as_simple_assignment_target() {
                    Some(SimpleAssignmentTarget::AssignmentTargetIdentifier(id)) => {
                        Some(self.expr_of(ExprKind::Ident(id.name.as_str().to_string()), id.span))
                    }
                    Some(t) => t.as_member_expression().map(|m| self.member(m)),
                    None => None,
                };
                match (a.operator.as_str(), target) {
                    ("=", Some(t)) => {
                        self.expr_of(ExprKind::Assign(Box::new(t), Box::new(value)), span)
                    }
                    (_, t) => {
                        let parts = t.into_iter().chain(std::iter::once(value)).collect();
                        self.expr_of(ExprKind::Other(parts), span)
                    }
                }
            }
            Expression::SequenceExpression(s) => {
                let parts = s.expressions.iter().map(|x| self.expr(x)).collect();
                self.expr_of(ExprKind::Other(parts), span)
            }
            Expression::ArrowFunctionExpression(f) => {
                self.closure(arrow_body(&f.body));
                nothing(self.pos(span))
            }
            Expression::FunctionExpression(f) => {
                self.closure(fn_body(f.body.as_deref()));
                nothing(self.pos(span))
            }
            Expression::TaggedTemplateExpression(t) => {
                let parts = t.quasi.expressions.iter().map(|x| self.expr(x)).collect();
                self.expr_of(ExprKind::Other(parts), span)
            }
            Expression::YieldExpression(y) => {
                let parts = y.argument.iter().map(|x| self.expr(x)).collect();
                self.expr_of(ExprKind::Other(parts), span)
            }
            _ => self.expr_of(ExprKind::Other(Vec::new()), span),
        }
    }

    fn closure(&mut self, body: Body<'_, '_>) {
        let lowered = self.isolated(body);
        self.pending.extend(lowered);
    }

    fn member(&mut self, m: &MemberExpression<'_>) -> Expr {
        let span = m.span();
        match m {
            MemberExpression::StaticMemberExpression(s) => {
                let prop = s.property.name.as_str();
                if prop == "publicKey" {
                    let base = self.expr(&s.object);
                    let callee =
                        self.expr_of(ExprKind::Member(Box::new(base), "pubkey".to_string()), span);
                    return self.expr_of(
                        ExprKind::Call {
                            callee: Box::new(callee),
                            args: Vec::new(),
                            options: Vec::new(),
                        },
                        span,
                    );
                }
                if let Some(path) = self.path_of(&s.object) {
                    return self.expr_of(ExprKind::Ident(format!("{path}::{prop}")), span);
                }
                let base = self.expr(&s.object);
                self.expr_of(ExprKind::Member(Box::new(base), prop.to_string()), span)
            }
            MemberExpression::ComputedMemberExpression(c) => {
                let (base, index) = (self.expr(&c.object), self.expr(&c.expression));
                self.expr_of(ExprKind::Index(Box::new(base), vec![index]), span)
            }
            MemberExpression::PrivateFieldExpression(p) => {
                let base = self.expr(&p.object);
                let name = format!("#{}", p.field.name.as_str());
                self.expr_of(ExprKind::Member(Box::new(base), name), span)
            }
        }
    }

    fn object(&mut self, o: &ObjectExpression<'_>) -> Expr {
        let mut fields = Vec::new();
        for p in &o.properties {
            if let ObjectPropertyKind::ObjectProperty(p) = p
                && !p.method
                && p.kind == PropertyKind::Init
                && let Some(key) = p.key.static_name()
            {
                fields.push((key.to_string(), self.expr(&p.value)));
            }
        }
        let callee = Expr {
            kind: ExprKind::Type(String::new()),
            text: String::new(),
            pos: self.pos(o.span),
        };
        self.expr_of(
            ExprKind::Call {
                callee: Box::new(callee),
                args: Vec::new(),
                options: fields,
            },
            o.span,
        )
    }

    fn new_expr(&mut self, n: &NewExpression<'_>) -> Expr {
        let span = n.span;
        let path = self
            .path_of(&n.callee)
            .unwrap_or_else(|| self.text(n.callee.span()));
        let last = path.rsplit("::").next().unwrap_or(&path);
        if last == "BN"
            && let Some(first) = n.arguments.first().and_then(Argument::as_expression)
        {
            return self.expr(first);
        }
        let string_arg = matches!(
            n.arguments.first().and_then(Argument::as_expression),
            Some(Expression::StringLiteral(_))
        );
        let ctor = if last == "PublicKey" && string_arg {
            "from_str"
        } else {
            "new"
        };
        let args = self.exprs(&n.arguments);
        let callee = self.expr_of(ExprKind::Ident(format!("{path}::{ctor}")), n.callee.span());
        self.expr_of(
            ExprKind::Call {
                callee: Box::new(callee),
                args,
                options: Vec::new(),
            },
            span,
        )
    }

    fn macro_call(&self, name: &str, args: Vec<Expr>, span: Span) -> Expr {
        let callee = Expr {
            kind: ExprKind::Ident(name.to_string()),
            text: name.trim_end_matches('!').to_string(),
            pos: self.pos(span),
        };
        self.expr_of(
            ExprKind::Call {
                callee: Box::new(callee),
                args,
                options: Vec::new(),
            },
            span,
        )
    }

    fn assertion(&mut self, e: &Expression<'_>) -> Option<Expr> {
        let outer = e.without_parentheses();
        let outer_args: &[Argument<'_>] = match outer {
            Expression::CallExpression(c) => &c.arguments,
            _ => &[],
        };
        // The member names from the matcher inward, and what the chain starts
        // at: `expect(subject)`, or `assert` (`None`).
        let mut names: Vec<&str> = Vec::new();
        let mut cur = outer;
        let subject = loop {
            match cur {
                Expression::CallExpression(c) => match c.callee.without_parentheses() {
                    Expression::Identifier(id) if id.name.as_str() == "expect" => {
                        break Some(c.arguments.first().and_then(Argument::as_expression));
                    }
                    Expression::StaticMemberExpression(m)
                        if m.property.name.as_str() == "expect" =>
                    {
                        break Some(c.arguments.first().and_then(Argument::as_expression));
                    }
                    Expression::Identifier(id)
                        if id.name.as_str() == "assert" && names.is_empty() =>
                    {
                        break None;
                    }
                    Expression::StaticMemberExpression(m) => {
                        names.push(m.property.name.as_str());
                        if is_assert_root(&m.object) {
                            break None;
                        }
                        cur = &m.object;
                    }
                    _ => return None,
                },
                Expression::StaticMemberExpression(m) => {
                    names.push(m.property.name.as_str());
                    cur = &m.object;
                }
                _ => return None,
            }
        };
        let mut args = outer_args.iter().filter_map(Argument::as_expression);
        let style_expect = subject.is_some();
        let operands: Vec<&Expression<'_>> = match subject {
            Some(subject) => subject.into_iter().chain(args.next()).collect(),
            // `assert.x(..)` and `assert(..)` are calls; a bare `assert.x`
            // property is not an assertion.
            None if matches!(outer, Expression::CallExpression(_)) => args.take(2).collect(),
            None => return None,
        };
        let span = e.span();
        let method = names.first().copied().unwrap_or("assert");
        let negated = style_expect && names.contains(&"not");
        let lowered: Vec<Expr> = operands.iter().map(|x| self.expr(x)).collect();
        Some(
            match (comparison(method), truthiness(method), lowered.as_slice()) {
                (Some(op), _, [a, b]) => match if negated { negate(op) } else { op } {
                    "==" => self.macro_call("assert_eq!", lowered.clone(), span),
                    "!=" => self.macro_call("assert_ne!", lowered.clone(), span),
                    op => {
                        let cond = self.expr_of(
                            ExprKind::Binary(
                                Box::new(a.clone()),
                                op.to_string(),
                                Box::new(b.clone()),
                            ),
                            span,
                        );
                        self.macro_call("assert!", vec![cond], span)
                    }
                },
                (_, Some(truthy), [subject, ..]) => {
                    let cond = if truthy != negated {
                        subject.clone()
                    } else {
                        self.expr_of(
                            ExprKind::Unary("!".to_string(), Box::new(subject.clone())),
                            span,
                        )
                    };
                    self.macro_call("assert!", vec![cond], span)
                }
                _ if !style_expect && names.is_empty() => self.macro_call("assert!", lowered, span),
                _ => self.macro_call("assert_that!", lowered, span),
            },
        )
    }

    fn call(&mut self, c: &CallExpression<'_>, span: Span) -> Expr {
        let callee_span = c.callee.span();
        match c.callee.without_parentheses() {
            Expression::StaticMemberExpression(m) => {
                let prop = m.property.name.as_str();
                if matches!(&m.object, Expression::Identifier(id) if id.name.as_str() == "console")
                {
                    let args = self.exprs(&c.arguments);
                    return self.macro_call("println!", args, span);
                }
                if c.arguments.is_empty() && CONVERSIONS.contains(&prop) {
                    return self.expr(&m.object);
                }
                if let (Some(op), [arg]) = (comparison_method(prop), &c.arguments[..])
                    && let Some(arg) = arg.as_expression()
                {
                    let (l, r) = (self.expr(&m.object), self.expr(arg));
                    return self.expr_of(
                        ExprKind::Binary(Box::new(l), op.to_string(), Box::new(r)),
                        span,
                    );
                }
                let callee = match self.path_of(&m.object) {
                    Some(path) => self.expr_of(
                        ExprKind::Ident(format!("{path}::{}", snake(prop))),
                        callee_span,
                    ),
                    None => {
                        let base = self.expr(&m.object);
                        self.expr_of(ExprKind::Member(Box::new(base), snake(prop)), callee_span)
                    }
                };
                let args = self.exprs(&c.arguments);
                self.finish_call(callee, args, span)
            }
            Expression::Identifier(id) => {
                let name = id.name.as_str();
                if matches!(name, "BigInt" | "Number" | "String")
                    && let [arg] = &c.arguments[..]
                    && let Some(arg) = arg.as_expression()
                {
                    return self.expr(arg);
                }
                let mut args = self.exprs(&c.arguments);
                let name = snake(name);
                match name.as_str() {
                    "get_associated_token_address" | "get_associated_token_address_sync"
                        if args.len() >= 2 =>
                    {
                        args.swap(0, 1)
                    }
                    "start_anchor" => self.bankrun_entries(&mut args, 1, 2, "startAnchor"),
                    "start" if self.imported_from(id.name.as_str()).is_some_and(is_bankrun) => {
                        self.bankrun_entries(&mut args, 0, 1, "start")
                    }
                    _ => {}
                }
                let callee = self.expr_of(ExprKind::Ident(name), callee_span);
                self.finish_call(callee, args, span)
            }
            other => {
                let callee = self.expr(other);
                let args = self.exprs(&c.arguments);
                self.finish_call(callee, args, span)
            }
        }
    }

    fn bankrun_entries(
        &mut self,
        args: &mut [Expr],
        programs: usize,
        accounts: usize,
        callee: &str,
    ) {
        for (index, field_pair, method) in [
            (programs, ("programId", "name"), "add_program"),
            (accounts, ("address", "info"), "set_account"),
        ] {
            let Some(ExprKind::Array(items)) = args.get_mut(index).map(|a| &mut a.kind) else {
                continue;
            };
            for item in items.iter_mut() {
                let ExprKind::Call {
                    callee: ty,
                    options,
                    ..
                } = &item.kind
                else {
                    continue;
                };
                if !matches!(&ty.kind, ExprKind::Type(t) if t.is_empty()) {
                    continue;
                }
                let get = |k: &str| options.iter().find(|(n, _)| n == k).map(|(_, v)| v.clone());
                let (Some(first), Some(second)) = (get(field_pair.0), get(field_pair.1)) else {
                    continue;
                };
                let receiver = Expr {
                    kind: ExprKind::Ident("bankrun".to_string()),
                    text: String::new(),
                    pos: item.pos,
                };
                let member = Expr {
                    kind: ExprKind::Member(Box::new(receiver), method.to_string()),
                    text: callee.to_string(),
                    pos: item.pos,
                };
                item.kind = ExprKind::Call {
                    callee: Box::new(member),
                    args: vec![first, second],
                    options: Vec::new(),
                };
            }
        }
    }

    fn finish_call(&self, callee: Expr, args: Vec<Expr>, span: Span) -> Expr {
        self.expr_of(
            ExprKind::Call {
                callee: Box::new(callee),
                args,
                options: Vec::new(),
            },
            span,
        )
    }
}

fn is_assert_root(e: &Expression<'_>) -> bool {
    match e.without_parentheses() {
        Expression::Identifier(id) => id.name.as_str() == "assert",
        Expression::StaticMemberExpression(m) => m.property.name.as_str() == "assert",
        _ => false,
    }
}

fn required_module<'a>(e: &Expression<'a>) -> Option<&'a str> {
    let Expression::CallExpression(c) = e.without_parentheses() else {
        return None;
    };
    let Expression::Identifier(id) = &c.callee else {
        return None;
    };
    if id.name.as_str() != "require" {
        return None;
    }
    match c.arguments.first().and_then(Argument::as_expression) {
        Some(Expression::StringLiteral(s)) => Some(s.value.as_str()),
        _ => None,
    }
}

fn binding_names(p: &BindingPattern<'_>) -> Vec<String> {
    match p {
        BindingPattern::BindingIdentifier(id) => vec![id.name.as_str().to_string()],
        BindingPattern::ArrayPattern(a) => a
            .elements
            .iter()
            .map(|el| match el {
                Some(BindingPattern::BindingIdentifier(id)) => id.name.as_str().to_string(),
                _ => String::new(),
            })
            .collect(),
        BindingPattern::ObjectPattern(o) => o
            .properties
            .iter()
            .flat_map(|prop| binding_names(&prop.value))
            .collect(),
        BindingPattern::AssignmentPattern(a) => binding_names(&a.left),
    }
}

fn always_fails(s: &Statement<'_>) -> bool {
    match s {
        Statement::ThrowStatement(_) => true,
        Statement::BlockStatement(b) => b.body.iter().any(always_fails),
        Statement::ExpressionStatement(es) => match es.expression.without_parentheses() {
            Expression::CallExpression(c) => matches!(
                c.callee.without_parentheses(),
                Expression::StaticMemberExpression(m)
                    if m.property.name.as_str() == "fail" && is_fail_root(&m.object)
            ),
            _ => false,
        },
        _ => false,
    }
}

fn is_fail_root(e: &Expression<'_>) -> bool {
    matches!(e.without_parentheses(), Expression::Identifier(id) if matches!(id.name.as_str(), "assert" | "expect"))
}

#[cfg(test)]
mod tests {
    use super::*;

    const IMPORTS: &str = "import * as anchor from \"@coral-xyz/anchor\";\nimport { Keypair, PublicKey } from \"@solana/web3.js\";\nimport { assert, expect } from \"chai\";\n";

    fn parse(src: &str) -> File {
        let unit = parse_source("t.ts", &format!("{IMPORTS}{src}")).expect("a Solana file");
        assert!(unit.errors.is_empty(), "{:?}", unit.errors);
        unit.solana.unwrap()
    }

    fn calls(e: &Expr, out: &mut Vec<String>) {
        for c in e.children() {
            calls(c, out);
        }
        if let ExprKind::Call { callee, .. } = &e.kind {
            out.push(match &callee.kind {
                ExprKind::Member(_, m) => format!(".{m}"),
                ExprKind::Ident(n) => n.clone(),
                ExprKind::Type(n) => format!("{{{n}}}"),
                _ => "?".to_string(),
            });
        }
    }

    fn body_calls(f: &Function) -> Vec<String> {
        let mut out = Vec::new();
        for s in &f.body {
            match &s.kind {
                StmtKind::Expr(e) => calls(e, &mut out),
                StmtKind::Decl { init: Some(e), .. } | StmtKind::Return(Some(e)) => {
                    calls(e, &mut out)
                }
                _ => {}
            }
        }
        out
    }

    fn test<'f>(file: &'f File, name: &str) -> &'f Function {
        file.functions
            .iter()
            .find(|f| f.test && f.name == name)
            .unwrap()
    }

    #[test]
    fn called_names_are_snake_case() {
        for (camel, snake_case) in [
            ("setAccount", "set_account"),
            (
                "getAssociatedTokenAddressSync",
                "get_associated_token_address_sync",
            ),
            ("toBase58", "to_base58"),
            ("getATA", "get_ata"),
            ("rpc", "rpc"),
            ("TOKEN_PROGRAM_ID", "TOKEN_PROGRAM_ID"),
        ] {
            assert_eq!(snake(camel), snake_case);
        }
    }

    #[test]
    fn only_files_that_import_a_solana_package_are_read() {
        let hardhat = "import { ethers } from \"hardhat\";\nit(\"deploys\", async () => {});";
        assert!(parse_source("t.ts", hardhat).is_none());
        let required = "const anchor = require(\"@coral-xyz/anchor\");\nit(\"x\", () => {});";
        assert!(parse_source("t.js", required).is_some());
        assert!(is_script_path("tests/vault.ts") && is_script_path("tests/vault.mjs"));
        assert!(!is_script_path("types/vault.d.ts"));
    }

    #[test]
    fn a_file_that_does_not_parse_reports_where() {
        let src = format!("{IMPORTS}it(\"x\", () => {{ let = ; }});");
        let unit = parse_source("t.ts", &src).unwrap();
        assert_eq!(unit.errors.len(), 1, "{:?}", unit.errors);
        assert!(unit.errors[0].contains("line 4"), "{}", unit.errors[0]);
    }

    #[test]
    fn mocha_runs_hooks_and_earlier_tests_first() {
        let f = parse(
            r#"
            const provider = anchor.AnchorProvider.env();
            describe("vault", () => {
              const admin = Keypair.generate();
              beforeEach(async () => { await reset(); });
              before(async () => { await fund(admin); });
              it("is initialized", async () => { await init(); });
              it.skip("is skipped", async () => {});
              describe("exploit", () => {
                it("drains", async () => { await drain(); });
              });
              after(async () => { await cleanup(); });
            });
        "#,
        );
        let drains = test(&f, "drains");
        assert_eq!(drains.module, "vault > exploit");
        assert_eq!(drains.header, "it(\"drains\")");
        let order: Vec<(Vec<String>, bool)> = drains
            .before
            .iter()
            .map(|p| (body_calls(&f.functions[p.function]), p.setup))
            .collect();
        let calls = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(
            order,
            vec![
                (calls(&["anchor::AnchorProvider::env"]), true),
                (calls(&["Keypair::generate"]), true),
                (calls(&["fund"]), true),
                (calls(&["init"]), true),
                (calls(&["reset"]), true),
            ]
        );
        assert!(f.functions.iter().all(|x| x.name != "is skipped"));
    }

    #[test]
    fn calls_on_imports_are_paths_and_public_keys_are_pubkey() {
        let f = parse(
            r#"
            it("t", async () => {
              const kp = anchor.web3.Keypair.generate();
              const [vault] = PublicKey.findProgramAddressSync([], program.programId);
              const fixed = new PublicKey("11111111111111111111111111111111");
              await svm.setAccount(kp.publicKey, { lamports: 1n });
              const ata = getAssociatedTokenAddressSync(mint, owner);
              this.env.drainVault();
              console.log(await new BN(5).toNumber());
            });
        "#,
        );
        assert_eq!(
            body_calls(test(&f, "t")),
            vec![
                "anchor::web3::Keypair::generate",
                "PublicKey::find_program_address_sync",
                "PublicKey::from_str",
                ".pubkey",
                "{}",
                ".set_account",
                "get_associated_token_address_sync",
                ".drain_vault",
                "println!",
            ]
        );
        let StmtKind::Decl {
            init: Some(ata), ..
        } = &test(&f, "t").body[4].kind
        else {
            panic!()
        };
        let ExprKind::Call { args, .. } = &ata.kind else {
            panic!()
        };
        assert_eq!(args[0].text, "owner", "the owner comes first, as in Rust");
    }

    #[test]
    fn assertions_become_the_rust_macros() {
        let f = parse(
            r#"
            it("t", async () => {
              assert.equal(a, b);
              expect(a).to.deep.equal(b);
              expect(a).not.to.equal(b);
              assert.isAbove(after, before);
              expect(after).to.be.greaterThan(before);
              expect(after).toBeLessThanOrEqual(cap);
              assert(after.gt(before), "gained");
              expect(done).to.be.true;
              assert.isFalse(paused);
              await expect(tx).to.be.rejectedWith("Unauthorized");
              assert.fail("unreachable");
              if (balance < 1) throw new Error("no gain");
            });
        "#,
        );
        let shapes: Vec<String> = test(&f, "t")
            .body
            .iter()
            .map(|s| match &s.kind {
                StmtKind::Expr(Expr {
                    kind: ExprKind::Call { callee, args, .. },
                    ..
                }) => {
                    let args: Vec<String> = args
                        .iter()
                        .map(|a| match &a.kind {
                            ExprKind::Binary(l, op, r) => format!("{} {op} {}", l.text, r.text),
                            ExprKind::Unary(op, x) => format!("{op}{}", x.text),
                            _ => a.text.clone(),
                        })
                        .collect();
                    format!("{}({})", callee.as_ident().unwrap_or("?"), args.join(", "))
                }
                other => format!("{other:?}"),
            })
            .collect();
        assert_eq!(
            shapes,
            vec![
                "assert_eq!(a, b)",
                "assert_eq!(a, b)",
                "assert_ne!(a, b)",
                "assert!(after > before)",
                "assert!(after > before)",
                "assert!(after <= cap)",
                "assert!(after > before, \"gained\")",
                "assert!(done)",
                "assert!(!paused)",
                "assert_that!(tx, \"Unauthorized\")",
                "assert_that!(\"unreachable\")",
                "assert!(!balance < 1)",
            ]
        );
    }

    #[test]
    fn helpers_classes_and_arrow_functions_are_functions() {
        let f = parse(
            r#"
            async function sendAs(ix, signer, opts = {}) { await provider.sendAndConfirm(ix, [signer]); }
            const fundAll = async (...kps) => { for (const kp of kps) await airdrop(kp); };
            class TestEnv {
              svm = new LiteSVM();
              static async create() { return new TestEnv(); }
              drainVault(amount) { this.svm.sendTransaction(tx); }
            }
            it("t", async () => {});
        "#,
        );
        let got: Vec<String> = f
            .functions
            .iter()
            .filter(|x| !x.test && !x.hook)
            .map(|x| {
                let owner = x.owner.as_deref().unwrap_or("-");
                let kind = if x.method { "method" } else { "fn" };
                let rest = if x.variadic { "+rest" } else { "" };
                format!(
                    "{owner} {kind} {}({}/{}{rest})",
                    x.name,
                    x.required,
                    x.params.len()
                )
            })
            .collect();
        assert_eq!(
            got,
            vec![
                "- fn send_as(2/3)",
                "- fn fund_all(0/0+rest)",
                "TestEnv fn create(0/0)",
                "TestEnv method drain_vault(1/1)",
                "TestEnv fn new(0/0)",
            ]
        );
    }

    #[test]
    fn setup_titles() {
        for t in [
            "is initialized",
            "initializes the pool",
            "creates a market",
            "sets up",
            "funds the vault",
            "airdrop payer",
        ] {
            assert!(is_setup_title(t), "{t}");
        }
        for t in [
            "drains the vault",
            "steals funds via reentrancy",
            "attacker initializes a fake pool",
        ] {
            assert!(!is_setup_title(t), "{t}");
        }
    }

    fn is_setup_for_later(f: &File, name: &str) -> bool {
        let index = f
            .functions
            .iter()
            .position(|x| x.test && x.name == name)
            .expect("the test exists");
        f.functions
            .iter()
            .any(|x| x.before.iter().any(|p| p.function == index && p.setup))
    }

    #[test]
    fn instruction_words_are_matched_whole_not_as_substrings() {
        // A setup word as a whole word configures; a longer word that merely
        // contains it does not (`asset` is not `set`).
        assert!(instruction_configures("set_fee"));
        assert!(instruction_configures("initialize_market"));
        assert!(instruction_configures("update_oracle"));
        assert!(!instruction_configures("asset"));
        assert!(!instruction_configures("offset"));
        assert!(!instruction_configures("refund"));
        assert!(!instruction_configures("settle"));
        assert!(!instruction_configures("deposit_insecure"));
    }

    #[test]
    fn a_test_that_initializes_and_then_attacks_is_not_setup() {
        let f = parse(
            r#"
            describe("overflow", () => {
              it("wraps the balance", async () => {
                await program.methods.initialize(max).accounts({ vault }).rpc();
                await program.methods.depositInsecure(one).accounts({ vault }).rpc();
                expect(balance).to.equal(0);
              });
              it("rejects the overflow", async () => {
                await program.methods.depositSecure(one).accounts({ vault }).rpc();
              });
            });
            "#,
        );
        assert!(!is_setup_for_later(&f, "wraps the balance"));
    }

    #[test]
    fn a_test_whose_every_instruction_configures_is_still_setup() {
        let f = parse(
            r#"
            describe("overflow", () => {
              it("wraps the balance", async () => {
                await program.methods.initialize(max).accounts({ vault }).rpc();
                await program.methods.setFee(one).accounts({ vault }).rpc();
              });
              it("rejects the overflow", async () => {
                await program.methods.depositSecure(one).accounts({ vault }).rpc();
              });
            });
            "#,
        );
        assert!(is_setup_for_later(&f, "wraps the balance"));
    }

    #[test]
    fn a_title_that_says_exploit_is_never_setup() {
        // Every instruction configures, but the title says "Insecure": not setup.
        let f = parse(
            r#"
            describe("overflow", () => {
              it("Exploits arithmetic overflow (Insecure)", async () => {
                await program.methods.initialize(max).accounts({ vault }).rpc();
              });
              it("rejects", async () => {
                await program.methods.depositSecure(one).accounts({ vault }).rpc();
              });
            });
            "#,
        );
        assert!(!is_setup_for_later(
            &f,
            "Exploits arithmetic overflow (Insecure)"
        ));
    }

    #[test]
    fn the_guard_blanks_only_the_annotation_sigil() {
        for (src, want) in [
            ("/* #__PURE__ */ f()", "/*  __PURE__ */ f()"),
            ("/*@__PURE__*/f()", "/* __PURE__*/f()"),
            (
                "// #__NO_SIDE_EFFECTS__\nfunction f() {}",
                "//  __NO_SIDE_EFFECTS__\nfunction f() {}",
            ),
            (
                "/*\n\t @__NO_SIDE_EFFECTS__ */",
                "/*\n\t  __NO_SIDE_EFFECTS__ */",
            ),
            ("// #__PURE__KEY_x\na: 0", "//  __PURE__KEY_x\na: 0"),
        ] {
            let got = neutralize_annotations(src);
            assert!(matches!(got, Cow::Owned(_)), "{src:?}");
            assert_eq!(got, want, "{src:?}");
        }
        // Not annotations to oxc either: a line break after `//`, a JSDoc
        // block, a missing sigil, a missing trailing `__`.
        for src in [
            "//\n#__PURE__",
            "/** @__PURE__ */ f()",
            "/* __PURE__ */ f()",
            "/* #__PURE_ */ f()",
            "/* #__KEY__ */ 'a'",
            "const s = '#__PURE__';",
        ] {
            assert!(
                matches!(neutralize_annotations(src), Cow::Borrowed(s) if s == src),
                "{src:?}"
            );
        }
    }

    #[test]
    fn the_guard_changes_no_position_or_quote() {
        let body = "describe(\"v\", () => {\n  const admin = Keypair.generate();\n  it(\"drains\", async () => {\n    /* #__PURE__ */ await program.methods.setOracle(x).signers([admin]).rpc();\n    // @__NO_SIDE_EFFECTS__\n    const f = /* @__PURE__ */ anchor.web3.Keypair.generate();\n    assert.equal(f.publicKey.toBase58(), \"x\");\n  });\n});\n";
        let src = format!("{IMPORTS}{body}");
        assert_ne!(neutralize_annotations(&src), src.as_str());
        let with = parse_inner("t.ts", &src, true, true).expect("a Solana file");
        let without = parse_inner("t.ts", &src, true, false).expect("a Solana file");
        assert!(with.errors.is_empty(), "{:?}", with.errors);
        assert_eq!(format!("{with:?}"), format!("{without:?}"));
    }

    // ----- RG-A6: the import gate, fragment repair, mixed language -------

    #[test]
    fn an_import_less_fragment_with_solana_names_is_read() {
        let it_block = "it(\"x\", async () => {\n  const a = Keypair.generate();\n  await program.methods.withdraw().signers([a]).rpc();\n});\n";
        assert!(parse_source("t.ts", it_block).is_some());
        let bare =
            "const a = Keypair.generate();\nawait program.methods.deposit().signers([a]).rpc();\n";
        let unit = parse_source("t.ts", bare).expect("bare statements are read");
        let file = unit.solana.unwrap();
        assert!(file.functions.iter().any(|f| f.test), "read as one test");
    }

    #[test]
    fn the_relaxed_gate_still_skips_other_javascript() {
        for src in [
            // No Solana name.
            "it(\"adds\", () => { expect(add(1, 2)).to.equal(3); });\n",
            // Another chain's test stack, whatever names it uses.
            "import { ethers } from \"hardhat\";\nit(\"x\", async () => { await program.methods.a().rpc(); });\n",
            "const { ethers } = require(\"ethers\");\nit(\"x\", async () => { const k = Keypair.generate(); });\n",
            // Imports something, but has no top-level test.
            "import { program } from \"./utils\";\nexport const run = () => program.methods.a().rpc();\n",
        ] {
            assert!(parse_source("t.ts", src).is_none(), "{src}");
        }
    }

    #[test]
    fn a_value_imported_from_the_suites_module_is_a_method_chain() {
        let src = "import { program } from \"./utils\";\nimport * as h from \"./helpers\";\nit(\"x\", async () => {\n  await program.methods.withdraw().rpc();\n  h.fund();\n});\n";
        let file = parse_source("t.ts", src).unwrap().solana.unwrap();
        let names = body_calls(test(&file, "x"));
        assert!(names.iter().any(|n| n == ".rpc"), "{names:?}");
        assert!(names.iter().any(|n| n == ".withdraw"), "{names:?}");
        // A namespace import stays a path.
        assert!(names.iter().any(|n| n == "h::fund"), "{names:?}");
    }

    #[test]
    fn elisions_are_blanked_and_spreads_kept() {
        let src =
            "f({ a, ... }); g(...); h([...]);\n  ...\nk({ ...rest }); m(...args);\n  \u{2026}\n";
        let out = blank_elisions(src).expect("elisions found");
        assert_eq!(out.len(), src.len());
        assert_eq!(
            out,
            "f({ a,     }); g(   ); h([   ]);\n     \nk({ ...rest }); m(...args);\n     \n"
        );
        assert!(blank_elisions("f(...xs);\n").is_none());
    }

    #[test]
    fn diff_marks_are_blanked_keeping_offsets() {
        let src = "@@ -1,2 +1,3 @@\n a();\n-b();\n+c();\n++d();\r\n+e();\n";
        let out = blank_diff_marks(src).unwrap();
        assert_eq!(out.len(), src.len());
        assert_eq!(
            out,
            "               \n a();\n     \n c();\n  d();\r\n e();\n"
        );
        // One `+` line is not a diff.
        assert!(blank_diff_marks("+x;\ny;\n").is_none());
    }

    #[test]
    fn two_added_lines_are_a_diff_and_file_headers_are_blanked_whole() {
        // Exactly two `+` lines is the threshold.
        assert_eq!(
            blank_diff_marks("+a;\n+b;\n").as_deref(),
            Some(" a;\n b;\n")
        );
        // `+++ ` and `--- ` file headers, a hunk header and `diff --git` are
        // blanked whole; a `+++ ` header is not read as an added line.
        let src = "diff --git a/x.ts b/x.ts\n--- a/x.ts\n+++ b/x.ts\n@@ -1 +1,2 @@\n+c();\n+d();\n";
        let out = blank_diff_marks(src).unwrap();
        let blank = |s: &str| " ".repeat(s.len());
        let want = format!(
            "{}\n{}\n{}\n{}\n c();\n d();\n",
            blank("diff --git a/x.ts b/x.ts"),
            blank("--- a/x.ts"),
            blank("+++ b/x.ts"),
            blank("@@ -1 +1,2 @@")
        );
        assert_eq!(out, want);
    }

    #[test]
    fn a_repair_is_kept_only_when_it_parses_cleanly() {
        let elided = "it(\"x\", async () => {\n  await program.methods.a().accounts({ u, ... }).rpc();\n});\n";
        let unit = parse_fragment("t.ts", elided).unwrap();
        assert!(unit.errors.is_empty(), "{:?}", unit.errors);
        // The original text and positions are kept.
        assert_eq!(unit.source, elided);
        let broken = "it(\"x\", async () => {\n  await f({ u, ... }).rpc(;\n});\n";
        let unit = parse_fragment("t.ts", broken).unwrap();
        assert!(!unit.errors.is_empty());
        // A file that parses is never rewritten.
        assert!(repair_fragment("const a = 1;\n", SourceType::ts(), true).is_none());
    }

    #[test]
    fn a_repaired_annotation_is_guarded_again() {
        // Blanking `...` brings `/*` next to `#__PURE__`; the guard reruns on
        // the candidate, so a debug build does not panic.
        let src = "it(\"x\", async () => { f({ a, ... }); /*\n+#__PURE__*/\n+:\n+ g(); });\n";
        let _ = parse_fragment("t.ts", src);
    }

    #[test]
    fn rust_saved_as_typescript_names_the_language() {
        let unit = parse_source("t.ts", "#[test]\nfn t() { let k = Keypair::new(); }\n").unwrap();
        assert!(
            unit.errors[0].contains("reads as Rust, not TypeScript"),
            "{:?}",
            unit.errors
        );
        let unit = parse_fragment("t.ts", "it(\"x\", () => { f(; });\n").unwrap();
        assert!(!unit.errors[0].contains("reads as"), "{:?}", unit.errors);
    }
}
