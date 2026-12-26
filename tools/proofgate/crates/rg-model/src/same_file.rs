use crate::identity::{
    compact, is_address_literal, is_attacker_name, is_mock_name, is_read_method, key,
};
use crate::ir::{Contract, ContractKind, Expr, ExprKind, FnKind, Function, Stmt, StmtKind};
use crate::trace::{CallClass, OpKind, Sender, Trace, replay_senders};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SameFile {
    Helper,
    Target { why: String, certain: bool },
}

#[derive(Debug, Clone, Default)]
pub struct Evidence {
    accounts: Option<String>,
    gate: Option<String>,
    drives: Option<String>,
    reenters: Option<String>,
    calls_own: Option<String>,
    passive: bool,
    deployers: BTreeSet<String>,
    handed_to: Option<String>,
    driven_by: Option<String>,
    exploit_call: Option<String>,
    other_target: Option<String>,
}

impl Evidence {
    pub fn judge(&self, is_attacker: impl Fn(&str) -> bool) -> SameFile {
        let by_attacker = self.deployers.iter().any(|d| is_attacker(d));
        let target = |why: String, certain: bool| SameFile::Target { why, certain };
        if let Some(state) = &self.accounts {
            // An exploit helper has one user and keeps no ledger of callers.
            if let Some(call) = &self.reenters {
                return target(
                    format!(
                        "it keeps state per caller (`{state}`), but a callback in it calls `{call}`, as an attack contract does"
                    ),
                    false,
                );
            }
            if by_attacker {
                return target(
                    format!("it keeps state per caller (`{state}`), but the attacker deploys it"),
                    false,
                );
            }
            return target(format!("it keeps state per caller (`{state}`)"), true);
        }
        if self.passive || self.reenters.is_some() {
            return SameFile::Helper;
        }
        if let Some(call) = &self.drives {
            if let Some(gate) = &self.gate {
                return target(
                    format!(
                        "it calls `{call}`, as an attack contract does, but it also checks its caller (`{gate}`)"
                    ),
                    false,
                );
            }
            if let Some(user) = &self.handed_to {
                return target(
                    format!(
                        "it calls `{call}`, as an attack contract does, but the test hands it to `{user}`"
                    ),
                    false,
                );
            }
            return SameFile::Helper;
        }
        if by_attacker {
            return match &self.gate {
                Some(gate) => target(
                    format!("it checks its caller (`{gate}`), but the attacker deploys it"),
                    false,
                ),
                None => SameFile::Helper,
            };
        }
        if let Some(by) = &self.driven_by {
            return target(
                format!("the test hands it to `{by}`, which calls into it"),
                true,
            );
        }
        if let Some(call) = &self.calls_own {
            return target(
                format!("it calls `{call}`, and the test does not show whose contract that is"),
                false,
            );
        }
        if let Some(call) = &self.exploit_call {
            // The exploit calls its own helpers too.
            return match &self.other_target {
                Some(other) => target(
                    format!("the exploit calls `{call}`, but it also acts on `{other}`"),
                    false,
                ),
                None => target(format!("the exploit calls `{call}`"), true),
            };
        }
        if let Some(gate) = &self.gate {
            return target(format!("it checks its caller (`{gate}`)"), true);
        }
        target(
            "the test deploys it, but the exploit never calls it directly".to_string(),
            false,
        )
    }

    pub fn is_plain_ledger(&self) -> bool {
        self.accounts.is_some() && self.drives.is_none() && self.reenters.is_none()
    }
}

pub fn read<'p>(
    file: &'p [Contract],
    trace: &Trace<'p>,
    type_of: impl Fn(&str) -> Option<String>,
    is_fixed: impl Fn(&str) -> bool,
) -> BTreeMap<String, Evidence> {
    let names: BTreeSet<&str> = file
        .iter()
        .filter(|c| matches!(c.kind, ContractKind::Contract | ContractKind::Abstract))
        .map(|c| c.name.as_str())
        .collect();
    let mut out: BTreeMap<String, Evidence> = BTreeMap::new();
    // type -> the contract types and fixed addresses the test hands it.
    let mut given: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    // The contracts the exploit calls to change state: (type, key).
    let mut acted_on: Vec<(String, String)> = Vec::new();
    let (senders, _) = replay_senders(trace);
    for (i, op) in trace.ops.iter().enumerate() {
        let OpKind::Call(c) = &op.kind else { continue };
        let ty = match &c.class {
            CallClass::Deploy(t) => {
                let t = t.trim().to_string();
                if names.contains(t.as_str()) {
                    let by = match senders[i] {
                        Some(Sender::Switched(e)) => key(e),
                        _ => "this".to_string(),
                    };
                    out.entry(t.clone()).or_default().deployers.insert(by);
                }
                Some(t)
            }
            CallClass::External => c.receiver.and_then(|r| type_of(&key(r))),
            _ => continue,
        };
        let Some(ty) = ty else { continue };
        let deploy = matches!(c.class, CallClass::Deploy(_));
        let registers = !deploy && c.method.starts_with("set");
        for arg in c.args {
            let k = key(arg);
            let arg_ty = type_of(&k);
            if let Some(t) = &arg_ty {
                if *t == ty {
                    continue;
                }
                if (deploy || registers) && names.contains(t.as_str()) && !is_attacker_name(&ty) {
                    let e = out.entry(t.clone()).or_default();
                    e.handed_to.get_or_insert_with(|| ty.clone());
                }
                if !is_mock_name(t) && !is_mock_name(&k) {
                    given.entry(ty.clone()).or_default().insert(t.clone());
                }
            } else if is_address_literal(arg) || is_fixed(&k) {
                given.entry(ty.clone()).or_default().insert(k);
            }
        }
        if deploy
            || !op.phase.is_exploit()
            || is_read_method(&c.method)
            || Reader::new(file, &ty).is_some_and(|r| r.is_getter(&c.method))
        {
            continue;
        }
        if !TOKEN_METHODS.contains(&c.method.as_str()) && !is_mock_name(&ty) {
            acted_on.push((ty.clone(), c.receiver.map(key).unwrap_or_default()));
        }
        if names.contains(ty.as_str()) {
            let e = out.entry(ty).or_default();
            if e.exploit_call.is_none() {
                e.exploit_call = Some(format!(
                    "{}.{}",
                    c.receiver.map(key).unwrap_or_default(),
                    c.method
                ));
            }
        }
    }
    let used: Vec<String> = out.keys().cloned().collect();
    for t in &used {
        let handed = given.get(t).is_some_and(|g| !g.is_empty());
        let body = Reader::new(file, t).map(|r| r.read(handed));
        if let (Some(b), Some(e)) = (body, out.get_mut(t)) {
            e.accounts = b.accounts;
            e.gate = b.gate;
            e.drives = b.drives;
            e.reenters = b.reenters;
            e.calls_own = b.calls_own;
            e.passive = b.passive;
            e.other_target = acted_on
                .iter()
                .find(|(o, _)| o != t)
                .map(|(_, k)| k.clone());
        }
    }
    // Who calls into whom, once every body has been read.
    let mut driven: Vec<(String, String)> = Vec::new();
    for t in &used {
        let acts = out[t].drives.is_some() || out[t].reenters.is_some();
        for g in given.get(t).into_iter().flatten() {
            if acts && out.contains_key(g) {
                driven.push((g.clone(), t.clone()));
            }
        }
    }
    for (target, by) in driven {
        if let Some(e) = out.get_mut(&target) {
            // Being handed to a contract that acts like an exploit helper does not
            // make this one part of the protocol: helpers are chained too.
            if e.handed_to.as_deref() == Some(by.as_str()) {
                e.handed_to = None;
            }
            e.driven_by.get_or_insert(by);
        }
    }
    out
}

const TOKEN_METHODS: &[&str] = &[
    "transfer",
    "transferFrom",
    "safeTransfer",
    "safeTransferFrom",
    "safeTransferETH",
    "sendValue",
    "send",
    "approve",
    "safeApprove",
    "forceApprove",
    "increaseAllowance",
    "decreaseAllowance",
    "safeIncreaseAllowance",
    "safeDecreaseAllowance",
    "permit",
    "mint",
    "burn",
    "burnFrom",
];

fn is_callback(f: &Function) -> bool {
    let n = f.name.as_str();
    matches!(f.kind, FnKind::Receive | FnKind::Fallback)
        || n.strip_prefix("on")
            .is_some_and(|r| r.starts_with(|c: char| c.is_ascii_uppercase()))
        || n.ends_with("Callback")
        || n.ends_with("V2Call")
        || n.ends_with("SwapCall")
        || matches!(
            n,
            "pancakeCall"
                | "tokensReceived"
                | "tokensToSend"
                | "executeOperation"
                | "receiveFlashLoan"
                | "receiveTokens"
                | "callFunction"
        )
}

fn is_caller(e: &Expr) -> bool {
    let t = key(e);
    t == "msg.sender" || t == "_msgSender()"
}

#[derive(Default)]
struct Body {
    accounts: Option<String>,
    gate: Option<String>,
    drives: Option<String>,
    reenters: Option<String>,
    calls_own: Option<String>,
    passive: bool,
}

struct Reader<'p> {
    linear: Vec<&'p Contract>,
    unread_base: bool,
    state: BTreeMap<&'p str, (&'p str, bool)>,
    own: BTreeSet<String>,
}

struct Scope<'p> {
    types: BTreeMap<&'p str, &'p str>,
    callers: BTreeSet<&'p str>,
    callback: bool,
    handed: bool,
}

const MAX_DEPTH: usize = 6;

impl<'p> Reader<'p> {
    fn new(file: &'p [Contract], name: &str) -> Option<Reader<'p>> {
        let mut linear: Vec<&'p Contract> = Vec::new();
        let mut unread_base = false;
        let mut todo = vec![name.to_string()];
        while let Some(n) = todo.pop() {
            match file.iter().find(|c| c.name == n) {
                Some(c) if linear.iter().any(|l| l.name == c.name) => {}
                Some(c) => {
                    linear.push(c);
                    todo.extend(c.bases.iter().cloned());
                }
                None => {
                    let interface =
                        n.starts_with('I') && n[1..].starts_with(|c: char| c.is_ascii_uppercase());
                    unread_base |= !interface;
                }
            }
        }
        if linear.is_empty() {
            return None;
        }
        let mut state = BTreeMap::new();
        let mut own = BTreeSet::new();
        for c in &linear {
            for v in &c.vars {
                let fixed = v.init.as_ref().is_some_and(is_address_literal);
                state.insert(v.name.as_str(), (v.ty.as_str(), fixed));
                if v.init.as_ref().is_some_and(creates) {
                    own.insert(v.name.clone());
                }
            }
            for f in &c.functions {
                for s in f.body.iter().flatten() {
                    each_expr(s, &mut |e| {
                        if let ExprKind::Assign(l, r) = &e.kind
                            && creates(r)
                        {
                            own.insert(key(l));
                        }
                    });
                }
            }
        }
        Some(Reader {
            linear,
            unread_base,
            state,
            own,
        })
    }

    fn function(&self, name: &str) -> Option<&'p Function> {
        self.linear.iter().find_map(|c| c.function(name))
    }

    fn is_getter(&self, method: &str) -> bool {
        self.state.contains_key(method) && self.function(method).is_none()
    }

    fn read(&self, handed: bool) -> Body {
        let mut b = Body::default();
        let mut callable = false;
        for f in self.linear.iter().flat_map(|c| &c.functions) {
            let Some(body) = &f.body else { continue };
            let callback = is_callback(f);
            callable |= f.is_externally_callable() && f.kind == FnKind::Function && !callback;
            if b.gate.is_none()
                && !callback
                && let Some(m) = f.modifiers.iter().find(|m| {
                    m.strip_prefix("only")
                        .is_some_and(|r| r.starts_with(|c: char| c.is_ascii_uppercase()))
                })
            {
                b.gate = Some(m.clone());
            }
            let mut stack = Vec::new();
            self.walk(f, body, callback, handed, &mut stack, &mut b);
        }
        b.passive = !callable && !self.unread_base;
        b
    }

    fn walk(
        &self,
        f: &'p Function,
        body: &'p [Stmt],
        callback: bool,
        handed: bool,
        stack: &mut Vec<&'p str>,
        out: &mut Body,
    ) {
        if stack.len() >= MAX_DEPTH || stack.contains(&f.name.as_str()) {
            return;
        }
        stack.push(&f.name);
        let mut scope = Scope {
            types: f
                .params
                .iter()
                .map(|(n, t)| (n.as_str(), t.as_str()))
                .collect(),
            callers: BTreeSet::new(),
            callback,
            handed,
        };
        for s in body {
            if let StmtKind::Decl { vars, init } = &s.kind {
                for (n, t) in vars {
                    scope.types.insert(n, t);
                    if init.as_ref().is_some_and(is_caller) {
                        scope.callers.insert(n);
                    }
                }
            }
            each_expr(s, &mut |e| {
                self.expr(e, &scope, out);
                // A callback's helper functions run inside the callback.
                if callback
                    && let ExprKind::Call { callee, .. } = &e.kind
                    && let Some(n) = local_callee(callee)
                    && let Some(g) = self.function(n)
                    && let Some(b) = &g.body
                {
                    self.walk(g, b, true, handed, stack, out);
                }
            });
        }
        stack.pop();
    }

    fn expr(&self, e: &'p Expr, s: &Scope<'p>, out: &mut Body) {
        let caller = |x: &Expr| is_caller(x) || x.as_ident().is_some_and(|n| s.callers.contains(n));
        match &e.kind {
            ExprKind::Index(_, idx) if !s.callback && idx.iter().any(caller) => {
                out.accounts.get_or_insert_with(|| compact(&e.text));
            }
            ExprKind::Binary(l, op, r) if !s.callback && (op == "==" || op == "!=") => {
                let other = match (caller(l), caller(r)) {
                    (true, false) => r,
                    (false, true) => l,
                    _ => return,
                };
                let o = key(other);
                if o != "tx.origin" && o != "this" {
                    out.gate.get_or_insert_with(|| compact(&e.text));
                }
            }
            ExprKind::Call { callee, args, .. } => {
                if let Some(n) = local_callee(callee) {
                    // `_mint(msg.sender, shares)`: a ledger kept by a base.
                    let ledger = ["_mint", "_burn", "_transfer", "_deposit", "_withdraw"];
                    if !s.callback && ledger.contains(&n) && args.iter().any(caller) {
                        out.accounts.get_or_insert_with(|| compact(&e.text));
                    }
                    return;
                }
                let Some((call, given)) = self.acts_on(callee, args, s) else {
                    return;
                };
                if !given {
                    out.calls_own.get_or_insert(call);
                } else if s.callback {
                    out.reenters.get_or_insert(call);
                } else {
                    out.drives.get_or_insert(call);
                }
            }
            _ => {}
        }
    }

    fn acts_on(&self, callee: &Expr, args: &[Expr], s: &Scope<'p>) -> Option<(String, bool)> {
        let ExprKind::Member(callee_base, method) = &callee.kind else {
            return None;
        };
        let base = match &callee_base.kind {
            ExprKind::Index(b, _) => b,
            _ => callee_base,
        };
        let k = key(base);
        let named = s
            .types
            .get(k.as_str())
            .copied()
            .or_else(|| self.state.get(k.as_str()).map(|(t, _)| *t));
        let cast = matches!(&base.kind, ExprKind::Call { callee, args, .. }
            if args.len() == 1 && matches!(&callee.kind, ExprKind::Ident(n)
                if n.starts_with(|c: char| c.is_ascii_uppercase())));
        let from_caller = is_caller(base) || s.callers.contains(k.as_str());
        let low_level = matches!(
            method.as_str(),
            "call" | "functionCall" | "functionCallWithValue"
        );
        if low_level {
            // `to.call{value: x}("")` sends ether and calls nothing.
            let data = args.first().map(|a| compact(&a.text)).unwrap_or_default();
            if matches!(
                data.as_str(),
                "" | "\"\"" | "''" | "hex\"\"" | "newbytes(0)"
            ) {
                return None;
            }
        } else {
            // `Bank[] banks; banks.push(b)` is not a call into a contract.
            let element = matches!(callee_base.kind, ExprKind::Index(..));
            let contract_typed = named.is_some_and(|t| {
                t.starts_with(|c: char| c.is_ascii_uppercase()) && (element || !t.contains('['))
            });
            if !(cast || contract_typed) {
                return None;
            }
            if is_read_method(method) || TOKEN_METHODS.contains(&method.as_str()) {
                return None;
            }
            // Wrapping ether is not acting on a target either.
            if matches!(method.as_str(), "deposit" | "withdraw")
                && [k.as_str(), named.unwrap_or("")]
                    .iter()
                    .any(|n| n.to_ascii_lowercase().contains("weth"))
            {
                return None;
            }
        }
        let fixed = is_address_literal(base) || self.state.get(k.as_str()).is_some_and(|v| v.1);
        let mock = is_mock_name(&k) || named.is_some_and(is_mock_name);
        let given = from_caller || fixed || (s.handed && !mock && !self.own.contains(&k));
        Some((format!("{k}.{method}"), given))
    }
}

fn creates(e: &Expr) -> bool {
    matches!(e.kind, ExprKind::New(_)) || e.children().into_iter().any(creates)
}

fn local_callee(callee: &Expr) -> Option<&str> {
    match &callee.kind {
        ExprKind::Ident(n) => Some(n),
        ExprKind::Member(b, m) if matches!(b.as_ident(), Some("this" | "super")) => Some(m),
        _ => None,
    }
}

fn each_expr<'p>(s: &'p Stmt, f: &mut dyn FnMut(&'p Expr)) {
    fn go<'p>(e: &'p Expr, f: &mut dyn FnMut(&'p Expr)) {
        f(e);
        for c in e.children() {
            go(c, f);
        }
    }
    match &s.kind {
        StmtKind::Expr(e) | StmtKind::Return(Some(e)) => go(e, f),
        StmtKind::Decl { init: Some(e), .. } => go(e, f),
        StmtKind::Emit { args, .. } => args.iter().for_each(|a| go(a, f)),
        _ => {}
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn body_of(source: &str, handed: bool) -> Body {
        let unit = Box::leak(Box::new(rg_frontend_sol::parse_source("T.sol", source)));
        Reader::new(&unit.contracts, "C").unwrap().read(handed)
    }

    fn body(members: &str) -> Body {
        body_of(&format!("contract C {{ Bank t; {members} }}"), true)
    }

    fn some(s: &str) -> Option<String> {
        Some(s.to_string())
    }

    #[test]
    fn callbacks_are_known_by_name() {
        for name in [
            "onERC721Received",
            "uniswapV3SwapCallback",
            "uniswapV2Call",
            "BiswapSwapCall",
            "executeOperation",
            "tokensReceived",
        ] {
            let b = body(&format!("function {name}() external {{ t.pull(); }}"));
            assert_eq!(b.reenters, some("t.pull"), "{name}");
            assert_eq!(b.drives, None, "{name}");
            assert!(b.passive, "{name}");
        }
        for f in ["receive() external payable", "fallback() external"] {
            let b = body(&format!("{f} {{ t.pull(); }}"));
            assert_eq!(b.reenters, some("t.pull"), "{f}");
        }
        for name in ["go", "once", "only", "callMe"] {
            let b = body(&format!("function {name}() external {{ t.pull(); }}"));
            assert_eq!(b.drives, some("t.pull"), "{name}");
            assert_eq!(b.reenters, None, "{name}");
            assert!(!b.passive, "{name}");
        }
    }

    #[test]
    fn a_contract_nobody_can_call_is_passive() {
        assert!(body("function f() internal { t.pull(); }").passive);
        assert!(body("constructor() { t.pull(); }").passive);
        assert!(!body("function f() public { }").passive);
        // A base the file does not show may add functions; an interface cannot.
        assert!(!body_of("contract C is Base { }", true).passive);
        assert!(body_of("contract C is IBase { }", true).passive);
    }

    #[test]
    fn a_ledger_is_state_kept_per_caller() {
        for (code, want) in [
            ("bal[msg.sender] = 1;", some("bal[msg.sender]")),
            ("address u = msg.sender; bal[u] = 1;", some("bal[u]")),
            ("_mint(msg.sender, 1);", some("_mint(msg.sender,1)")),
            ("_mint(to, 1);", None),
            ("_note(msg.sender);", None),
            ("bal[to] = 1;", None),
        ] {
            let f = |name: &str| format!("function {name}(address to) external {{ {code} }}");
            assert_eq!(body(&f("put")).accounts, want, "{code}");
            assert_eq!(
                body(&f("onTokenGot")).accounts,
                None,
                "in a callback: {code}"
            );
        }
    }

    #[test]
    fn a_gate_is_a_check_of_the_caller() {
        for (code, want) in [
            ("require(msg.sender == owner);", some("msg.sender==owner")),
            ("require(owner == msg.sender);", some("owner==msg.sender")),
            (
                "if (msg.sender != owner) revert();",
                some("msg.sender!=owner"),
            ),
            ("require(msg.sender == tx.origin);", None),
            ("require(msg.sender == address(this));", None),
            ("require(owner == other);", None),
            ("bool b = msg.sender > owner;", None),
        ] {
            let f = |name: &str| format!("function {name}() external {{ {code} }}");
            assert_eq!(body(&f("put")).gate, want, "{code}");
            assert_eq!(body(&f("onTokenGot")).gate, None, "in a callback: {code}");
        }
        let f = |name: &str, m: &str| format!("function {name}() external {m} {{ }}");
        assert_eq!(body(&f("put", "onlyOwner")).gate, some("onlyOwner"));
        assert_eq!(body(&f("put", "only")).gate, None);
        assert_eq!(body(&f("put", "nonReentrant")).gate, None);
        assert_eq!(body(&f("onTokenGot", "onlyPool")).gate, None);
    }

    #[test]
    fn what_counts_as_acting_on_a_contract() {
        for (code, want) in [
            ("t.pull();", some("t.pull")),
            // A cast is not part of the name.
            ("Bank(x).pull();", some("x.pull")),
            ("banks[0].pull();", some("banks.pull")),
            ("uint256 got = t.pull();", some("t.pull")),
            ("return t.pull();", some("t.pull")),
            ("emit Got(t.pull());", some("t.pull")),
            ("x.call(data);", some("x.call")),
            // A list, a number and a token transfer are not a target.
            ("banks.push(t);", None),
            ("uint256 n = 1; n.mulDiv(2);", None),
            ("t.transfer(x, 1);", None),
            ("t.approve(x, 1);", None),
            ("t.balanceOf(x);", None),
            ("x.call(\"\");", None),
            ("weth.deposit();", None),
            ("w.withdraw(1);", None),
        ] {
            let b = body(&format!(
                "Bank[] banks; IERC20 weth; IWETH w; function go(address x, bytes memory data) external returns (uint256) {{ {code} }}"
            ));
            assert_eq!(b.drives, want, "{code}");
            assert_eq!(b.calls_own, None, "{code}");
        }
        // The same names on an ordinary contract do count.
        assert_eq!(
            body("function go() external { t.deposit(); }").drives,
            some("t.deposit")
        );
    }

    #[test]
    fn whose_contract_it_acts_on() {
        let go = |vars: &str, code: &str| {
            format!("contract C {{ {vars} function go() external {{ {code} }} }}")
        };
        // Handed over by the test, fixed on the fork, or the caller itself.
        for (vars, code, handed) in [
            ("Bank t;", "t.pull();", true),
            (
                "Bank t = Bank(0x00000000000000000000000000000000000000A1);",
                "t.pull();",
                false,
            ),
            ("", "Bank(msg.sender).pull();", false),
            ("", "msg.sender.call(data);", false),
            ("", "address u = msg.sender; u.call(data);", false),
        ] {
            let b = body_of(&go(vars, code), handed);
            assert!(b.drives.is_some() && b.calls_own.is_none(), "{vars} {code}");
        }
        // Created by the contract, a mock, or of unknown origin.
        for (vars, code, handed) in [
            ("Bank t;", "t.pull();", false),
            ("Bank t = new Bank();", "t.pull();", true),
            ("Bank t;", "t = Bank(address(new Bank())); t.pull();", true),
            ("MockBank t;", "t.pull();", true),
            ("Bank mockBank;", "mockBank.pull();", true),
        ] {
            let b = body_of(&go(vars, code), handed);
            assert!(b.calls_own.is_some() && b.drives.is_none(), "{vars} {code}");
        }
    }

    #[test]
    fn a_callback_is_followed_into_its_own_functions() {
        for call in ["_again();", "this._again();", "super._again();"] {
            let b = body(&format!(
                "receive() external payable {{ {call} }} function _again() internal {{ t.pull(); }}"
            ));
            assert_eq!(b.reenters, some("t.pull"), "{call}");
        }
        // Two functions that call each other end.
        let b = body(
            "receive() external payable { a(); } function a() internal { b(); } function b() internal { a(); t.pull(); }",
        );
        assert_eq!(b.reenters, some("t.pull"));
    }

    #[test]
    fn a_callback_is_followed_to_a_fixed_depth() {
        let chain = |last: usize| {
            let mut code = "receive() external payable { f1(); }".to_string();
            for k in 1..last {
                code += &format!(" function f{k}() internal {{ f{}(); }}", k + 1);
            }
            body(&format!(
                "{code} function f{last}() internal {{ t.pull(); }}"
            ))
        };
        assert_eq!(chain(5).reenters, some("t.pull"));
        assert_eq!(chain(6).reenters, None);
    }

    #[test]
    fn a_state_variable_that_is_no_function_is_a_getter() {
        let source = "contract B { uint256 public pot; } contract C is B { uint256 seat; function win() external {} function seat() external {} }";
        let unit = rg_frontend_sol::parse_source("T.sol", source);
        let reader = Reader::new(&unit.contracts, "C").unwrap();
        assert!(reader.is_getter("pot"));
        for no in ["win", "seat", "other"] {
            assert!(!reader.is_getter(no), "{no}");
        }
    }

    #[test]
    fn only_a_contract_that_calls_nothing_is_a_plain_ledger() {
        let evidence = |accounts: bool, drives: bool, reenters: bool| Evidence {
            accounts: accounts.then(String::new),
            drives: drives.then(String::new),
            reenters: reenters.then(String::new),
            ..Evidence::default()
        };
        assert!(evidence(true, false, false).is_plain_ledger());
        for (a, d, r) in [
            (false, false, false),
            (true, true, false),
            (true, false, true),
            (false, true, true),
        ] {
            assert!(!evidence(a, d, r).is_plain_ledger(), "{a} {d} {r}");
        }
    }
}
