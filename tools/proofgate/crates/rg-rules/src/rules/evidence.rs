use super::privilege::is_read_method;
use super::{Ctx, Raw, snippet};
use crate::finding::Severity;
use crate::identity::{compact, key};
use crate::ir::{Expr, ExprKind, Lit, StmtKind};
use crate::trace::{Call, CallClass, OpKind, Phase};
use std::collections::{BTreeMap, BTreeSet};

const MEASURE_PREFIXES: &[&str] = &[
    "balanceof",
    "balance",
    "getbalance",
    "balances",
    "totalsupply",
    "totalassets",
    "getreserves",
    "reserves",
    "convertto",
    "preview",
    "maxwithdraw",
    "maxredeem",
    "totaldebt",
    "totalborrow",
    "borrowbalance",
    "debtof",
    "sharesof",
    "getpriceperfullshare",
    "pricepershare",
    "exchangerate",
    "getvirtualprice",
    "earned",
    "claimable",
    "getaccountsnapshot",
    "getaccountliquidity",
    "userinfo",
];

pub fn is_measure(method: &str) -> bool {
    let lower = method.to_ascii_lowercase();
    MEASURE_PREFIXES.iter().any(|p| lower.starts_with(p))
}

const COMPARE_OPS: &[&str] = &["==", "!=", "<", "<=", ">", ">="];

fn is_log_call(c: &Call<'_>) -> bool {
    c.class == CallClass::Log
}

pub fn no_assertion(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    let test = ctx.trace.test;
    if test.name.starts_with("testFail") {
        return;
    }
    let mut asserts = 0;
    let mut logs = 0;
    for op in &ctx.trace.ops {
        if !op.phase.is_exploit() {
            continue;
        }
        match &op.kind {
            OpKind::Call(c) if c.class == CallClass::Assert => asserts += 1,
            OpKind::Call(c) if is_log_call(c) => logs += 1,
            OpKind::Emit { event, .. } if event.starts_with("log") => logs += 1,
            _ => {}
        }
    }
    if asserts > 0 {
        return;
    }
    let message = if logs > 0 {
        format!(
            "`{}` logs {logs} value(s) but asserts none. The test passes whatever those values are; a reader has to trust the numbers.",
            test.name
        )
    } else {
        format!(
            "`{}` contains no assertion and logs nothing. It passes whatever the protocol does.",
            test.name
        )
    };
    out.push(Raw {
        rule: "RG08",
        // A log is not a check: both forms pass whatever happens.
        severity: Severity::Error,
        unit: ctx.test_unit,
        pos: test.pos,
        message,
        evidence: format!("function {}(...)", test.name),
    });
}

pub fn tautological_assertion(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    for op in &ctx.trace.ops {
        if !op.phase.is_exploit() {
            continue;
        }
        let Some(c) = op.call() else { continue };
        if c.class != CallClass::Assert {
            continue;
        }
        let reason = match c.method.as_str() {
            "assertTrue" | "assertFalse" | "assert" | "require" => c
                .args
                .first()
                .and_then(|cond| tautology_of_condition(ctx, cond)),
            m if m.starts_with("assert") && c.args.len() >= 2 => {
                tautology_of_pair(ctx, &c.args[0], &c.args[1]).or_else(|| match m {
                    "assertGt" | "assertGtDecimal" | "assertGe" | "assertGeDecimal" => {
                        inflated_over_baseline(ctx, &c.args[0], &c.args[1])
                    }
                    "assertLt" | "assertLtDecimal" | "assertLe" | "assertLeDecimal" => {
                        inflated_over_baseline(ctx, &c.args[1], &c.args[0])
                    }
                    _ => None,
                })
            }
            _ => None,
        };
        let Some(reason) = reason else { continue };
        out.push(Raw {
            rule: "RG09",
            severity: Severity::Error,
            unit: op.unit,
            pos: op.pos,
            message: format!("This assertion cannot fail: {reason}."),
            evidence: snippet(&c.expr.text, 120),
        });
    }
}

fn tautology_of_pair(ctx: &Ctx<'_, '_>, a: &Expr, b: &Expr) -> Option<String> {
    if compact(&a.text) == compact(&b.text) {
        return Some(format!("both sides are `{}`", compact(&a.text)));
    }
    if ctx.env.is_constant(a) && ctx.env.is_constant(b) {
        return Some(format!(
            "`{}` and `{}` are both values the test wrote itself",
            compact(&a.text),
            compact(&b.text)
        ));
    }
    None
}

fn tautology_of_condition(ctx: &Ctx<'_, '_>, cond: &Expr) -> Option<String> {
    match &cond.kind {
        ExprKind::Lit(Lit::Bool(true)) => Some("the condition is the literal `true`".to_string()),
        ExprKind::Binary(l, op, r) if COMPARE_OPS.contains(&op.as_str()) => {
            tautology_of_pair(ctx, l, r).or_else(|| match op.as_str() {
                ">" | ">=" => inflated_over_baseline(ctx, l, r),
                "<" | "<=" => inflated_over_baseline(ctx, r, l),
                _ => None,
            })
        }
        _ if ctx.env.is_constant(cond) => Some(format!("`{}` is a constant", compact(&cond.text))),
        _ => None,
    }
}

fn peel<'p>(ctx: &Ctx<'p, '_>, e: &'p Expr, depth: usize) -> &'p Expr {
    if depth > 4 {
        return e;
    }
    let Some(name) = e.as_ident() else {
        return e;
    };
    let Some(value) = ctx.env.assigns.get(name).and_then(|v| v.last()) else {
        return e;
    };
    peel(ctx, value, depth + 1)
}

fn positive_literal(e: &Expr) -> Option<String> {
    let n = literal_value(e)?;
    (n > 0.0).then(|| compact(&e.text))
}

fn inflated_over_baseline(ctx: &Ctx<'_, '_>, greater: &Expr, lesser: &Expr) -> Option<String> {
    let ExprKind::Binary(left, op, right) = &peel(ctx, greater, 0).kind else {
        return None;
    };
    if op != "+" {
        return None;
    }
    let (base, added) = if let Some(n) = positive_literal(right) {
        (left.as_ref(), n)
    } else {
        let n = positive_literal(left)?;
        (right.as_ref(), n)
    };
    let base = peel(ctx, base, 0);
    let lesser_peeled = peel(ctx, lesser, 0);
    let same =
        compact(&base.text) == compact(&lesser_peeled.text) || same_measure(base, lesser_peeled);
    if !same {
        return None;
    }
    Some(format!(
        "`{}` is `{}` plus {added}, so the comparison passes when that value did not fall, including when the attack changed nothing",
        compact(&greater.text),
        compact(&base.text)
    ))
}

fn same_measure(a: &Expr, b: &Expr) -> bool {
    let mut left = BTreeMap::new();
    let mut right = BTreeMap::new();
    reads_in(a, &mut left);
    reads_in(b, &mut right);
    if left.len() == 1 && right.len() == 1 {
        return left.into_values().next() == right.into_values().next();
    }
    false
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Subject {
    pub who: String,
    pub asset: String,
}

const ETHER: &str = "ether";

pub fn reads_in(e: &Expr, out: &mut BTreeMap<String, Subject>) {
    match &e.kind {
        ExprKind::Call { callee, args, .. } => {
            if let ExprKind::Member(receiver, m) = &callee.kind
                && is_measure(m)
            {
                let who = args.first().map(key).unwrap_or_else(|| key(receiver));
                let asset = key(receiver);
                out.insert(compact(&e.text), Subject { who, asset });
            }
        }
        ExprKind::Member(base, m) if m == "balance" => {
            let subject = Subject {
                who: key(base),
                asset: ETHER.to_string(),
            };
            out.insert(compact(&e.text), subject);
        }
        _ => {}
    }
    for c in e.children() {
        reads_in(c, out);
    }
}

fn balance_reads_shallow(e: &Expr, out: &mut BTreeSet<String>) {
    match &e.kind {
        ExprKind::Member(_, m) if m == "balance" => {
            out.insert(compact(&e.text));
        }
        ExprKind::Call { .. } => {}
        _ => {
            for c in e.children() {
                balance_reads_shallow(c, out);
            }
        }
    }
}

fn nested_calls(e: &Expr, out: &mut BTreeSet<*const Expr>) {
    if matches!(e.kind, ExprKind::Call { .. }) {
        out.insert(e as *const Expr);
    }
    for c in e.children() {
        nested_calls(c, out);
    }
}

fn idents_in(e: &Expr, out: &mut BTreeSet<String>) {
    if let ExprKind::Ident(n) = &e.kind {
        out.insert(n.clone());
    }
    for c in e.children() {
        idents_in(c, out);
    }
}

fn is_zero(e: &Expr) -> bool {
    matches!(e.kind, ExprKind::Lit(Lit::Number)) && e.text.trim() == "0"
}

fn is_directional_claim(c: &Call<'_>) -> bool {
    let directional = |op: &str, a: &Expr, b: &Expr| match op {
        ">" | ">=" => true,
        "<" | "<=" => !(is_zero(a) || is_zero(b)),
        _ => false,
    };
    match c.method.as_str() {
        "assertTrue" | "assert" => match c.args.first().map(|e| &e.kind) {
            Some(ExprKind::Binary(l, op, r)) => directional(op, l, r),
            _ => false,
        },
        "assertGt" | "assertGtDecimal" if c.args.len() >= 2 => true,
        "assertGe" | "assertGeDecimal" if c.args.len() >= 2 => true,
        "assertLt" | "assertLtDecimal" if c.args.len() >= 2 => {
            directional("<", &c.args[0], &c.args[1])
        }
        "assertLe" | "assertLeDecimal" if c.args.len() >= 2 => {
            directional("<=", &c.args[0], &c.args[1])
        }
        _ => false,
    }
}

fn literal_value(e: &Expr) -> Option<f64> {
    if !matches!(e.kind, ExprKind::Lit(Lit::Number)) {
        return None;
    }
    let text = e.text.replace('_', "");
    let mut parts = text.split_whitespace();
    let number: f64 = parts.next()?.parse().ok()?;
    let unit = match parts.next() {
        None | Some("wei") => 1.0,
        Some("gwei") => 1e9,
        Some("ether") => 1e18,
        Some(_) => return None,
    };
    Some(number * unit)
}

fn claim_bound(c: &Call<'_>) -> Option<f64> {
    match c.method.as_str() {
        "assertTrue" | "assert" => match c.args.first().map(|e| &e.kind) {
            Some(ExprKind::Binary(l, op, r)) => match op.as_str() {
                ">" | ">=" => literal_value(r),
                "<" | "<=" => literal_value(l),
                _ => None,
            },
            _ => None,
        },
        m if m.starts_with("assertLt") || m.starts_with("assertLe") => {
            c.args.first().and_then(literal_value)
        }
        _ => c.args.get(1).and_then(literal_value),
    }
}

fn defaulted_branch(ctx: &Ctx<'_, '_>, cond: &Expr) -> Option<bool> {
    let ExprKind::Binary(l, op, r) = &cond.kind else {
        return None;
    };
    let (var, zero) = match op.as_str() {
        "==" => (l, r),
        _ => return None,
    };
    let name = var.as_ident()?;
    if compact(&zero.text) != "address(0)" {
        return None;
    }
    let assigned = ctx
        .env
        .assigns
        .get(name)
        .is_some_and(|vs| vs.iter().any(|v| compact(&v.text) != "address(0)"));
    assigned.then_some(false)
}

fn aliases<'p>(ctx: &Ctx<'p, '_>, start: Vec<&'p Expr>, seed: Option<&str>) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    let mut todo = start;
    if let Some(k) = seed {
        out.insert(k.to_string());
        todo.extend(ctx.env.assigns.get(k).into_iter().flatten().copied());
    }
    let mut budget = 32;
    while let Some(e) = todo.pop() {
        budget -= 1;
        if budget == 0 {
            break;
        }
        match &e.kind {
            ExprKind::Ternary(cond, a, b) => {
                match defaulted_branch(ctx, cond) {
                    Some(false) => todo.push(b),
                    _ => {
                        todo.push(a);
                        todo.push(b);
                    }
                }
                continue;
            }
            ExprKind::Call { callee, args, .. } if args.is_empty() => {
                if let Some(name) = callee.as_ident()
                    && let Some((_, f)) = ctx.suite.function(name)
                    && let Some(body) = &f.body
                    && let [stmt] = body.as_slice()
                    && let StmtKind::Return(Some(value)) = &stmt.kind
                {
                    todo.push(value);
                    continue;
                }
            }
            _ => {}
        }
        let k = key(e);
        if out.insert(k.clone()) {
            todo.extend(ctx.env.assigns.get(&k).into_iter().flatten().copied());
        }
    }
    out
}

struct Funding {
    op: usize,
    who: BTreeSet<String>,
    asset: String,
    amount: Option<f64>,
}

impl Funding {
    fn is_baseline_for(&self, bound: Option<f64>) -> bool {
        match (self.amount, bound) {
            (Some(0.0), _) => true,
            (_, Some(0.0)) => false,
            (Some(a), Some(b)) => b >= a,
            _ => true,
        }
    }
}

struct Claim {
    op: usize,
    reads: BTreeMap<String, Subject>,
    bound: Option<f64>,
}

pub fn no_baseline(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    let ops = &ctx.trace.ops;
    // Every measurement read, in order: (op index, canonical text).
    let mut reads: Vec<(usize, String)> = Vec::new();
    // Ops that change state: deployments and external calls that are not reads.
    let mut writes: Vec<usize> = Vec::new();
    // Which measurements each local was computed from.
    let mut provenance: BTreeMap<String, BTreeMap<String, Subject>> = BTreeMap::new();
    // Contracts the harness deploys: they start with nothing, so an absolute
    // read of them is already a difference. The test contract starts with no
    // tokens, but Foundry gives it an ether balance.
    let mut fresh: BTreeSet<String> = BTreeSet::from(["this".to_string()]);
    let mut funding: Vec<Funding> = Vec::new();
    let mut claims: Vec<Claim> = Vec::new();
    // A call written inside an assertion or a log is a read, whatever its name.
    let mut observed: BTreeSet<*const Expr> = BTreeSet::new();
    for op in ops.iter() {
        let args: &[Expr] = match &op.kind {
            OpKind::Call(c) if matches!(c.class, CallClass::Assert | CallClass::Log) => c.args,
            OpKind::Emit { args, .. } => args,
            _ => continue,
        };
        for a in args {
            nested_calls(a, &mut observed);
        }
    }

    for (i, op) in ops.iter().enumerate() {
        match &op.kind {
            OpKind::Call(c) => {
                let mut here = BTreeSet::new();
                let is_observed = observed.contains(&(c.expr as *const Expr));
                match &c.class {
                    CallClass::External if is_measure(&c.method) => {
                        here.insert(compact(&c.expr.text));
                    }
                    CallClass::External if !is_read_method(&c.method) && !is_observed => {
                        writes.push(i)
                    }
                    CallClass::Deploy(_) => writes.push(i),
                    CallClass::Cheat | CallClass::StdCheat
                        if matches!(c.method.as_str(), "deal" | "hoax" | "startHoax") =>
                    {
                        // deal(token, to, amount), deal(to, amount),
                        // hoax(to[, amount]): hoax without an amount funds
                        // 2^128 wei.
                        let (asset, to, amount) = if c.method == "deal" && c.args.len() >= 3 {
                            (key(&c.args[0]), c.args.get(1), c.args.get(2))
                        } else {
                            (ETHER.to_string(), c.args.first(), c.args.get(1))
                        };
                        let amount = match amount {
                            Some(a) => literal_value(a),
                            None => Some(2f64.powi(128)),
                        };
                        if let Some(to) = to {
                            funding.push(Funding {
                                op: i,
                                who: aliases(ctx, vec![to], None),
                                asset,
                                amount,
                            });
                        }
                    }
                    _ => {}
                }
                for a in c.args {
                    balance_reads_shallow(a, &mut here);
                }
                for r in here {
                    reads.push((i, r));
                }
                if c.class == CallClass::Assert
                    && op.phase == Phase::Test
                    && is_directional_claim(c)
                {
                    let mut used = BTreeMap::new();
                    let mut names = BTreeSet::new();
                    for a in c.args {
                        reads_in(a, &mut used);
                        idents_in(a, &mut names);
                    }
                    for n in names {
                        if let Some(p) = provenance.get(&n) {
                            used.extend(p.iter().map(|(k, v)| (k.clone(), v.clone())));
                        }
                    }
                    if !used.is_empty() {
                        claims.push(Claim {
                            op: i,
                            reads: used,
                            bound: claim_bound(c),
                        });
                    }
                }
            }
            OpKind::Assign {
                target,
                value: Some(value),
                ..
            } => {
                if ctx.env.deployed_type(target).is_some() {
                    fresh.insert(target.clone());
                }
                let mut from = BTreeMap::new();
                reads_in(value, &mut from);
                let mut here = BTreeSet::new();
                balance_reads_shallow(value, &mut here);
                for r in here {
                    reads.push((i, r));
                }
                let mut names = BTreeSet::new();
                idents_in(value, &mut names);
                for n in names {
                    if let Some(p) = provenance.get(&n) {
                        from.extend(p.iter().map(|(k, v)| (k.clone(), v.clone())));
                    }
                }
                provenance.insert(target.clone(), from);
            }
            OpKind::Emit { args, .. } => {
                let mut here = BTreeSet::new();
                for a in args.iter() {
                    balance_reads_shallow(a, &mut here);
                }
                for r in here {
                    reads.push((i, r));
                }
            }
            _ => {}
        }
    }

    let first_test_write = writes
        .iter()
        .copied()
        .find(|&w| ops[w].phase == Phase::Test);
    let occurrences = |r: &str, until: usize| -> Vec<usize> {
        reads
            .iter()
            .filter(|(i, t)| *i <= until && t == r)
            .map(|(i, _)| *i)
            .collect()
    };
    let has_baseline = |r: &str, until: usize| {
        let at = occurrences(r, until);
        match (at.first(), at.last()) {
            (Some(&first), Some(&last)) if first < last => {
                writes.iter().any(|&w| w > first && w < last)
            }
            _ => false,
        }
    };
    let mut relevant = Vec::new();
    for claim in &claims {
        // A check made before the exploit changes anything is a precondition
        // ("the victim holds funds"), not a claim about the exploit's effect.
        let after_attack = claim.reads.keys().any(|r| {
            let last = occurrences(r, claim.op).last().copied().unwrap_or(claim.op);
            first_test_write.is_some_and(|w| last > w)
        });
        if !after_attack {
            continue;
        }
        let baselined = claim.reads.iter().any(|(r, subject)| {
            if has_baseline(r, claim.op) {
                return true;
            }
            let who = aliases(ctx, vec![], Some(&subject.who));
            let funded: Vec<&Funding> = funding
                .iter()
                .filter(|f| f.op < claim.op && f.asset == subject.asset)
                .filter(|f| !f.who.is_disjoint(&who))
                .collect();
            if funded.is_empty() {
                let fresh_here = who.iter().any(|w| fresh.contains(w));
                return fresh_here && !(subject.asset == ETHER && who.contains("this"));
            }
            // The test fixed this balance, then changed state before the
            // claim: the claim measures from a known value.
            funded.iter().any(|f| {
                f.is_baseline_for(claim.bound) && writes.iter().any(|&w| w > f.op && w < claim.op)
            })
        });
        if baselined {
            return;
        }
        relevant.push(claim);
    }
    let Some(claim) = relevant.first() else {
        return;
    };
    let op = &ops[claim.op];
    let shown: Vec<String> = claim
        .reads
        .keys()
        .take(2)
        .map(|r| format!("`{r}`"))
        .collect();
    out.push(Raw {
        rule: "RG10",
        severity: Severity::Warn,
        unit: op.unit,
        pos: op.pos,
        message: format!(
            "The asserted value {} is read only after the attack. Without a before-value the test cannot tell a gain from a balance that was already there.",
            shown.join(" and ")
        ),
        evidence: op
            .call()
            .map(|c| snippet(&c.expr.text, 120))
            .unwrap_or_default(),
    });
}

pub fn unpinned_fork(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    let ops = &ctx.trace.ops;
    for (i, op) in ops.iter().enumerate() {
        let Some(c) = op.call() else { continue };
        if c.class != CallClass::Cheat
            || !matches!(c.method.as_str(), "createSelectFork" | "createFork")
            || c.args.len() != 1
        {
            continue;
        }
        let rolled = ops[i + 1..].iter().any(|later| {
            later.call().is_some_and(|l| {
                l.class == CallClass::Cheat && l.method == "rollFork" && !l.args.is_empty()
            })
        });
        if rolled {
            continue;
        }
        out.push(Raw {
            rule: "RG11",
            severity: Severity::Warn,
            unit: op.unit,
            pos: op.pos,
            message: "The fork has no block number, so it runs against the chain as it is today. Balances, prices and the bug itself can change before a triager runs it.".to_string(),
            evidence: snippet(&c.expr.text, 120),
        });
    }
}
