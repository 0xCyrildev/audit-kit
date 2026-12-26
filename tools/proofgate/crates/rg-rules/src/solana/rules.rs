use super::env::{Class, Env};
use super::harness::Event;
use super::ir::Dialect;
use super::trace::{Call, CallClass, Op, OpKind, Trace, key};
use crate::finding::Severity;
use crate::identity::{compact, is_mock_name, words};
use crate::ir::{Expr, ExprKind, Lit};
use crate::rules::{Raw, snippet};
use rg_model::exploit::{self, AuthoritySource, Phase, StepKind};
use rg_program::ProgramModel;
use std::collections::{BTreeMap, BTreeSet};

struct Tx {
    op: usize,
    signers: Vec<String>,
}

pub struct Ctx<'p, 'a> {
    pub trace: &'a Trace<'p>,
    pub env: &'a Env<'p>,
    pub model: exploit::TestModel,
    pub control: bool,
    events: Vec<Option<Event<'p>>>,
    txs: Vec<Tx>,
}

impl<'p, 'a> Ctx<'p, 'a> {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        project: &'p crate::project::Project,
        trace: &'a Trace<'p>,
        env: &'a Env<'p>,
        suite: &str,
        program: Option<&'a ProgramModel>,
        declared: &super::Declared,
    ) -> Ctx<'p, 'a> {
        let events: Vec<Option<Event<'p>>> = trace
            .ops
            .iter()
            .map(|op| op.call().and_then(super::harness::event))
            .collect();
        // Each built transaction, and each send whose transaction was not
        // built where the trace can see it.
        let mut txs: Vec<Tx> = Vec::new();
        let mut built_since_send = false;
        for (i, ev) in events.iter().enumerate() {
            match ev {
                Some(Event::Transaction {
                    signers,
                    implicit,
                    payer: _,
                    instructions: _,
                    accounts,
                }) => {
                    let op = &trace.ops[i];
                    let mut keys: Vec<String> = Vec::new();
                    for s in signers {
                        for k in op.keys(s) {
                            if !keys.contains(&k) {
                                keys.push(k);
                            }
                        }
                    }
                    // The provider wallet or client payer signs every request
                    // as the fee payer. It authorizes the instruction only
                    // when it is the only signer or the instruction names it.
                    if let Some(fee_payer) = implicit {
                        let named =
                            accounts.is_some_and(|a| account_keys(op, a).contains(*fee_payer));
                        if (keys.is_empty() || named) && !keys.iter().any(|k| k == fee_payer) {
                            keys.insert(0, fee_payer.to_string());
                        }
                    }
                    txs.push(Tx {
                        op: i,
                        signers: keys,
                    });
                    built_since_send = true;
                }
                Some(Event::Send) => {
                    if !built_since_send {
                        txs.push(Tx {
                            op: i,
                            signers: Vec::new(),
                        });
                    }
                    built_since_send = false;
                }
                _ => {}
            }
        }
        // A Rust unit test that calls program functions directly (`decode`,
        // `update_settings`, an instruction handler) drives no harness. Model
        // the direct call as the exploit transaction: the accounts the test
        // builds are fixtures, and the call is the step.
        if txs.is_empty() {
            for (i, _, c) in trace.calls() {
                if is_program_call(c) {
                    txs.push(Tx {
                        op: i,
                        signers: Vec::new(),
                    });
                }
            }
        }
        let declared_model = exploit::Declared {
            attackers: declared.attackers.clone(),
            privileged: declared.privileged.clone(),
        };
        let model = exploit::build(&exploit::Input {
            project,
            trace,
            env,
            suite,
            program,
            declared: &declared_model,
        });
        Ctx {
            trace,
            env,
            model,
            control: false,
            events,
            txs,
        }
    }

    fn op(&self, i: usize) -> &Op<'p> {
        &self.trace.ops[i]
    }

    pub fn is_exploit(&self, i: usize) -> bool {
        if self.model.steps.iter().any(|s| s.phase == Phase::Exploit) {
            return self.model.op_is_exploit(i);
        }
        !self.trace.ops[i].in_setup_helper
    }

    fn phase_text(&self, i: usize) -> &'static str {
        if self.is_exploit(i) {
            "in the exploit"
        } else {
            "while setting up"
        }
    }
}

pub fn is_control(trace: &Trace<'_>) -> bool {
    if trace.test.should_panic {
        return true;
    }
    let title = format!("{} {}", trace.test.name, trace.test.header).to_ascii_lowercase();
    if [
        "secure",
        "control",
        "prevents",
        "rejects",
        "fails when",
        "fails_when",
        "should fail",
        "should_fail",
        "negative",
        "blocks",
        "blocked",
        "denies",
        "cannot",
        "does not allow",
        "not allowed",
        "must fail",
        "✓",
        "✔",
    ]
    .iter()
    .any(|w| title.contains(w))
    {
        return true;
    }
    trace.ops.iter().any(|op| match &op.kind {
        OpKind::Call(c) => {
            let text = c.expr.text.to_ascii_lowercase();
            matches!(c.name.as_str(), "unwrap_err" | "expect_err")
                || [
                    "to.be.rejected",
                    "to.be.reverted",
                    "assert.throws",
                    "assert.fail",
                    ".is_err()",
                ]
                .iter()
                .any(|p| text.contains(p))
        }
        _ => false,
    })
}

pub fn check_test(ctx: &Ctx<'_, '_>) -> Vec<Raw> {
    let mut out = Vec::new();
    attacker_holds_privilege(ctx, &mut out);
    privileged_signer(ctx, &mut out);
    deployer_is_attacker(ctx, &mut out);
    account_writes(ctx, &mut out);
    code_replacement(ctx, &mut out);
    no_assertion(ctx, &mut out);
    tautological_assertion(ctx, &mut out);
    no_baseline(ctx, &mut out);
    live_rpc(ctx, &mut out);
    out
}

fn tx_raw(rule: &'static str, severity: Severity, op: &Op<'_>, message: String) -> Raw {
    let (unit, expr) = match (op.site, op.call()) {
        (Some(site), _) => (site.unit, site.expr),
        (None, Some(c)) => (op.unit, c.expr),
        (None, None) => return raw(rule, severity, op, message, ""),
    };
    Raw {
        rule,
        severity,
        unit,
        pos: expr.pos,
        message,
        evidence: snippet(&expr.text, 120),
    }
}

fn raw(
    rule: &'static str,
    severity: Severity,
    op: &Op<'_>,
    message: String,
    evidence: &str,
) -> Raw {
    Raw {
        rule,
        severity,
        unit: op.unit,
        pos: op.pos,
        message,
        evidence: snippet(evidence, 120),
    }
}

fn account_keys(op: &Op<'_>, accounts: &Expr) -> BTreeSet<String> {
    match &accounts.kind {
        ExprKind::Call { options, .. } => options.iter().map(|(_, v)| op.key(v)).collect(),
        _ => BTreeSet::new(),
    }
}

fn written_name<'c>(c: &'c Call<'_>) -> &'c str {
    let ExprKind::Call { callee, .. } = &c.expr.kind else {
        return &c.name;
    };
    callee
        .text
        .rsplit(['.', ':'])
        .next()
        .map(str::trim)
        .filter(|n| !n.is_empty())
        .unwrap_or(&c.name)
}

fn attacker_holds_privilege(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    if ctx.control {
        return;
    }
    let env = ctx.env;
    for g in &env.grants {
        if !env.is_attacker(&g.grantee) {
            continue;
        }
        // The attacker granting itself a role in an ordinary transaction is
        // the attack, an access-control bug, not something the harness did.
        // The grant counts when someone else signs it. An attacker who
        // re-initialises the program as its own admin inside the exploit path
        // took the role through the bug, so it is not a harness grant.
        let Some(tx) = ctx.txs.iter().find(|t| t.op >= g.op) else {
            continue;
        };
        if tx.signers.iter().any(|s| env.is_attacker(s)) {
            continue;
        }
        // A grant the attacker signs for itself is the attack (handled
        // above). A grant signed by someone else is a harness grant here:
        // the project's binding spec treats the signer's role as the
        // evidence, and the claim that a grant is the demonstrated bug is an
        // adjudication question, not a phase-only one.
        let op = ctx.op(g.op);
        let text = op.call().map_or("", |c| c.expr.text.as_str());
        out.push(raw(
            "RG01",
            Severity::Note,
            op,
            format!(
                "The harness makes the attacker `{}` a role holder (`{}`). The PoC then proves what that role can do, not what an outsider can.",
                g.grantee,
                snippet(&g.text, 80)
            ),
            text,
        ));
    }
    for op in &ctx.trace.ops {
        let OpKind::Assign {
            target,
            value: Some(value),
            ..
        } = &op.kind
        else {
            continue;
        };
        if !env.is_attacker(target) || !super::trace::is_identity_shaped(value) {
            continue;
        }
        let source = op.key(value);
        if source == *target || env.is_attacker(&source) {
            continue;
        }
        if let Some(reason) = env.privileged(&source) {
            out.push(raw(
                "RG01",
                Severity::Note,
                op,
                format!(
                    "The attacker `{target}` is the keypair of `{source}` ({reason}). Signing as it proves what that role can do."
                ),
                &value.text,
            ));
        }
    }
}

fn privileged_signer(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    if ctx.control {
        return;
    }
    // The test boundary is the tool's (a top-level script, or a fragment it
    // wrapped unasked): the author never claimed this script is an exploit,
    // so "the exploit is signed by the admin" says nothing about the PoC. A
    // setup script signed by the admin is the intended shape. Same reasoning
    // as RG08 (D5).
    if ctx.trace.test.synthetic {
        return;
    }
    let env = ctx.env;
    for step in ctx.model.steps.iter().filter(|step| {
        step.kind == StepKind::Transaction && step.phase == Phase::Exploit && !step.library
    }) {
        if !step.required_authority.iter().any(|a| a.is_gate()) {
            // No program model, grant or gate says this instruction needs an
            // authority. Never fire on a guess.
            continue;
        }
        // The binding rule (F1), when the program model resolved the entry
        // point: the holder must be bound, by data flow in the test before
        // this step, to an actor that is neither the attacker nor
        // attacker-owned. An unbound holder is unknown, and the rule does not
        // fire on it; the exploit model records why (`--dump-model`). Without
        // a model the authority comes from the test's own grant data, which
        // already is a binding, and that path is unchanged.
        let modelled = step.authority_source == AuthoritySource::ProgramModel;
        let hit = step.authority_holders.iter().find(|signer| {
            !env.declared_privileged.contains(signer.as_str())
                && !env.is_attacker(signer)
                && !step.attacker_owned.contains(signer)
                && (!modelled || step.binding(signer).is_some_and(exploit::Binding::is_bound))
        });
        let Some(signer) = hit else { continue };
        let why = match env.privileged(signer) {
            Some(why) => why,
            None => format!(
                "the entry point `{}` requires `{signer}`",
                step.entry_point.clone().unwrap_or_default()
            ),
        };
        out.push(tx_raw(
            "RG02",
            Severity::Note,
            ctx.op(step.op),
            format!(
                "The exploit sends a transaction signed by `{signer}`: {why}. An attacker cannot produce that signature. Declare the role in an operator realism.yaml outside the repo under review if the claim relies on that role acting."
            ),
        ));
    }
}

fn deployer_is_attacker(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    if ctx.control {
        return;
    }
    let env = ctx.env;
    let builders: BTreeSet<&String> = ctx
        .model
        .steps
        .iter()
        .filter(|step| step.phase != Phase::Exploit && step.kind == StepKind::Transaction)
        .flat_map(|step| &step.signers)
        .collect();
    if builders.is_empty() {
        return;
    }
    for step in ctx
        .model
        .steps
        .iter()
        .filter(|step| step.phase == Phase::Exploit && step.kind == StepKind::Transaction)
    {
        let only_builders = !step.signers.is_empty()
            && step.signers.iter().all(|s| {
                builders.contains(s)
                    && !matches!(env.class_of(s), Class::Attacker | Class::User)
                    && env.privileged(s).is_none()
            });
        if !only_builders {
            continue;
        }
        // The binding rule (F1), when the program model resolved the entry
        // point: a harness default signer that the test never gives a
        // protocol role is the attacker, and a key whose origin the test does
        // not show is unknown. Neither shows that setting up gave the signer
        // an authority.
        if step.authority_source == AuthoritySource::ProgramModel
            && step.signers.iter().all(|s| {
                step.binding(s).is_some_and(|b| {
                    matches!(
                        b.basis,
                        exploit::BindingBasis::DefaultSigner | exploit::BindingBasis::NoOrigin
                    )
                })
            })
        {
            continue;
        }
        // The program model is the authority when one was supplied: a name
        // that reads as gated does not override an entry point the model
        // resolved as ungated. Without a model, the name is the evidence.
        let gated = match step.authority_source {
            AuthoritySource::ProgramModel => step.required_authority.iter().any(|a| a.is_gate()),
            _ => step.gated || step.required_authority.iter().any(|a| a.is_gate()),
        };
        if !gated {
            // An ungated instruction: the world-builder signing it is the
            // single-payer harness, not evidence of privilege.
            continue;
        }
        let names: Vec<String> = step.signers.iter().map(|s| format!("`{s}`")).collect();
        out.push(tx_raw(
            "RG03",
            Severity::Note,
            ctx.op(step.op),
            format!(
                "This exploit transaction is signed only by {}, which also signed the transactions that set the protocol up, and the instruction is named like an access-controlled call. If setting up gave that key any authority, the PoC proves what the deployer can do. Sign the exploit with a separate attacker keypair.",
                names.join(" and ")
            ),
        ));
        return;
    }
}

#[derive(Debug, PartialEq, Eq)]
enum Shape {
    Copied,
    Program,
    TokenBalance,
    LamportsOnly,
    State,
}

const COPY_HINTS: &[&str] = &[
    "include_bytes!",
    "fs::read",
    "read_to_string",
    "readfile",
    "from_file",
    "fromfile",
    "load_account",
    "loadaccount",
    "read_account",
    "readaccount",
    "base64",
    "serde_json",
    "from_json",
    "json.parse",
    "snapshot",
    "dump",
];

fn is_cluster_client(e: &Expr) -> bool {
    let ExprKind::Call { callee, .. } = &e.kind else {
        return false;
    };
    callee.as_ident().is_some_and(|p| {
        let mut segs = p.rsplit("::");
        let (last, owner) = (segs.next().unwrap_or(""), segs.next().unwrap_or(""));
        last.starts_with("new") && (owner.ends_with("RpcClient") || owner == "Connection")
    })
}

fn account_texts<'p>(env: &Env<'p>, op: &Op<'p>, account: &'p Expr) -> Vec<&'p Expr> {
    let mut out = vec![account];
    let mut names = Vec::new();
    collect_idents(account, &mut names);
    for n in names {
        let resolved = op.name_key(&n);
        for name in [n, resolved] {
            out.extend(env.assigns.get(&name).into_iter().flatten().copied());
        }
    }
    out
}

fn collect_idents(e: &Expr, out: &mut Vec<String>) {
    if let ExprKind::Ident(n) = &e.kind {
        out.push(n.clone());
    }
    for c in e.children() {
        collect_idents(c, out);
    }
}

fn account_literal<'e>(parts: &[&'e Expr]) -> Option<&'e Expr> {
    fn find(e: &Expr) -> Option<&Expr> {
        if let ExprKind::Call {
            callee, options, ..
        } = &e.kind
        {
            let is_account = match &callee.kind {
                ExprKind::Type(p) if p.is_empty() => options
                    .iter()
                    .any(|(n, _)| matches!(n.as_str(), "lamports" | "data" | "executable")),
                ExprKind::Type(p) => p.ends_with("Account") || p.ends_with("AccountSharedData"),
                ExprKind::Ident(p) => {
                    p.ends_with("Account::new") || p.ends_with("AccountSharedData::new")
                }
                _ => false,
            };
            if is_account {
                return Some(e);
            }
        }
        e.children().into_iter().find_map(find)
    }
    parts.iter().find_map(|p| find(p))
}

fn field<'e>(lit: &'e Expr, name: &str) -> Option<&'e Expr> {
    match &lit.kind {
        ExprKind::Call { options, .. } => options.iter().find(|(n, _)| n == name).map(|(_, v)| v),
        _ => None,
    }
}

fn is_empty_data(e: &Expr) -> bool {
    let t = compact(&e.text);
    t == "vec![]" || t == "Vec::new()" || t == "vec![0;0]" || t == "Default::default()"
}

fn shape(env: &Env<'_>, parts: &[&Expr]) -> Shape {
    let texts: Vec<String> = parts.iter().map(|p| compact(&p.text)).collect();
    let any = |needle: &str| texts.iter().any(|t| t.contains(needle));
    let rpc_fetch = parts.iter().any(|p| {
        let mut calls = Vec::new();
        receivers_of(p, "get_account", &mut calls);
        receivers_of(p, "get_account_info", &mut calls);
        calls.iter().any(|r| {
            let k = key(r);
            words(&k).iter().any(|w| w == "rpc")
                || env
                    .assigns
                    .get(&k)
                    .into_iter()
                    .flatten()
                    .any(|v| is_cluster_client(v))
        })
    });
    let copied = texts.iter().any(|t| {
        let t = t.to_ascii_lowercase();
        COPY_HINTS.iter().any(|h| t.contains(h))
    });
    if rpc_fetch || copied {
        return Shape::Copied;
    }
    let lit = account_literal(parts);
    if let Some(lit) = lit
        && field(lit, "executable")
            .is_some_and(|v| matches!(v.kind, ExprKind::Lit(Lit::Bool(true))))
    {
        return Shape::Program;
    }
    // What the value is built with: `token_account(..)`, `Mint { .. }`,
    // `spl_token::state::Account { .. }`.
    let mut builders = BTreeSet::new();
    for p in parts {
        callee_words(p, &mut builders);
    }
    let is_mint = builders.contains("mint") && !builders.contains("account")
        || ["MintLayout", "MINT_SIZE", "token::state::Mint"]
            .iter()
            .any(|h| any(h));
    // An account the token program owns is a token account or a mint.
    let token_owned = lit.and_then(|lit| field(lit, "owner")).is_some_and(|o| {
        let t = compact(&o.text);
        t.contains("TOKEN_PROGRAM_ID")
            || t.contains("TOKEN_2022_PROGRAM_ID")
            || t.starts_with("spl_token::")
            || t.starts_with("spl_token_2022::")
    });
    let token = builders.contains("token")
        || token_owned
        || [
            "TokenAccount",
            "token::state::Account",
            "token_2022::state::Account",
            "AccountLayout",
        ]
        .iter()
        .any(|h| any(h));
    if token && !is_mint {
        return Shape::TokenBalance;
    }
    let lamports_only = lit.is_some_and(|lit| match &lit.kind {
        // Account::new(lamports, space, owner)
        ExprKind::Call { args, options, .. } if options.is_empty() => {
            args.get(1).is_some_and(|s| compact(&s.text) == "0")
        }
        // Account { lamports, data: vec![], .. }
        ExprKind::Call { .. } => {
            field(lit, "lamports").is_some() && field(lit, "data").is_none_or(is_empty_data)
        }
        _ => false,
    });
    if lamports_only {
        Shape::LamportsOnly
    } else {
        Shape::State
    }
}

fn callee_words(e: &Expr, out: &mut BTreeSet<String>) {
    if let ExprKind::Call { callee, .. } = &e.kind {
        let name = match &callee.kind {
            ExprKind::Ident(p) | ExprKind::Type(p) => p.as_str(),
            ExprKind::Member(_, m) => m.as_str(),
            _ => "",
        };
        out.extend(name.split("::").flat_map(words));
    }
    for c in e.children() {
        callee_words(c, out);
    }
}

fn receivers_of<'e>(e: &'e Expr, method: &str, out: &mut Vec<&'e Expr>) {
    if let ExprKind::Call { callee, .. } = &e.kind
        && let ExprKind::Member(receiver, m) = &callee.kind
        && m == method
    {
        out.push(receiver);
    }
    for c in e.children() {
        receivers_of(c, method, out);
    }
}

fn initialised_after_program_call(ctx: &Ctx<'_, '_>, at: usize, account: &str) -> bool {
    ctx.trace
        .ops
        .iter()
        .enumerate()
        .skip(at + 1)
        .any(|(_, op)| {
            let Some(c) = op.call() else {
                return false;
            };
            let initialises = words(&c.name).iter().any(|w| {
                matches!(
                    w.as_str(),
                    "init" | "initialize" | "initialise" | "create" | "setup" | "new"
                )
            });
            if !initialises {
                return false;
            }
            c.args
                .iter()
                .chain(c.fields.iter().map(|(_, v)| v))
                .any(|a| {
                    let mut ids = Vec::new();
                    collect_idents(a, &mut ids);
                    op.key(a) == account || ids.iter().any(|id| id == account)
                })
        })
}

fn expr_mentions(env: &Env<'_>, op: &Op<'_>, e: &Expr, account: &str, depth: usize) -> bool {
    if depth > 4 {
        return false;
    }
    if op.key(e) == account {
        return true;
    }
    let mut ids = Vec::new();
    collect_idents(e, &mut ids);
    if ids.iter().any(|id| id == account) {
        return true;
    }
    ids.iter().any(|id| {
        env.assigns
            .get(id)
            .into_iter()
            .flatten()
            .any(|v| expr_mentions(env, op, v, account, depth + 1))
    })
}

fn asserted_after(ctx: &Ctx<'_, '_>, at: usize, account: &str) -> bool {
    ctx.trace.calls().any(|(j, op, c)| {
        j > at
            && c.class == CallClass::Assert
            && c.args
                .iter()
                .any(|a| expr_mentions(ctx.env, op, a, account, 0))
    })
}

fn owner_is_not_a_user(env: &Env<'_>, owner: Option<&Expr>) -> bool {
    let Some(owner) = owner else {
        return true;
    };
    !matches!(
        env.class_of_expr(owner),
        Some(Class::Attacker | Class::Payer | Class::User | Class::Mock)
    ) || env.is_program_under_test(owner)
}

fn account_writes(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    if ctx.control {
        return;
    }
    let env = ctx.env;
    for (i, ev) in ctx.events.iter().enumerate() {
        let Some(Event::WriteAccount {
            target,
            account: Some(account),
        }) = ev
        else {
            continue;
        };
        let op = ctx.op(i);
        let k = op.key(target);
        let class = env
            .class_of_expr(op.resolved(target))
            .unwrap_or_else(|| env.class_of(&k));
        if matches!(
            class,
            Class::Attacker | Class::Payer | Class::User | Class::Mock | Class::Program
        ) {
            continue;
        }
        let parts = account_texts(env, op, account);
        let owner = account_literal(&parts).and_then(|lit| {
            field(lit, "owner").or_else(|| match &lit.kind {
                ExprKind::Call { args, options, .. } if options.is_empty() => args.get(2),
                _ => None,
            })
        });
        let why = match (&class, owner) {
            (Class::Protocol(why), _) => why.clone(),
            (_, Some(owner)) if env.is_program_under_test(owner) => {
                format!("owned by the program `{}`", key(owner))
            }
            _ => continue,
        };
        let evidence = op.call().map_or(String::new(), |c| c.expr.text.clone());
        let method = op.call().map_or("set_account", written_name);
        if initialised_after_program_call(ctx, i, &k) {
            continue;
        }
        // A write in setup that prepares an account is the fixture the P1
        // labels called legitimate. Only an exploit-phase write of state an
        // assertion reads is the claimed effect (RG04). RG06 keeps a setup
        // write when it is the protocol's own balance, because a fabricated
        // vault balance is the cheat even before the exploit transaction; a
        // user or victim balance is not (owner check below).
        let exploit = ctx.is_exploit(i);
        let shape = shape(env, &parts);
        let (prefix, tail, phase) = if exploit {
            ("", "", "in the exploit")
        } else {
            (
                "Precondition fabricated: ",
                " The drained balance never passed through the program's accounting.",
                "while setting up",
            )
        };
        match shape {
            Shape::Copied | Shape::Program => {}
            s @ (Shape::TokenBalance | Shape::LamportsOnly) => {
                if !owner_is_not_a_user(env, owner) {
                    continue;
                }
                // A one-lamport fixture in setup is not the balance the claim
                // uses; a lamport write in the exploit is the fabricated
                // state even when the assertion reads a derived account.
                if s == Shape::LamportsOnly && !exploit {
                    continue;
                }
                let what = if s == Shape::TokenBalance {
                    "the token balance"
                } else {
                    "the lamports"
                };
                out.push(raw(
                    "RG06",
                    Severity::Note,
                    op,
                    format!(
                        "{prefix}{method} sets {what} of `{k}` ({why}) {phase}. It transfers nothing and overwrites what the account held, so the program's own accounting never sees it. Fund the attacker and transfer instead.{tail}"
                    ),
                    &evidence,
                ));
            }
            Shape::State => {
                // A snippet with no modeled transaction has no phase or
                // assertion to compare against; keep the rule's unit-level
                // behaviour there. In a full test, require the write to be
                // in the exploit and read by a later assertion.
                let has_tx_step = ctx
                    .model
                    .steps
                    .iter()
                    .any(|step| step.kind == StepKind::Transaction);
                if !exploit || (has_tx_step && !asserted_after(ctx, i, &k)) {
                    continue;
                }
                out.push(raw(
                    "RG04",
                    Severity::Note,
                    op,
                    format!(
                        "{method} writes the account `{k}` ({why}) in the exploit, bypassing every check the program would make. The PoC has written the state it claims to reach."
                    ),
                    &evidence,
                ));
            }
        }
    }
}

fn code_replacement(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    let env = ctx.env;
    for (i, ev) in ctx.events.iter().enumerate() {
        let op = ctx.op(i);
        let (id, code): (&Expr, Vec<&Expr>) = match ev {
            Some(Event::LoadProgram { id, code }) => (id, code.clone()),
            Some(Event::WriteAccount {
                target,
                account: Some(account),
            }) => {
                let parts = account_texts(env, op, account);
                if shape(env, &parts) != Shape::Program {
                    continue;
                }
                (target, parts)
            }
            _ => continue,
        };
        // What the code is called: the names and paths it is loaded from.
        let mut names = Vec::new();
        for c in &code {
            collect_idents(c, &mut names);
            string_literals(c, &mut names);
        }
        let Some(double) = names.iter().find(|n| {
            let stem = n.rsplit(['/', '\\']).next().unwrap_or(n);
            is_mock_name(stem.split('.').next().unwrap_or(stem))
        }) else {
            continue;
        };
        let k = op.key(id);
        let real_address = !env.is_fresh(&k)
            && (matches!(env.class_of(&k), Class::Protocol(_))
                || env.is_fixed(&k)
                || k.ends_with("::ID")
                || k.ends_with("::id")
                || compact(&id.text).ends_with("::id()"));
        if !real_address {
            continue;
        }
        out.push(raw(
            "RG05",
            Severity::Warn,
            op,
            format!(
                "`{k}` gets the code of `{double}` {}. From here on the PoC runs against a program the cluster does not have at that address.",
                ctx.phase_text(i)
            ),
            &op.call().map_or(String::new(), |c| c.expr.text.clone()),
        ));
    }
}

fn string_literals(e: &Expr, out: &mut Vec<String>) {
    if let ExprKind::Lit(Lit::Str(s)) = &e.kind {
        out.push(s.clone());
    }
    for c in e.children() {
        string_literals(c, out);
    }
}

fn no_assertion(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    let test = ctx.trace.test;
    if test.should_panic {
        return;
    }
    // The test boundary is the tool's (a top-level script, or a fragment the
    // CLI wrapped without being asked): the author never claimed this is a
    // test that should assert, so "it asserts nothing" says nothing about the
    // PoC. This is the setup-script false positive (D5).
    if test.synthetic {
        return;
    }
    let mut asserts = 0;
    let mut logs = 0;
    for (i, _, c) in ctx.trace.calls() {
        if !ctx.is_exploit(i) {
            continue;
        }
        match c.class {
            CallClass::Assert => asserts += 1,
            CallClass::Log => logs += 1,
            _ => {}
        }
    }
    if asserts > 0 {
        return;
    }
    let succeeds = match ctx.trace.dialect {
        Dialect::Rust => "`.unwrap()` on a transaction",
        Dialect::TypeScript => "awaiting a transaction",
    };
    let (severity, message) = if logs > 0 {
        (
            Severity::Warn,
            format!(
                "`{}` prints {logs} value(s) but asserts none. The test passes whatever those values are; a reader has to trust the numbers; {succeeds} only checks that it did not fail.",
                test.name
            ),
        )
    } else {
        (
            Severity::Warn,
            format!(
                "`{}` contains no assertion. It passes whatever the program does; {succeeds} only checks that it did not fail.",
                test.name
            ),
        )
    };
    out.push(Raw {
        rule: "RG08",
        severity,
        unit: ctx.trace.unit,
        pos: test.pos,
        message,
        evidence: test.header.clone(),
    });
}

const COMPARE_OPS: &[&str] = &["==", "!=", "<", "<=", ">", ">="];

#[derive(Debug, Clone, PartialEq)]
enum ConstVal {
    Num(f64),
    Bool(bool),
    Str(String),
}

fn const_value(env: &Env<'_>, e: &Expr, depth: usize) -> Option<ConstVal> {
    if depth > 8 {
        return None;
    }
    match &e.kind {
        ExprKind::Lit(Lit::Number) => literal_value(e).map(ConstVal::Num),
        ExprKind::Lit(Lit::Bool(b)) => Some(ConstVal::Bool(*b)),
        ExprKind::Lit(Lit::Str(s)) => Some(ConstVal::Str(s.clone())),
        ExprKind::Ident(name) => {
            // A local assigned exactly one constant value, e.g. `let stolen =
            // 100 * LAMPORTS_PER_SOL` where the whole expression is constant.
            // More than one assignment is a variable, not a constant; and an
            // assignment that is not the declaration's initializer may be
            // conditional (`let failed; try { .. } catch { failed = true }`),
            // so it is not a constant either. The IR flattens branches.
            let values = env.assigns.get(name)?;
            if values
                .iter()
                .any(|v| !env.declared.contains(&(*v as *const Expr as usize)))
            {
                return None;
            }
            let mut found: Option<ConstVal> = None;
            for v in values {
                let cv = const_value(env, v, depth + 1)?;
                match &found {
                    None => found = Some(cv),
                    Some(prev) if prev != &cv => return None,
                    _ => {}
                }
            }
            found
        }
        ExprKind::Unary(op, inner) => match (op.as_str(), const_value(env, inner, depth + 1)?) {
            ("-", ConstVal::Num(n)) => Some(ConstVal::Num(-n)),
            ("!", ConstVal::Bool(b)) => Some(ConstVal::Bool(!b)),
            _ => None,
        },
        ExprKind::Binary(l, op, r) => {
            let (a, b) = (
                const_value(env, l, depth + 1)?,
                const_value(env, r, depth + 1)?,
            );
            match (op.as_str(), a, b) {
                ("+", ConstVal::Num(a), ConstVal::Num(b)) => Some(ConstVal::Num(a + b)),
                ("-", ConstVal::Num(a), ConstVal::Num(b)) => Some(ConstVal::Num(a - b)),
                ("*", ConstVal::Num(a), ConstVal::Num(b)) => Some(ConstVal::Num(a * b)),
                ("/", ConstVal::Num(a), ConstVal::Num(b)) if b != 0.0 => Some(ConstVal::Num(a / b)),
                ("%", ConstVal::Num(a), ConstVal::Num(b)) if b != 0.0 => Some(ConstVal::Num(a % b)),
                _ => None,
            }
        }
        _ => None,
    }
}

fn binding_op(ctx: &Ctx<'_, '_>, name: &str, value: &Expr) -> Option<usize> {
    ctx.trace.ops.iter().position(|op| {
        matches!(
            &op.kind,
            OpKind::Assign { target, value: Some(v) } if target == name && std::ptr::eq(*v, value)
        )
    })
}

fn calls_in(e: &Expr, out: &mut BTreeSet<*const Expr>) {
    if matches!(e.kind, ExprKind::Call { .. }) {
        out.insert(e as *const Expr);
    }
    for c in e.children() {
        calls_in(c, out);
    }
}

fn state_changes_between(
    ctx: &Ctx<'_, '_>,
    from: usize,
    to: usize,
    inert: &BTreeSet<*const Expr>,
) -> bool {
    ctx.trace.ops[from + 1..to].iter().any(|op| match &op.kind {
        OpKind::Call(c) => !inert.contains(&(c.expr as *const Expr)),
        OpKind::Assign { value, .. } => value.is_some_and(|v| !ctx.env.is_constant(v)),
    })
}

fn resolved_text(
    ctx: &Ctx<'_, '_>,
    e: &Expr,
    at: usize,
    assert_calls: &BTreeSet<*const Expr>,
) -> Option<String> {
    if let ExprKind::Ident(name) = &e.kind
        && let Some([one]) = ctx.env.assigns.get(name).map(Vec::as_slice)
        // The single assignment must be the declaration's initializer. An
        // assignment in a branch (`catch { failed = true }`) is not a
        // constant expression, even when its value is one.
        && ctx.env.declared.contains(&(*one as *const Expr as usize))
    {
        let pure = ctx.env.is_constant(one);
        let mut inert = assert_calls.clone();
        calls_in(one, &mut inert);
        let unchanged = binding_op(ctx, name, one)
            .is_some_and(|from| from < at && !state_changes_between(ctx, from, at, &inert));
        if pure || unchanged {
            return Some(compact(&one.text));
        }
    }
    Some(compact(&e.text))
}

fn const_compare(op: &str, a: &ConstVal, b: &ConstVal) -> Option<bool> {
    match (op, a, b) {
        ("==", a, b) => Some(a == b),
        ("!=", a, b) => Some(a != b),
        ("<", ConstVal::Num(a), ConstVal::Num(b)) => Some(a < b),
        ("<=", ConstVal::Num(a), ConstVal::Num(b)) => Some(a <= b),
        (">", ConstVal::Num(a), ConstVal::Num(b)) => Some(a > b),
        (">=", ConstVal::Num(a), ConstVal::Num(b)) => Some(a >= b),
        _ => None,
    }
}

fn tautology_of_pair(
    ctx: &Ctx<'_, '_>,
    a: &Expr,
    b: &Expr,
    op: &str,
    at: usize,
    assert_calls: &BTreeSet<*const Expr>,
) -> Option<String> {
    if resolved_text(ctx, a, at, assert_calls) == resolved_text(ctx, b, at, assert_calls) {
        // `x == x` always passes; `x != x` and `x < x` always fail.
        return matches!(op, "==" | "<=" | ">=")
            .then(|| format!("both sides are `{}`", compact(&a.text)));
    }
    let (a_val, b_val) = (const_value(ctx.env, a, 0), const_value(ctx.env, b, 0));
    let (Some(a_val), Some(b_val)) = (a_val, b_val) else {
        // Two named constants may or may not be equal. Without evaluating
        // them, do not claim the assertion cannot fail.
        return None;
    };
    if const_compare(op, &a_val, &b_val) == Some(true) {
        return Some(format!(
            "`{}` and `{}` are both values the test wrote itself",
            compact(&a.text),
            compact(&b.text)
        ));
    }
    None
}

fn tautology_of_condition(
    ctx: &Ctx<'_, '_>,
    cond: &Expr,
    at: usize,
    assert_calls: &BTreeSet<*const Expr>,
) -> Option<String> {
    match &cond.kind {
        ExprKind::Lit(Lit::Bool(true)) => Some("the condition is the literal `true`".to_string()),
        // `assert.ok(false)` after a call that should have thrown always
        // fails: it is a deliberate failure, not a tautology.
        ExprKind::Lit(Lit::Bool(false)) => None,
        ExprKind::Binary(l, op, r) if COMPARE_OPS.contains(&op.as_str()) => {
            tautology_of_pair(ctx, l, r, op, at, assert_calls)
        }
        _ => match const_value(ctx.env, cond, 0) {
            Some(ConstVal::Bool(true)) => Some(format!("`{}` is a constant", compact(&cond.text))),
            Some(ConstVal::Num(n)) if n != 0.0 => {
                Some(format!("`{}` is a constant", compact(&cond.text)))
            }
            Some(ConstVal::Str(s)) if !s.is_empty() => {
                Some(format!("`{}` is a constant", compact(&cond.text)))
            }
            _ => None,
        },
    }
}

fn tautological_assertion(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    for (i, op, c) in ctx.trace.calls() {
        if !ctx.is_exploit(i) || c.class != CallClass::Assert {
            continue;
        }
        let base = c.name.strip_prefix("debug_").unwrap_or(&c.name);
        let mut assert_calls = BTreeSet::new();
        for a in c.args {
            calls_in(a, &mut assert_calls);
        }
        let reason = match base {
            "assert" => c
                .args
                .first()
                .and_then(|cond| tautology_of_condition(ctx, cond, i, &assert_calls)),
            "assert_eq" if c.args.len() >= 2 => {
                tautology_of_pair(ctx, &c.args[0], &c.args[1], "==", i, &assert_calls)
            }
            "assert_ne" if c.args.len() >= 2 => {
                tautology_of_pair(ctx, &c.args[0], &c.args[1], "!=", i, &assert_calls)
            }
            _ => None,
        };
        let Some(reason) = reason else { continue };
        out.push(raw(
            "RG09",
            Severity::Warn,
            op,
            format!("This assertion cannot fail: {reason}."),
            &c.expr.text,
        ));
    }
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

fn is_measure_name(name: &str) -> bool {
    words(name)
        .iter()
        .any(|w| MEASURE_WORDS.contains(&w.as_str()))
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Subject {
    who: String,
    lamports: bool,
}

fn subject_of(op: &Op<'_>, env: &Env<'_>, e: &Expr, lamports: bool) -> Subject {
    fn first_account(op: &Op<'_>, env: &Env<'_>, e: &Expr, depth: usize) -> Option<String> {
        if let ExprKind::Call { args, .. } = &e.kind
            && let Some(a) = args
                .iter()
                .rev()
                .find(|a| super::trace::is_identity_shaped(a))
        {
            return Some(op.key(a));
        }
        if let ExprKind::Ident(n) = &e.kind
            && depth < 2
            && let Some(v) = env.assigns.get(n).and_then(|vs| vs.first())
        {
            return first_account(op, env, v, depth + 1);
        }
        e.children()
            .into_iter()
            .find_map(|c| first_account(op, env, c, depth))
    }
    let who = first_account(op, env, e, 0).unwrap_or_else(|| compact(&e.text));
    Subject { who, lamports }
}

fn read_key(e: &Expr) -> String {
    let ExprKind::Call { callee, args, .. } = &e.kind else {
        return compact(&e.text);
    };
    let is_str = |a: &Expr| matches!(a.kind, ExprKind::Lit(Lit::Str(_)));
    if !args.iter().any(is_str) {
        return compact(&e.text);
    }
    let kept: Vec<String> = args
        .iter()
        .filter(|a| !is_str(a))
        .map(|a| compact(&a.text))
        .collect();
    format!("{}({})", compact(&callee.text), kept.join(","))
}

fn measure_call(op: &Op<'_>, env: &Env<'_>, e: &Expr) -> Option<(String, Subject)> {
    let ExprKind::Call { callee, .. } = &e.kind else {
        return None;
    };
    let name = match &callee.kind {
        ExprKind::Member(_, m) => m.as_str(),
        ExprKind::Ident(p) => p.rsplit("::").next().unwrap_or(p),
        _ => return None,
    };
    if !is_measure_name(name) {
        return None;
    }
    let lamports = name == "get_balance" || words(name).iter().any(|w| w == "lamports");
    Some((read_key(e), subject_of(op, env, e, lamports)))
}

fn reads_in(op: &Op<'_>, env: &Env<'_>, e: &Expr, deep: bool, out: &mut BTreeMap<String, Subject>) {
    match &e.kind {
        ExprKind::Call { .. } => {
            if !deep {
                return;
            }
            out.extend(measure_call(op, env, e));
        }
        ExprKind::Member(base, m) if m == "lamports" || m == "amount" => {
            out.insert(compact(&e.text), subject_of(op, env, base, m == "lamports"));
            if !deep {
                return;
            }
        }
        _ => {}
    }
    for c in e.children() {
        reads_in(op, env, c, deep, out);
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
    literal_value(e) == Some(0.0)
}

fn literal_value(e: &Expr) -> Option<f64> {
    if !matches!(e.kind, ExprKind::Lit(Lit::Number)) {
        return None;
    }
    let text: String = e.text.chars().filter(|c| *c != '_').collect();
    let mantissa_len = text
        .find(|c: char| !(c.is_ascii_digit() || c == '.'))
        .unwrap_or(text.len());
    let (mantissa, rest) = text.split_at(mantissa_len);
    let mantissa: f64 = mantissa.parse().ok()?;
    let exponent = rest
        .strip_prefix(['e', 'E'])
        .map(|r| {
            let digits: String = r
                .chars()
                .take_while(|c| c.is_ascii_digit() || *c == '-' || *c == '+')
                .collect();
            digits.parse::<i32>().unwrap_or(0)
        })
        .unwrap_or(0);
    Some(mantissa * 10f64.powi(exponent))
}

fn directional(c: &Call<'_>) -> Option<Option<f64>> {
    let base = c.name.strip_prefix("debug_").unwrap_or(&c.name);
    if base != "assert" {
        return None;
    }
    let ExprKind::Binary(l, op, r) = &c.args.first()?.kind else {
        return None;
    };
    match op.as_str() {
        ">" | ">=" => Some(literal_value(r)),
        "<" | "<=" if !(is_zero(l) || is_zero(r)) => Some(literal_value(l)),
        _ => None,
    }
}

struct Funding {
    op: usize,
    who: String,
    lamports: bool,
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

fn no_baseline(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    let env = ctx.env;
    let ops = &ctx.trace.ops;
    // Every measurement read, in order: (op index, canonical text, subject).
    let mut reads: Vec<(usize, String, Subject)> = Vec::new();
    // Which measurements each local was computed from.
    let mut provenance: BTreeMap<String, BTreeMap<String, Subject>> = BTreeMap::new();
    let mut funding: Vec<Funding> = Vec::new();
    struct Claim {
        op: usize,
        reads: BTreeMap<String, Subject>,
        bound: Option<f64>,
    }
    let mut claims: Vec<Claim> = Vec::new();

    for (i, op) in ops.iter().enumerate() {
        match &op.kind {
            OpKind::Call(c) => {
                let mut here: BTreeMap<String, Subject> =
                    measure_call(op, env, c.expr).into_iter().collect();
                for a in c.args {
                    reads_in(op, env, a, false, &mut here);
                }
                for (r, subject) in here {
                    reads.push((i, r, subject));
                }
                match &ctx.events[i] {
                    Some(Event::Airdrop { target, amount }) => funding.push(Funding {
                        op: i,
                        who: op.key(target),
                        lamports: true,
                        amount: amount.and_then(literal_value),
                    }),
                    Some(Event::WriteAccount {
                        target,
                        account: Some(account),
                    }) => {
                        let parts = account_texts(env, op, account);
                        let lamports = account_literal(&parts)
                            .and_then(|l| field(l, "lamports"))
                            .and_then(literal_value);
                        let token = shape(env, &parts) == Shape::TokenBalance;
                        funding.push(Funding {
                            op: i,
                            who: op.key(target),
                            lamports: !token,
                            amount: if token { None } else { lamports },
                        });
                    }
                    _ => {}
                }
                if c.class == CallClass::Assert
                    && ctx.is_exploit(i)
                    && let Some(bound) = directional(c)
                {
                    let mut used = BTreeMap::new();
                    let mut names = BTreeSet::new();
                    for a in c.args {
                        reads_in(op, env, a, true, &mut used);
                        idents_in(a, &mut names);
                    }
                    for n in names {
                        if let Some(p) = provenance.get(&n) {
                            used.extend(p.clone());
                        }
                    }
                    if !used.is_empty() {
                        claims.push(Claim {
                            op: i,
                            reads: used,
                            bound,
                        });
                    }
                }
            }
            OpKind::Assign {
                target,
                value: Some(value),
                ..
            } => {
                let mut from = BTreeMap::new();
                reads_in(op, env, value, true, &mut from);
                // Record the measurements this assignment reads at this op.
                // Deep reads matter: `let before = svm.get_balance(&who)` and
                // `let before = await provider.connection.getBalance(who)` are
                // both measurements, and the earlier shallow read skipped a
                // top-level call entirely, so the baseline never entered
                // `reads` and RG10 reported a baseline that existed.
                for (r, subject) in &from {
                    reads.push((i, r.clone(), subject.clone()));
                }
                let mut names = BTreeSet::new();
                idents_in(value, &mut names);
                for n in names {
                    if let Some(p) = provenance.get(&n) {
                        from.extend(p.clone());
                    }
                }
                provenance.insert(target.clone(), from);
            }
            OpKind::Assign { .. } => {}
        }
    }

    // The attack window is the model's exploit-phase transaction steps. When
    // the model has none (a bare `svm.send_transaction(tx)` whose transaction
    // is not built where the trace can see it, or a Rust unit test that calls
    // program functions directly), fall back to the trace's transactions.
    let mut attacks: Vec<usize> = ctx.model.exploit_transactions().map(|s| s.op).collect();
    if attacks.is_empty() {
        attacks = ctx.txs.iter().map(|t| t.op).collect();
    }
    attacks.sort_unstable();
    let Some(&first_attack) = attacks.first() else {
        return;
    };
    let occurrences = |r: &str, until: usize| -> Vec<usize> {
        reads
            .iter()
            .filter(|(i, t, _)| *i <= until && t == r)
            .map(|(i, _, _)| *i)
            .collect()
    };
    let aliases = |who: &str| -> BTreeSet<String> {
        let mut set = BTreeSet::from([who.to_string()]);
        let mut todo = vec![who.to_string()];
        while let Some(k) = todo.pop() {
            for v in env.assigns.get(&k).into_iter().flatten() {
                if super::trace::is_identity_shaped(v) && set.insert(key(v)) {
                    todo.push(key(v));
                }
            }
            if set.len() > 16 {
                break;
            }
        }
        set
    };
    for claim in &claims {
        let after_attack = claim.reads.keys().any(|r| {
            let last = occurrences(r, claim.op).last().copied().unwrap_or(claim.op);
            last > first_attack
        });
        if !after_attack {
            continue;
        }
        let baselined = claim.reads.iter().any(|(r, subject)| {
            let at = occurrences(r, claim.op);
            if let (Some(&first), Some(&last)) = (at.first(), at.last())
                && first < last
                && attacks.iter().any(|&w| w > first && w < last)
            {
                return true;
            }
            let who = aliases(&subject.who);
            let funded: Vec<&Funding> = funding
                .iter()
                .filter(|f| {
                    f.op < claim.op && f.lamports == subject.lamports && who.contains(&f.who)
                })
                .collect();
            if funded.is_empty() {
                // A keypair the test just made holds nothing until funded.
                return subject.lamports && who.iter().any(|k| env.is_fresh(k));
            }
            // The test fixed this balance, then attacked before the claim:
            // the claim measures from a known value.
            funded.iter().any(|f| {
                f.is_baseline_for(claim.bound) && attacks.iter().any(|&w| w > f.op && w < claim.op)
            })
        });
        // A read of the same account before the attack is a baseline, whatever
        // the local is called: `let before = svc.get_balance(..)` and
        // `assert_eq!(vault.lamports, 0)` both measure the starting value.
        let subject_baselined = claim.reads.iter().any(|(_, subject)| {
            let who = aliases(&subject.who);
            reads.iter().any(|(j, _, s)| {
                *j < first_attack
                    && s.lamports == subject.lamports
                    && aliases(&s.who).iter().any(|k| who.contains(k))
            })
        });
        // As in Solidity: one claim with a baseline means the test measures
        // a gain, and the others are not reported.
        if baselined || subject_baselined {
            return;
        }
        let op = &ops[claim.op];
        let shown: Vec<String> = claim
            .reads
            .keys()
            .take(2)
            .map(|r| format!("`{r}`"))
            .collect();
        out.push(raw(
            "RG10",
            Severity::Warn,
            op,
            format!(
                "The asserted value {} is read only after the attack. Without a before-value the test cannot tell a gain from a balance that was already there.",
                shown.join(" and ")
            ),
            &op.call().map_or(String::new(), |c| c.expr.text.clone()),
        ));
        return;
    }
}

const LOCAL_CLUSTERS: &[&str] = &[
    "localhost",
    "127.0.0.1",
    "localnet",
    "rpcendpoint",
    "rpc_endpoint",
];

fn live_rpc(ctx: &Ctx<'_, '_>, out: &mut Vec<Raw>) {
    for (i, ev) in ctx.events.iter().enumerate() {
        if !matches!(ev, Some(Event::LiveRpc)) {
            continue;
        }
        let op = ctx.op(i);
        // A local test validator is not a live cluster, and neither is the
        // endpoint the test's own provider already uses. A URL held in a
        // local or a constant is read from its value.
        let local = op.call().and_then(|c| c.args.first()).is_some_and(|url| {
            let url = op.resolved(url);
            let k = key(url);
            std::iter::once(url)
                .chain(ctx.env.assigns.get(&k).into_iter().flatten().copied())
                .chain(ctx.env.consts.get(&k).copied())
                .any(|e| {
                    let text = e.text.to_ascii_lowercase();
                    LOCAL_CLUSTERS.iter().any(|l| text.contains(l))
                })
        });
        if local {
            continue;
        }
        out.push(raw(
            "RG11",
            Severity::Warn,
            op,
            "The test creates a client for a live cluster, so every account it reads through it is the chain as it is today. Balances, prices and the bug itself can change before a triager runs it.".to_string(),
            &op.call().map_or(String::new(), |c| c.expr.text.clone()),
        ));
    }
}

const NOT_PROGRAM_CALLS: &[&str] = &[
    "unwrap",
    "unwrap_or",
    "unwrap_or_default",
    "unwrap_or_else",
    "expect",
    "unwrap_err",
    "expect_err",
    "ok",
    "ok_or",
    "ok_or_else",
    "err",
    "map",
    "map_err",
    "and_then",
    "or_else",
    "flatten",
    "clone",
    "to_string",
    "to_owned",
    "into",
    "as_ref",
    "as_mut",
    "borrow",
    "borrow_mut",
    "deref",
    "len",
    "is_empty",
    "push",
    "pop",
    "insert",
    "remove",
    "get",
    "get_mut",
    "contains",
    "iter",
    "iter_mut",
    "into_iter",
    "collect",
    "filter",
    "fold",
    "for_each",
    "sort",
    "sort_by",
    "rev",
    "extend",
    "extend_from_slice",
    "capacity",
    "first",
    "last",
    "split",
    "join",
    "new",
    "default",
    "from",
    "try_from",
    "try_into",
    "parse",
    "to_le_bytes",
    "to_be_bytes",
    "from_le_bytes",
    "from_be_bytes",
    "saturating_add",
    "saturating_sub",
    "saturating_mul",
    "checked_add",
    "checked_sub",
    "checked_mul",
    "checked_div",
    "wrapping_add",
    "wrapping_sub",
    "wrapping_mul",
    "pow",
    "min",
    "max",
    "abs",
    "as_u64",
    "as_i64",
    "to_u64",
    "eq",
    "ne",
    "cmp",
    "hash",
    "run",
    "start",
    "finish",
    "wait",
    "vec",
    "format",
    "write",
    "writeln",
];

fn is_program_call(c: &Call<'_>) -> bool {
    if c.class != CallClass::Other || c.name.is_empty() {
        return false;
    }
    // Instruction builders are not handlers: `set_admin_ix(..)` builds an
    // instruction the transaction sends later.
    if c.name.ends_with("_ix") || c.name.ends_with("_ixs") {
        return false;
    }
    if super::harness::METHODS.contains(&c.name.as_str()) {
        return false;
    }
    if c.expr.text.trim_end().ends_with('!') {
        return false;
    }
    !NOT_PROGRAM_CALLS.contains(&c.name.as_str())
}

pub fn uses_harness(ctx: &Ctx<'_, '_>) -> bool {
    drives_harness(ctx.trace)
}

pub fn drives_harness(trace: &Trace<'_>) -> bool {
    trace.ops.iter().any(|op| {
        op.call()
            .is_some_and(|c| super::harness::event(c).is_some())
    }) || (trace.dialect == Dialect::Rust && trace.calls().any(|(_, _, c)| is_program_call(c)))
}

#[cfg(test)]
mod phase_and_tautology_tests {
    use super::*;
    use rg_model::project::Project;

    fn with_trace(path: &str, src: &str, f: impl FnOnce(&Trace<'_>)) {
        let project = Project::from_sources(&[(path, src)]);
        let file = project.units[0].solana.as_ref().expect("a solana file");
        let scopes = super::super::trace::Scopes::new(&project);
        let test = file.functions.iter().find(|f| f.test).expect("a test");
        let tr = super::super::trace::build(&scopes, 0, test);
        f(&tr);
    }

    fn raws(path: &str, src: &str) -> Vec<Raw> {
        let project = Project::from_sources(&[(path, src)]);
        let file = project.units[0].solana.as_ref().expect("a solana file");
        let scopes = super::super::trace::Scopes::new(&project);
        let test = file.functions.iter().find(|f| f.test).expect("a test");
        let tr = super::super::trace::build(&scopes, 0, test);
        let env = Env::new(&project, &tr);
        let declared = crate::solana::Declared::default();
        let ctx = Ctx::new(&project, &tr, &env, "test", None, &declared);
        check_test(&ctx)
    }

    #[test]
    fn a_harness_event_alone_drives_a_test() {
        with_trace(
            "tests/t.rs",
            r#"
            #[test]
            fn test_a() {
                let mut svm = LiteSVM::new();
                svm.airdrop(&attacker.pubkey(), 1).unwrap();
            }
            "#,
            |tr| assert!(drives_harness(tr), "an airdrop is a harness event"),
        );
    }

    #[test]
    fn a_direct_program_call_alone_drives_a_rust_test() {
        with_trace(
            "tests/t.rs",
            r#"
            #[test]
            fn test_a() {
                let result = crate::instruction::set_admin(&attacker, 1);
                assert!(result.is_ok());
            }
            "#,
            |tr| assert!(drives_harness(tr), "a direct program call is a PoC"),
        );
    }

    #[test]
    fn a_typescript_unknown_call_with_no_harness_event_is_not_a_poc() {
        with_trace(
            "tests/t.ts",
            r#"
            import { Connection } from "@solana/web3.js";
            it("reads", async () => {
              helperFn("x");
            });
            "#,
            |tr| {
                assert_eq!(tr.dialect, Dialect::TypeScript);
                assert!(
                    !drives_harness(tr),
                    "a direct call in TypeScript is not a harness event"
                );
            },
        );
    }

    #[test]
    fn a_deliberate_false_assertion_is_not_reported_as_a_tautology() {
        let out = raws(
            "tests/t.rs",
            r#"
            #[test]
            fn test_a() {
                let mut svm = LiteSVM::new();
                svm.airdrop(&attacker.pubkey(), 1).unwrap();
                assert!(false);
                assert!(true);
            }
            "#,
        );
        let rg09: Vec<&Raw> = out.iter().filter(|r| r.rule == "RG09").collect();
        assert_eq!(rg09.len(), 1, "only `assert!(true)` is a tautology");
        assert!(rg09[0].evidence.contains("true"), "{}", rg09[0].evidence);
    }

    #[test]
    fn a_constant_division_is_evaluated() {
        let out = raws(
            "tests/t.rs",
            r#"
            #[test]
            fn test_a() {
                let mut svm = LiteSVM::new();
                svm.airdrop(&attacker.pubkey(), 1).unwrap();
                assert_eq!(4 / 2, 2);
            }
            "#,
        );
        assert!(
            out.iter().any(|r| r.rule == "RG09"),
            "4 / 2 == 2 is statically true: {:?}",
            out
        );
    }
}
