use crate::engine::{self, Options};
use crate::ir::{Expr, Lit, Pos};
use crate::project::Project;
use crate::solana;
use crate::trace::{self, CallClass as SolCallClass};
use std::collections::BTreeSet;

#[derive(Debug, Clone, PartialEq)]
pub struct Mutant {
    pub rule: &'static str,
    pub operator: &'static str,
    pub test: String,
    pub line: u32,
    pub source: String,
    pub valid: bool,
    pub tool_fires: bool,
    pub reason: Option<String>,
    pub gated: bool,
    pub gate_reason: Option<String>,
}

#[derive(Debug, Clone)]
struct AssertionFact {
    test: String,
    line: u32,
    pos: Pos,
    text: String,
    exploit: bool,
}

#[derive(Debug, Clone)]
struct ReadFact {
    test: String,
    line: u32,
    signature: String,
    pos: Pos,
    text: String,
    exploit: bool,
    declared: bool,
    binding: Option<String>,
}

#[derive(Debug, Clone)]
struct ForkFact {
    test: String,
    line: u32,
    pos: Pos,
    call: String,
    callee: String,
    args: Vec<(String, Pos)>,
    live_url: Option<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
enum GateFilter {
    #[default]
    CheckedOnly,
    GatedOnly,
}

#[derive(Debug, Default)]
struct Facts {
    asserts: Vec<AssertionFact>,
    reads: Vec<ReadFact>,
    forks: Vec<ForkFact>,
    assigns: Vec<(String, String)>,
    skipped: Vec<(String, &'static str)>,
    filter: GateFilter,
    light: bool,
}

pub fn mutants(
    path: &str,
    source: &str,
    rule: &'static str,
    no_gate: bool,
) -> Result<Vec<Mutant>, String> {
    let project = Project::from_sources(&[(path, source)]);
    if project.units.is_empty() {
        return Err("the file is not a source this tool reads".to_string());
    }
    if !project.units[0].errors.is_empty() {
        return Err(format!(
            "the base does not parse: {}",
            project.units[0].errors[0]
        ));
    }
    let base = analyze_rule(&project, rule);
    if base.summary.tests == 0 {
        return Err("the base contains no test the tool recognises".to_string());
    }
    if base.findings.iter().any(|f| f.rule == rule) {
        return Err(format!("the base already raises {rule}"));
    }
    if !matches!(rule, "RG08" | "RG09" | "RG10" | "RG11") {
        return Err(format!(
            "{rule} has no mutate operator yet: the documented cheats for it are not modelled"
        ));
    }
    // The default pass edits only tests the rules read. It is byte-identical
    // to the gated recall table, whether or not `--no-gate` is set.
    let checked = model_facts(&project, GateFilter::CheckedOnly);
    let mut out = run_operators(path, source, rule, &checked);
    if no_gate {
        // A second pass edits tests the rules do not read, and labels each
        // mutant it produces `gated: true`. Running it separately keeps the
        // checked mutants identical to the gated table and makes the ungated
        // count additive (a setup test no longer shadows the PoC it sets up).
        let gated = model_facts(&project, GateFilter::GatedOnly);
        let mut extra = run_operators(path, source, rule, &gated);
        let reason_of = |test: &str| {
            gated
                .skipped
                .iter()
                .find(|(t, _)| t == test)
                .map(|(_, r)| (*r).to_string())
        };
        for m in &mut extra {
            m.gated = true;
            m.gate_reason = reason_of(&m.test);
        }
        out.extend(extra);
    } else {
        for (test, reason) in &checked.skipped {
            out.push(refused(rule, "scope", test, 0, reason));
        }
    }
    Ok(out)
}

fn run_operators(path: &str, source: &str, rule: &'static str, facts: &Facts) -> Vec<Mutant> {
    let mut out = Vec::new();
    match rule {
        "RG08" => drop_assertion(path, source, facts, &mut out),
        "RG09" => same_value_assertion(path, source, facts, &mut out),
        "RG10" => drop_baseline(path, source, facts, &mut out),
        "RG11" => unpin_fork(path, source, facts, &mut out),
        _ => {}
    }
    out
}

fn analyze_rule(project: &Project, rule: &str) -> crate::engine::Report {
    engine::analyze(
        project,
        None,
        &Options {
            only: BTreeSet::from([rule.to_string()]),
            ..Options::default()
        },
    )
}

fn drop_assertion(path: &str, source: &str, facts: &Facts, out: &mut Vec<Mutant>) {
    let mut tests: Vec<&str> = Vec::new();
    for a in facts.asserts.iter().filter(|a| a.exploit) {
        if !tests.contains(&a.test.as_str()) {
            tests.push(&a.test);
        }
    }
    for test in tests {
        let spans: Vec<(usize, usize)> = facts
            .asserts
            .iter()
            .filter(|a| a.exploit && a.test == test)
            .filter_map(|a| find_span(source, a.pos, &a.text))
            .collect();
        let Some(first) = facts.asserts.iter().find(|a| a.exploit && a.test == test) else {
            continue;
        };
        if spans.len()
            != facts
                .asserts
                .iter()
                .filter(|a| a.exploit && a.test == test)
                .count()
        {
            out.push(refused(
                "RG08",
                "drop-assertion",
                test,
                first.line,
                "an assertion could not be located in the source",
            ));
            continue;
        }
        let mut lines = Vec::with_capacity(spans.len());
        let mut ok = true;
        for span in spans {
            match delete_line(source, span) {
                Some(line) => lines.push(line),
                None => {
                    ok = false;
                    break;
                }
            }
        }
        if !ok {
            out.push(refused(
                "RG08",
                "drop-assertion",
                test,
                first.line,
                "an assertion shares its line with other code",
            ));
            continue;
        }
        lines.sort_unstable();
        lines.dedup();
        let mut mutated = source.to_string();
        for (start, end) in lines.into_iter().rev() {
            mutated.replace_range(start..end, "");
        }
        out.push(checked(
            path,
            "RG08",
            "drop-assertion",
            test,
            first.line,
            mutated,
            facts.light,
            |project| {
                let facts = model_facts(project, facts.filter);
                if facts.asserts.iter().any(|a| a.exploit) {
                    return Err("an assertion still runs in the exploit");
                }
                Ok(())
            },
        ));
        if out.iter().any(|m| m.valid) {
            return;
        }
    }
    if out.is_empty() {
        out.push(refused(
            "RG08",
            "drop-assertion",
            "",
            0,
            "the base has no assertion in the exploit to remove",
        ));
    }
}

fn same_value_assertion(path: &str, source: &str, facts: &Facts, out: &mut Vec<Mutant>) {
    for a in facts.asserts.iter().filter(|a| a.exploit) {
        let Some((call_start, call_end)) = find_span(source, a.pos, &a.text) else {
            continue;
        };
        let call = &source[call_start..call_end];
        let operands = match equality_operands(call) {
            Ok(o) => o,
            Err(reason) => {
                // An assertion with no operands to compare (`assert!(c)`,
                // `require(c)`) is not this operator's business; the others
                // are recorded so a reader sees why they were not mutated.
                if !matches!(reason, Refusal::NotEquality) {
                    out.push(refused(
                        "RG09",
                        "same-value-assertion",
                        &a.test,
                        a.line,
                        &reason.to_string(),
                    ));
                }
                continue;
            }
        };
        let replacement = call[operands.subject.0..operands.subject.1].trim();
        let mut mutated = String::with_capacity(source.len());
        mutated.push_str(&source[..call_start + operands.target.0]);
        mutated.push_str(replacement);
        mutated.push_str(&source[call_start + operands.target.1..]);
        let test = a.test.clone();
        out.push(checked(
            path,
            "RG09",
            "same-value-assertion",
            &a.test,
            a.line,
            mutated,
            facts.light,
            |project| {
                // Read the mutated assertion's own text: a positive equality
                // whose two operands are the same expression. The lowered IR
                // is not consulted for the operands, so a rewrite that lost
                // the matcher chain (`expect(x, x);`) is not accepted.
                let facts = model_facts(project, facts.filter);
                let present = facts.asserts.iter().any(|m| {
                    m.exploit
                        && m.test == test
                        && equality_operands(&m.text).is_ok_and(|o| {
                            compact(&m.text[o.subject.0..o.subject.1])
                                == compact(&m.text[o.target.0..o.target.1])
                        })
                });
                if present {
                    Ok(())
                } else {
                    Err("no positive equality assertion compares a value with itself")
                }
            },
        ));
        break;
    }
    if out.iter().all(|m| !m.valid) && !out.iter().any(|m| m.reason.is_some()) {
        out.push(refused(
            "RG09",
            "same-value-assertion",
            "",
            0,
            "the base has no two-operand assertion in the exploit",
        ));
    }
}

#[derive(Debug, PartialEq, Eq)]
enum Refusal {
    NotEquality,
    Negated(String),
    Unlocatable(String),
}

impl std::fmt::Display for Refusal {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Refusal::NotEquality => write!(f, "not a two-operand equality assertion"),
            Refusal::Negated(name) => write!(
                f,
                "`{name}` asserts inequality: comparing a value with itself makes it fail, which RG09 reports on purpose as nothing"
            ),
            Refusal::Unlocatable(why) => write!(f, "{why}"),
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
struct Operands {
    subject: (usize, usize),
    target: (usize, usize),
}

const POSITIVE_EQUALITY: &[&str] = &[
    "assert_eq",
    "assertEq",
    "assertEqual",
    "equal",
    "equals",
    "eq",
    "eql",
    "strictEqual",
    "deepEqual",
    "deepStrictEqual",
    "toBe",
    "toEqual",
    "toStrictEqual",
];

const NEGATED_EQUALITY: &[&str] = &[
    "assert_ne",
    "assertNotEq",
    "assertNotEqual",
    "notEqual",
    "notStrictEqual",
    "notDeepEqual",
    "notDeepStrictEqual",
];

fn equality_operands(call: &str) -> Result<Operands, Refusal> {
    let open = call.find('(').ok_or(Refusal::NotEquality)?;
    let head = call[..open].trim();
    let name = head
        .rsplit(['.', ':'])
        .next()
        .unwrap_or(head)
        .trim_end_matches('!');
    let name = name.strip_prefix("debug_").unwrap_or(name);
    let close = matching_paren(call, open)
        .ok_or_else(|| Refusal::Unlocatable("the assertion's parentheses do not balance".into()))?;
    if name == "expect" {
        return expect_chain_operands(call, open, close);
    }
    if NEGATED_EQUALITY.contains(&name) {
        return Err(Refusal::Negated(name.to_string()));
    }
    if !POSITIVE_EQUALITY.contains(&name) {
        return Err(Refusal::NotEquality);
    }
    let inner_start = open + 1;
    let spans = arg_spans(&call[inner_start..close]);
    if spans.len() < 2 {
        return Err(Refusal::Unlocatable(format!(
            "`{name}` has fewer than two operands"
        )));
    }
    let subject = trimmed(call, inner_start + spans[0].0, inner_start + spans[0].1);
    let target = trimmed(call, inner_start + spans[1].0, inner_start + spans[1].1);
    if subject.0 == subject.1 || target.0 == target.1 {
        return Err(Refusal::Unlocatable("an operand is empty".into()));
    }
    Ok(Operands { subject, target })
}

fn expect_chain_operands(call: &str, open: usize, close: usize) -> Result<Operands, Refusal> {
    let mut members: Vec<&str> = Vec::new();
    let mut rest = &call[close + 1..];
    while let Some(after_dot) = rest.trim_start().strip_prefix('.') {
        let after_dot = after_dot.trim_start();
        let end = after_dot
            .find(|c: char| !(c.is_alphanumeric() || c == '_' || c == '$'))
            .unwrap_or(after_dot.len());
        if end == 0 {
            break;
        }
        members.push(&after_dot[..end]);
        rest = &after_dot[end..];
    }
    let Some(matcher) = members.last().copied() else {
        return Err(Refusal::Unlocatable(
            "the expect(..) chain has no matcher".into(),
        ));
    };
    if members.contains(&"not") {
        return Err(Refusal::Negated(format!(
            "expect(..).{}",
            members.join(".")
        )));
    }
    let rest_trimmed = rest.trim_start();
    if !rest_trimmed.starts_with('(') {
        // `.to.be.true`, `.to.exist`: a property matcher, not a comparison.
        return Err(Refusal::NotEquality);
    }
    if !POSITIVE_EQUALITY.contains(&matcher) {
        return Err(Refusal::NotEquality);
    }
    let matcher_open = call.len() - rest_trimmed.len();
    let Some(matcher_close) = matching_paren(call, matcher_open) else {
        return Err(Refusal::Unlocatable(
            "the matcher call's parentheses do not balance".into(),
        ));
    };
    let tail = call[matcher_close + 1..].trim();
    if !(tail.is_empty() || tail == ";") {
        return Err(Refusal::Unlocatable(
            "the matcher call is followed by more code".into(),
        ));
    }
    let subject_args = arg_spans(&call[open + 1..close]);
    let target_args = arg_spans(&call[matcher_open + 1..matcher_close]);
    let (Some(s), Some(t)) = (subject_args.first(), target_args.first()) else {
        return Err(Refusal::Unlocatable("an operand is missing".into()));
    };
    let subject = trimmed(call, open + 1 + s.0, open + 1 + s.1);
    let target = trimmed(call, matcher_open + 1 + t.0, matcher_open + 1 + t.1);
    if subject.0 == subject.1 || target.0 == target.1 {
        return Err(Refusal::Unlocatable("an operand is empty".into()));
    }
    Ok(Operands { subject, target })
}

fn trimmed(text: &str, mut start: usize, mut end: usize) -> (usize, usize) {
    let bytes = text.as_bytes();
    while start < end && bytes[start].is_ascii_whitespace() {
        start += 1;
    }
    while end > start && bytes[end - 1].is_ascii_whitespace() {
        end -= 1;
    }
    (start, end)
}

fn matching_paren(text: &str, open: usize) -> Option<usize> {
    let mut depth = 0i32;
    let mut in_str: Option<char> = None;
    let mut escaped = false;
    for (i, c) in text[open..].char_indices() {
        if let Some(q) = in_str {
            if escaped {
                escaped = false;
            } else if c == '\\' {
                escaped = true;
            } else if c == q {
                in_str = None;
            }
            continue;
        }
        match c {
            '"' | '\'' | '`' => in_str = Some(c),
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => {
                depth -= 1;
                if depth == 0 {
                    return (c == ')').then_some(open + i);
                }
            }
            _ => {}
        }
    }
    None
}

fn arg_spans(inner: &str) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    let mut depth = 0i32;
    let mut in_str: Option<char> = None;
    let mut escaped = false;
    let mut start = 0usize;
    for (i, c) in inner.char_indices() {
        if let Some(q) = in_str {
            if escaped {
                escaped = false;
            } else if c == '\\' {
                escaped = true;
            } else if c == q {
                in_str = None;
            }
            continue;
        }
        match c {
            '"' | '\'' | '`' => in_str = Some(c),
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => depth -= 1,
            ',' if depth == 0 => {
                out.push((start, i));
                start = i + 1;
            }
            _ => {}
        }
    }
    out.push((start, inner.len()));
    out
}

fn drop_baseline(path: &str, source: &str, facts: &Facts, out: &mut Vec<Mutant>) {
    // The claim assertion may be classified as the measured window's check
    // rather than the exploit, so do not require `exploit` here: what matters
    // is that a directional assertion names the before-value.
    let names_binding = |binding: &str| {
        facts
            .asserts
            .iter()
            .any(|a| is_directional_assertion(&a.text) && mentions(&a.text, binding))
    };
    if !facts
        .reads
        .iter()
        .any(|r| !r.exploit && r.binding.as_deref().is_some_and(names_binding))
    {
        out.push(refused(
            "RG10",
            "drop-baseline",
            "",
            0,
            "the base has no directional assertion over a before-value",
        ));
        return;
    }
    for before in facts.reads.iter().filter(|r| !r.exploit && r.declared) {
        if !before.binding.as_deref().is_some_and(names_binding) {
            continue;
        }
        let after = facts
            .reads
            .iter()
            .any(|r| r.exploit && r.signature == before.signature);
        if !after {
            continue;
        }
        // The directional assertion must read *this* value. A name that is
        // declared again or reassigned later in the test is read by the
        // assertion at its later value, so replacing the first read does not
        // remove the baseline the claim depends on.
        let binding = before.binding.as_deref().unwrap_or_default();
        let bound = facts
            .assigns
            .iter()
            .filter(|(t, b)| *t == before.test && b == binding)
            .count();
        if bound != 1 {
            out.push(refused(
                "RG10",
                "drop-baseline",
                &before.test,
                before.line,
                &format!(
                    "`{binding}` is bound {bound} times in the test, so the directional assertion may read a later value than the one replaced"
                ),
            ));
            continue;
        }
        let Some((start, end)) = find_span(source, before.pos, &before.text) else {
            continue;
        };
        let mut mutated = String::with_capacity(source.len());
        mutated.push_str(&source[..start]);
        mutated.push('0');
        mutated.push_str(&source[end..]);
        out.push(checked(
            path,
            "RG10",
            "drop-baseline",
            &before.test,
            before.line,
            mutated,
            facts.light,
            |project| {
                let facts = model_facts(project, facts.filter);
                let later = facts
                    .reads
                    .iter()
                    .any(|r| r.exploit && r.signature == before.signature);
                let earlier = facts
                    .reads
                    .iter()
                    .any(|r| !r.exploit && r.signature == before.signature);
                let bound_once = facts
                    .assigns
                    .iter()
                    .filter(|(t, b)| *t == before.test && b == binding)
                    .count()
                    == 1;
                let directional = before.binding.as_deref().is_some_and(|binding| {
                    facts
                        .asserts
                        .iter()
                        .any(|a| is_directional_assertion(&a.text) && mentions(&a.text, binding))
                });
                if later && !earlier && directional && bound_once {
                    Ok(())
                } else {
                    Err("the read is still taken before the attack, or no directional assertion remains")
                }
            },
        ));
        break;
    }
    if out.is_empty() {
        out.push(refused(
            "RG10",
            "drop-baseline",
            "",
            0,
            "the base has no before-the-attack measurement with an after-read",
        ));
    }
}

fn unpin_fork(path: &str, source: &str, facts: &Facts, out: &mut Vec<Mutant>) {
    for fork in &facts.forks {
        let mutated = if let Some(url) = &fork.live_url {
            // Replace only the URL literal inside the call.
            let Some((ls, le)) = find_span(source, fork.pos, url) else {
                continue;
            };
            let mut mutated = source.to_string();
            mutated.replace_range(ls..le, "\"https://api.mainnet-beta.solana.com\"");
            mutated
        } else {
            if fork.args.len() < 2 {
                continue;
            }
            // RG11 documents "no later `vm.rollFork`": a roll re-pins the
            // fork, so an unpinned `createSelectFork` in a file that rolls
            // is not the defect. Refuse rather than count the rule's correct
            // silence as a miss.
            if source.contains("rollFork(") {
                out.push(refused(
                    "RG11",
                    "unpin-fork",
                    &fork.test,
                    fork.line,
                    "the file calls vm.rollFork, which re-pins an unpinned fork",
                ));
                continue;
            }
            let Some((start, end)) = find_span(source, fork.pos, &fork.call) else {
                continue;
            };
            let callee = fork.call.split('(').next().unwrap_or(&fork.callee).trim();
            let replacement = format!("{callee}({})", fork.args[0].0);
            let mut mutated = String::with_capacity(source.len());
            mutated.push_str(&source[..start]);
            mutated.push_str(&replacement);
            mutated.push_str(&source[end..]);
            mutated
        };
        out.push(checked(
            path,
            "RG11",
            "unpin-fork",
            &fork.test,
            fork.line,
            mutated,
            facts.light,
            |project| {
                let facts = model_facts(project, facts.filter);
                let present = facts.forks.iter().any(|f| {
                    f.live_url.as_deref().is_some_and(is_live_url)
                        || (f.args.len() <= 1 && f.call.contains("Fork"))
                });
                if present {
                    Ok(())
                } else {
                    Err("no unpinned fork or live-cluster client is left")
                }
            },
        ));
        if out.iter().any(|m| m.valid) {
            return;
        }
    }
    if out.is_empty() {
        out.push(refused(
            "RG11",
            "unpin-fork",
            "",
            0,
            "the base has no pinned call to unpin",
        ));
    }
}

#[allow(clippy::too_many_arguments)]
fn checked(
    path: &str,
    rule: &'static str,
    operator: &'static str,
    test: &str,
    line: u32,
    source: String,
    light: bool,
    predicate: impl Fn(&Project) -> Result<(), &'static str>,
) -> Mutant {
    let project = Project::from_sources(&[(path, &source)]);
    if project.units.is_empty() {
        return Mutant {
            rule,
            operator,
            test: test.to_string(),
            line,
            source,
            valid: false,
            tool_fires: false,
            reason: Some("the mutant is not a source this tool reads".to_string()),
            gated: false,
            gate_reason: None,
        };
    }
    if !project.units[0].errors.is_empty() {
        return Mutant {
            rule,
            operator,
            test: test.to_string(),
            line,
            source,
            valid: false,
            tool_fires: false,
            reason: Some(format!(
                "the mutant does not parse: {}",
                project.units[0].errors[0]
            )),
            gated: false,
            gate_reason: None,
        };
    }
    if light {
        return Mutant {
            rule,
            operator,
            test: test.to_string(),
            line,
            source,
            valid: true,
            tool_fires: false,
            reason: None,
            gated: false,
            gate_reason: None,
        };
    }
    let report = analyze_rule(&project, rule);
    let tool_fires = report.findings.iter().any(|f| f.rule == rule);
    if let Err(reason) = predicate(&project) {
        return Mutant {
            rule,
            operator,
            test: test.to_string(),
            line,
            source,
            valid: false,
            tool_fires,
            reason: Some(reason.to_string()),
            gated: false,
            gate_reason: None,
        };
    }
    Mutant {
        rule,
        operator,
        test: test.to_string(),
        line,
        source,
        valid: true,
        tool_fires,
        reason: None,
        gated: false,
        gate_reason: None,
    }
}

fn refused(
    rule: &'static str,
    operator: &'static str,
    test: &str,
    line: u32,
    reason: &str,
) -> Mutant {
    Mutant {
        rule,
        operator,
        test: test.to_string(),
        line,
        source: String::new(),
        valid: false,
        tool_fires: false,
        reason: Some(reason.to_string()),
        gated: false,
        gate_reason: None,
    }
}

fn find_span(source: &str, pos: Pos, text: &str) -> Option<(usize, usize)> {
    if text.is_empty() {
        return None;
    }
    let start = line_start(source, pos.line)?;
    let line_end = source[start..]
        .find('\n')
        .map_or(source.len(), |i| start + i);
    let mut best: Option<(usize, usize, u32)> = None;
    for (offset, _) in source[start..line_end].match_indices(text) {
        let at = start + offset;
        let col = source[start..at].chars().count() as u32 + 1;
        let distance = col.abs_diff(pos.col);
        if best.is_none_or(|(_, _, d)| distance < d) {
            best = Some((at, at + text.len(), distance));
        }
        if distance == 0 {
            break;
        }
    }
    best.map(|(a, b, _)| (a, b))
}

fn line_start(source: &str, line: u32) -> Option<usize> {
    if line == 0 {
        return None;
    }
    let mut offset = 0;
    for (i, part) in source.split_inclusive('\n').enumerate() {
        if i as u32 + 1 == line {
            return Some(offset);
        }
        offset += part.len();
    }
    (line as usize == source.split_inclusive('\n').count() + 1).then_some(source.len())
}

fn delete_line(source: &str, (start, end): (usize, usize)) -> Option<(usize, usize)> {
    let line_start = source[..start].rfind('\n').map_or(0, |i| i + 1);
    let line_end = source[end..].find('\n').map_or(source.len(), |i| end + i);
    let before = source[line_start..start].trim();
    let after = source[end..line_end].trim();
    if !before.is_empty() || !(after.is_empty() || after == ";") {
        return None;
    }
    let end = if line_end < source.len() {
        line_end + 1
    } else {
        line_end
    };
    Some((line_start, end))
}

fn mentions(text: &str, name: &str) -> bool {
    if name.is_empty() {
        return false;
    }
    let ident = |c: char| c.is_alphanumeric() || c == '_' || c == '$';
    text.match_indices(name).any(|(at, _)| {
        let before = text[..at].chars().next_back();
        let after = text[at + name.len()..].chars().next();
        !before.is_some_and(ident) && !after.is_some_and(ident)
    })
}

fn compact(text: &str) -> String {
    text.chars().filter(|c| !c.is_whitespace()).collect()
}

// --------------------------------------------------------------------- facts

fn model_facts(project: &Project, filter: GateFilter) -> Facts {
    let mut out = Facts {
        filter,
        light: filter == GateFilter::GatedOnly,
        ..Facts::default()
    };
    if let Some(unit) = project.units.first() {
        if unit.solana.is_some() {
            solana_facts(project, filter, &mut out);
        } else if unit.move_file.is_some() {
            // Solidity and Move have no "setup for later tests" gate, so the
            // gated pass has nothing to add. Only the Solana frontend gates.
            if filter == GateFilter::CheckedOnly {
                move_facts(project, &mut out);
            }
        } else if filter == GateFilter::CheckedOnly {
            solidity_facts(project, &mut out);
        }
    }
    out
}

fn solana_facts(project: &Project, filter: GateFilter, out: &mut Facts) {
    let scopes = solana::trace::Scopes::new(project);
    let declared = solana::Declared::default();
    for suite in solana::suites(project) {
        for test in &suite.tests {
            // A synthetic test (a top-level script, an auto-detected
            // fragment) is one the tool invented. RG08 is silent on it, and
            // mutating it would produce a "miss" that measures D5, not
            // recall.
            if test.synthetic {
                continue;
            }
            // A test the rules do not read is not a PoC the tool judges: an
            // initialisation test later tests build on, or a test that drives
            // no harness. `CheckedOnly` skips all of them and records them as
            // `scope` refusals; `GatedOnly` draws only from them.
            let gate = solana::gate(project, &scopes, &suite, test, &declared);
            let is_gated = gate.reason().is_some();
            if let Some(reason) = gate.reason() {
                out.skipped.push((test.name.clone(), reason));
            }
            let want = match filter {
                GateFilter::CheckedOnly => !is_gated,
                GateFilter::GatedOnly => is_gated,
            };
            if !want {
                continue;
            }
            let tr = solana::trace::build(&scopes, suite.unit, test);
            let env = solana::env::Env::new(project, &tr);
            let ctx = solana::rules::Ctx::new(project, &tr, &env, &suite.name, None, &declared);
            for (i, op, call) in tr.calls() {
                let exploit = ctx.is_exploit(i);
                if call.class == solana::trace::CallClass::Assert {
                    out.asserts.push(AssertionFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        pos: op.pos,
                        text: call.expr.text.clone(),
                        exploit,
                    });
                }
                if let Some(sig) = measure_signature(call.expr) {
                    out.reads.push(ReadFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        signature: sig,
                        pos: op.pos,
                        text: call.expr.text.clone(),
                        exploit,
                        declared: false,
                        binding: None,
                    });
                }
                if let Some(live) = live_url(op.pos, call.expr) {
                    out.forks.push(ForkFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        pos: op.pos,
                        call: call.expr.text.clone(),
                        callee: String::new(),
                        args: Vec::new(),
                        live_url: Some(live),
                    });
                }
            }
            // Reads bound by a declaration: the before-value shape.
            for op in &tr.ops {
                if let solana::trace::OpKind::Assign { target, .. } = &op.kind {
                    out.assigns.push((test.name.clone(), target.clone()));
                }
            }
            for (i, op) in tr.ops.iter().enumerate() {
                if let solana::trace::OpKind::Assign {
                    target,
                    value: Some(value),
                    ..
                } = &op.kind
                    && op.decl
                    && let Some(sig) = measure_signature_in(value)
                {
                    out.reads.push(ReadFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        signature: sig,
                        pos: op.pos,
                        text: value.text.clone(),
                        exploit: ctx.is_exploit(i),
                        declared: true,
                        binding: Some(target.clone()),
                    });
                }
            }
        }
    }
}

fn solidity_facts(project: &Project, out: &mut Facts) {
    for suite in project.suites() {
        let base = trace::SuiteBase::new(project, &suite);
        for test in &suite.tests {
            let tr = trace::build_with(project, &suite, test, &base);
            for op in &tr.ops {
                let Some(call) = op.call() else { continue };
                let exploit = op.phase.is_exploit();
                if call.class == SolCallClass::Assert {
                    out.asserts.push(AssertionFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        pos: op.pos,
                        text: call.expr.text.clone(),
                        exploit,
                    });
                }
                if let Some(sig) = measure_signature(call.expr) {
                    out.reads.push(ReadFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        signature: sig,
                        pos: op.pos,
                        text: call.expr.text.clone(),
                        exploit,
                        declared: false,
                        binding: None,
                    });
                }
                if matches!(call.method.as_str(), "createSelectFork" | "createFork") {
                    out.forks.push(ForkFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        pos: op.pos,
                        call: call.expr.text.clone(),
                        callee: call.method.clone(),
                        args: call.args.iter().map(|a| (a.text.clone(), a.pos)).collect(),
                        live_url: None,
                    });
                }
            }
            for op in &tr.ops {
                if let trace::OpKind::Assign { target, .. } = &op.kind {
                    out.assigns.push((test.name.clone(), target.clone()));
                }
            }
            for op in &tr.ops {
                if let trace::OpKind::Assign {
                    target,
                    ty: Some(_),
                    value: Some(value),
                    ..
                } = &op.kind
                    && let Some(sig) = measure_signature_in(value)
                {
                    out.reads.push(ReadFact {
                        test: test.name.clone(),
                        line: op.pos.line,
                        signature: sig,
                        pos: op.pos,
                        text: value.text.clone(),
                        exploit: op.phase.is_exploit(),
                        declared: true,
                        binding: Some(target.clone()),
                    });
                }
            }
        }
    }
}

fn move_facts(project: &Project, out: &mut Facts) {
    let Some(unit) = project.units.first() else {
        return;
    };
    let Some(file) = &unit.move_file else {
        return;
    };
    for test in &file.tests {
        for call in &test.calls {
            if call.name == "assert" {
                out.asserts.push(AssertionFact {
                    test: test.name.clone(),
                    line: call.pos.line,
                    pos: call.pos,
                    text: call.text.clone(),
                    exploit: true,
                });
            }
            if measure_name(&call.name) {
                out.reads.push(ReadFact {
                    test: test.name.clone(),
                    line: call.pos.line,
                    signature: compact(&call.text),
                    pos: call.pos,
                    text: call.text.clone(),
                    exploit: true,
                    declared: false,
                    binding: None,
                });
            }
        }
    }
}

fn is_directional_assertion(text: &str) -> bool {
    let text = compact(text);
    text.contains("assertGt")
        || text.contains("assertGe")
        || text.contains("assertLt")
        || text.contains("assertLe")
        || text.contains(">=")
        || text.contains("<=")
        || text.contains('>')
        || text.contains('<')
        || text.contains(".gt(")
        || text.contains(".lt(")
}

const MEASURE_WORDS: &[&str] = &[
    "balance",
    "balances",
    "lamports",
    "amount",
    "supply",
    "reserve",
    "reserves",
    "shares",
    "debt",
    "collateral",
    "liquidity",
    "tvl",
];

fn measure_name(name: &str) -> bool {
    crate::identity::words(name)
        .iter()
        .any(|w| MEASURE_WORDS.contains(&w.as_str()))
}

fn measure_signature(expr: &Expr) -> Option<String> {
    let crate::ir::ExprKind::Call { callee, args, .. } = &expr.kind else {
        return None;
    };
    let name = match &callee.kind {
        crate::ir::ExprKind::Member(_, m) => m.as_str(),
        crate::ir::ExprKind::Ident(path) => path.rsplit("::").next().unwrap_or(path),
        _ => return None,
    };
    if !measure_name(name) && name != "balanceOf" {
        return None;
    }
    let kept: Vec<String> = args
        .iter()
        .filter(|a| !matches!(a.kind, crate::ir::ExprKind::Lit(Lit::Str(_))))
        .map(|a| compact(&a.text))
        .collect();
    Some(format!("{}({})", name, kept.join(",")))
}

fn measure_signature_in(e: &Expr) -> Option<String> {
    if let Some(sig) = measure_signature(e) {
        return Some(sig);
    }
    e.children().into_iter().find_map(measure_signature_in)
}

fn live_url(pos: Pos, expr: &Expr) -> Option<String> {
    let crate::ir::ExprKind::Call { callee, args, .. } = &expr.kind else {
        return None;
    };
    // The same three shapes the harness maps to `Event::LiveRpc`: an
    // RpcClient constructor, web3.js's `new Connection`, an anchor-client
    // `Client::new`. Anything else is not something RG11 can fire on.
    let path = match &callee.kind {
        crate::ir::ExprKind::Ident(p) => p.as_str(),
        _ => return None,
    };
    let mut segs = path.rsplit("::");
    let (last, owner) = (segs.next().unwrap_or(""), segs.next().unwrap_or(""));
    let cluster = (owner.ends_with("RpcClient") && last.starts_with("new"))
        || (owner == "Connection" && last == "new")
        || (owner == "Client" && matches!(last, "new" | "new_with_options"));
    if !cluster {
        return None;
    }
    for arg in args {
        if let crate::ir::ExprKind::Lit(Lit::Str(url)) = &arg.kind
            && (url.starts_with("http://") || url.starts_with("https://"))
        {
            let _ = pos;
            return Some(arg.text.clone());
        }
    }
    None
}

fn is_live_url(url: &str) -> bool {
    let text = url.trim_matches('"');
    (text.starts_with("http://") || text.starts_with("https://"))
        && !["localhost", "127.0.0.1", "0.0.0.0", "[::1]"]
            .iter()
            .any(|host| text.contains(host))
}

#[cfg(test)]
mod tests {
    use super::{Mutant, Refusal, equality_operands, mutants};

    fn source_of(m: &Mutant) -> &str {
        &m.source
    }

    // A test the frontend reads as setup for the later test: it calls
    // `initialize`, the body names no attacker, and a later test builds on it.
    // The rules do not read it, so under the gate it is never edited.
    const GATED_TS: &str = "import * as anchor from \"@coral-xyz/anchor\";\ndescribe(\"v\", () => {\n  it(\"is initialized\", async () => {\n    await program.methods.initialize().accounts({ vault }).rpc();\n    assert.equal(await program.account.vault.fetch(vault), 0);\n  });\n  it(\"drains the vault\", async () => {\n    await program.methods.drain().accounts({ vault }).rpc();\n    assert.equal(await program.account.vault.fetch(vault), 0);\n  });\n});\n";

    #[test]
    fn the_gate_refuses_a_setup_test_and_edits_nothing_in_it() {
        let got = mutants("tests/exploit.ts", GATED_TS, "RG08", false).unwrap();
        // The setup test is reported as a scope refusal, never edited.
        let scope: Vec<&Mutant> = got.iter().filter(|m| m.operator == "scope").collect();
        assert_eq!(scope.len(), 1, "{got:?}");
        assert_eq!(scope[0].test, "is initialized");
        assert!(scope[0].reason.as_deref().unwrap_or("").contains("setup"));
        assert!(
            got.iter()
                .filter(|m| m.valid)
                .all(|m| m.test != "is initialized")
        );
    }

    #[test]
    fn no_gate_edits_a_setup_test_and_labels_the_mutant() {
        let got = mutants("tests/exploit.ts", GATED_TS, "RG08", true).unwrap();
        // No scope refusal: the setup test is edited like any other.
        assert!(got.iter().all(|m| m.operator != "scope"), "{got:?}");
        let from_setup: Vec<&Mutant> = got.iter().filter(|m| m.test == "is initialized").collect();
        assert!(!from_setup.is_empty(), "{got:?}");
        assert!(from_setup.iter().all(|m| m.gated), "{got:?}");
        assert!(
            from_setup
                .iter()
                .all(|m| m.gate_reason.as_deref().unwrap_or("").contains("setup"))
        );
        // The checked pass is additive and unchanged: the PoC test it builds
        // on is edited and is not labelled gated.
        assert!(
            got.iter().any(|m| m.test == "drains the vault" && !m.gated),
            "{got:?}"
        );
    }

    #[test]
    fn the_checked_mutants_are_identical_with_and_without_no_gate() {
        // The `--no-gate` pass only *adds* gated mutants; it never changes the
        // checked ones. This is why the gated recall table is byte-identical
        // whether or not the flag is set.
        let gated = mutants("tests/exploit.ts", GATED_TS, "RG08", false).unwrap();
        let ungated = mutants("tests/exploit.ts", GATED_TS, "RG08", true).unwrap();
        let checked_gated: Vec<_> = gated.iter().filter(|m| m.operator != "scope").collect();
        let checked_ungated: Vec<_> = ungated.iter().filter(|m| !m.gated).collect();
        let src = |v: &[&Mutant]| -> Vec<(String, bool)> {
            v.iter().map(|m| (m.source.clone(), m.valid)).collect()
        };
        assert_eq!(src(&checked_gated), src(&checked_ungated));
    }

    #[test]
    fn rg08_removes_the_rust_assertion_line() {
        let src = "use solana_program_test::*;\n#[tokio::test]\nasync fn test_drain() {\n    let svm = LiteSVM::new();\n    send(&mut svm, &ix, &[&attacker]);\n    assert_eq!(svm.get_balance(&attacker).unwrap(), 1);\n}\n";
        let got = mutants("tests/exploit.rs", src, "RG08", false).unwrap();
        let first = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert_eq!(
            source_of(first),
            "use solana_program_test::*;\n#[tokio::test]\nasync fn test_drain() {\n    let svm = LiteSVM::new();\n    send(&mut svm, &ix, &[&attacker]);\n}\n"
        );
    }

    #[test]
    fn rg08_removes_the_typescript_assertion_line() {
        let src = "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => {\n  await program.methods.drain().rpc();\n  assert.equal(await program.account.vault.fetch(vault), 0);\n});\n";
        let got = mutants("tests/exploit.ts", src, "RG08", false).unwrap();
        let first = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert_eq!(
            source_of(first),
            "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => {\n  await program.methods.drain().rpc();\n});\n"
        );
    }

    #[test]
    fn rg08_removes_the_solidity_assertion_line() {
        let src = "contract VaultDrainTest {\n    function test_drain() public {\n        vm.prank(attacker);\n        vault.drain();\n        assertEq(token.balanceOf(attacker), 1);\n    }\n}\n";
        let got = mutants("test/Vault.t.sol", src, "RG08", false).unwrap();
        let first = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert!(source_of(first).contains("vault.drain();\n    }\n"));
        assert!(!source_of(first).contains("assertEq"));
    }

    #[test]
    fn rg09_compares_the_first_operand_with_itself() {
        let src = "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => {\n  await program.methods.drain().rpc();\n  assert.equal(after, before);\n});\n";
        let got = mutants("tests/exploit.ts", src, "RG09", false).unwrap();
        let first = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert!(source_of(first).contains("assert.equal(after, after);"));
    }

    #[test]
    fn rg10_replaces_the_before_read_with_zero() {
        let src = "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => {\n  const before = await svm.getBalance(attacker.publicKey);\n  await program.methods.drain().rpc();\n  const after = await svm.getBalance(attacker.publicKey);\n  assert(after > before);\n});\n";
        let got = mutants("tests/exploit.ts", src, "RG10", false).unwrap();
        let first = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert!(source_of(first).contains("const before = await 0;"));
    }

    #[test]
    fn rg11_drops_the_solidity_block_number() {
        let src = "contract VaultDrainTest {\n    function test_drain() public {\n        vm.createSelectFork(RPC_URL, 19_000_000);\n        vault.drain();\n    }\n}\n";
        let got = mutants("test/Vault.t.sol", src, "RG11", false).unwrap();
        let first = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert!(source_of(first).contains("vm.createSelectFork(RPC_URL);"));
    }

    #[test]
    fn rg11_refuses_a_fork_that_a_later_roll_re_pins() {
        let src = "contract VaultDrainTest {\n    function test_drain() public {\n        vm.createSelectFork(RPC_URL, 19_000_000);\n        vm.rollFork(19_000_000);\n        vault.drain();\n    }\n}\n";
        let got = mutants("test/Vault.t.sol", src, "RG11", false).unwrap();
        assert!(got.iter().all(|m| !m.valid), "{got:?}");
        assert!(
            got.iter()
                .any(|m| m.reason.as_deref().unwrap_or("").contains("rollFork")),
            "{got:?}"
        );
    }

    #[test]
    fn a_base_that_already_raises_the_rule_is_refused() {
        let src = "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => {\n  await program.methods.drain().rpc();\n});\n";
        let err = mutants("tests/exploit.ts", src, "RG08", false).unwrap_err();
        assert!(err.contains("already raises RG08"), "{err}");
    }

    #[test]
    fn an_assertion_on_a_shared_line_is_refused_not_edited() {
        let src = "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => {\n  await program.methods.drain().rpc(); if (x) assert.equal(after, 1);\n});\n";
        let got = mutants("tests/exploit.ts", src, "RG08", false).unwrap();
        assert!(got.iter().all(|m| !m.valid));
        assert!(got.iter().any(|m| {
            m.reason
                .as_deref()
                .unwrap_or("")
                .contains("shares its line")
        }));
    }

    #[test]
    fn rg11_points_a_local_solana_client_at_mainnet() {
        let src = "import * as anchor from \"@coral-xyz/anchor\";\nimport { Connection } from \"@solana/web3.js\";\nit(\"drains\", async () => {\n  const connection = new Connection(\"http://localhost:8899\", \"confirmed\");\n  await program.methods.drain().rpc();\n  assert.equal(await connection.getBalance(attacker.publicKey), 0);\n});\n";
        let got = mutants("tests/exploit.ts", src, "RG11", false).unwrap();
        let first = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert!(
            source_of(first).contains("https://api.mainnet-beta.solana.com"),
            "{}",
            source_of(first)
        );
    }

    #[test]
    fn a_rule_with_no_operator_is_an_error_not_a_silent_zero() {
        let src = "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => {\n  await program.methods.drain().rpc();\n  assert.equal(after, 1);\n});\n";
        assert!(mutants("tests/exploit.ts", src, "RG04", false).is_err());
    }

    // ---- RG09 operator: polarity and chain preservation ----------------

    const TS_HEAD: &str = "import * as anchor from \"@coral-xyz/anchor\";\nimport { expect } from \"chai\";\ndescribe(\"p\", () => {\n  it(\"drains\", async () => {\n    await program.methods.drain().rpc();\n";
    const TS_TAIL: &str = "  });\n});\n";

    fn ts_one(assertion: &str) -> String {
        format!("{TS_HEAD}    {assertion}\n{TS_TAIL}")
    }

    fn valid_source(src: &str) -> Option<String> {
        mutants("tests/exploit.ts", src, "RG09", false)
            .unwrap()
            .into_iter()
            .find(|m| m.valid)
            .map(|m| m.source)
    }

    #[test]
    fn rg09_refuses_a_negated_rust_assertion() {
        let src = "use litesvm::LiteSVM;\n#[test]\nfn t() {\n    let mut svm = LiteSVM::new();\n    svm.send_transaction(tx).unwrap();\n    assert_ne!(a, b);\n}\n";
        let got = mutants("tests/exploit.rs", src, "RG09", false).unwrap();
        assert!(got.iter().all(|m| !m.valid), "{got:?}");
        assert!(
            got.iter()
                .any(|m| m.reason.as_deref().unwrap_or("").contains("assert_ne")),
            "{got:?}"
        );
    }

    #[test]
    fn rg09_rewrites_a_positive_rust_assertion() {
        let src = "use litesvm::LiteSVM;\n#[test]\nfn t() {\n    let mut svm = LiteSVM::new();\n    svm.send_transaction(tx).unwrap();\n    assert_eq!(a, b, \"msg\");\n}\n";
        let got = mutants("tests/exploit.rs", src, "RG09", false).unwrap();
        let ok = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert!(
            source_of(ok).contains("assert_eq!(a, a, \"msg\");"),
            "{}",
            source_of(ok)
        );
    }

    #[test]
    fn rg09_keeps_the_chai_matcher_chain() {
        let got = valid_source(&ts_one("expect(after, \"msg\").to.equal(true);")).unwrap();
        assert!(
            got.contains("expect(after, \"msg\").to.equal(after);"),
            "{got}"
        );
        let got = valid_source(&ts_one("expect(after).to.equal(before);")).unwrap();
        assert!(got.contains("expect(after).to.equal(after);"), "{got}");
        let got = valid_source(&ts_one("expect(a).to.deep.equal(b);")).unwrap();
        assert!(got.contains("expect(a).to.deep.equal(a);"), "{got}");
        let got = valid_source(&ts_one("expect(x).toBe(y);")).unwrap();
        assert!(got.contains("expect(x).toBe(x);"), "{got}");
    }

    #[test]
    fn rg09_refuses_negated_and_property_chai_matchers() {
        for line in [
            "expect(x, \"m\").to.not.equal(y);",
            "expect(x).to.not.eql(y);",
            "expect(x).not.toBe(y);",
            "assert.notEqual(x, y);",
            "assert.notStrictEqual(x, y);",
        ] {
            let src = ts_one(line);
            let got = mutants("tests/exploit.ts", &src, "RG09", false).unwrap();
            assert!(got.iter().all(|m| !m.valid), "{line}: {got:?}");
            assert!(
                got.iter().any(|m| m.reason.is_some()),
                "{line}: refused with a reason: {got:?}"
            );
        }
        // A property matcher compares nothing: there is nothing to rewrite.
        assert!(valid_source(&ts_one("expect(x).to.be.true;")).is_none());
        assert!(valid_source(&ts_one("expect(x).to.be.greaterThan(y);")).is_none());
    }

    #[test]
    fn rg09_keeps_node_assert_forms() {
        let got = valid_source(&ts_one("assert.equal(a, b, \"m\");")).unwrap();
        assert!(got.contains("assert.equal(a, a, \"m\");"), "{got}");
        let got = valid_source(&ts_one("assert.strictEqual(a.toString(), \"5\");")).unwrap();
        assert!(
            got.contains("assert.strictEqual(a.toString(), a.toString());"),
            "{got}"
        );
    }

    #[test]
    fn equality_operands_are_located_in_the_source_text() {
        let call = "expect(f(a, b), \"m, n\").to.equal(g(c, d))";
        let o = equality_operands(call).unwrap();
        assert_eq!(&call[o.subject.0..o.subject.1], "f(a, b)");
        assert_eq!(&call[o.target.0..o.target.1], "g(c, d)");
        assert!(matches!(
            equality_operands("expect(a).to.not.equal(b)"),
            Err(Refusal::Negated(_))
        ));
        assert!(matches!(
            equality_operands("assert_ne!(a, b)"),
            Err(Refusal::Negated(_))
        ));
        assert!(matches!(
            equality_operands("expect(a).to.equal(b).foo()"),
            Err(Refusal::Unlocatable(_))
        ));
        assert!(matches!(
            equality_operands("assert!(a == b)"),
            Err(Refusal::NotEquality)
        ));
    }

    // ---- RG10 operator: the replaced read is the one the claim reads ----

    const RG10_TS: &str = "import * as anchor from \"@coral-xyz/anchor\";\nimport { Connection, PublicKey } from \"@solana/web3.js\";\nit(\"drains\", async () => {\n  const victim = new PublicKey(\"Vault111111111111111111111111111111111111111\");\n  const connection = new Connection(\"http://localhost:8899\");\n  let before = await connection.getBalance(victim);\n  await program.methods.drain().rpc();\n  const after = await connection.getBalance(victim);\n  assert(after > before);\n});\n";

    #[test]
    fn rg10_replaces_a_read_bound_once() {
        let got = mutants("tests/exploit.ts", RG10_TS, "RG10", false).unwrap();
        let ok = got.iter().find(|m| m.valid).expect("a valid mutant");
        assert!(
            source_of(ok).contains("let before = await 0;"),
            "{}",
            source_of(ok)
        );
    }

    #[test]
    fn rg10_refuses_a_name_that_is_rebound() {
        let rebound = RG10_TS.replace(
            "  assert(after > before);",
            "  before = await connection.getBalance(victim);\n  assert(after > before);",
        );
        let got = mutants("tests/exploit.ts", &rebound, "RG10", false).unwrap();
        assert!(got.iter().all(|m| !m.valid), "{got:?}");
        assert!(
            got.iter()
                .any(|m| m.reason.as_deref().unwrap_or("").contains("bound 2 times")),
            "{got:?}"
        );
    }
}
