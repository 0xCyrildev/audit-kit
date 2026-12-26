use crate::cheatcall;
use crate::ir::{Expr, ExprKind, FnKind, Function, Pos, Stmt, StmtKind};
use crate::project::{Project, Suite, is_test_function};
use std::collections::HashMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum Phase {
    Setup,
    Test,
    Callback,
}

impl Phase {
    pub fn is_exploit(self) -> bool {
        matches!(self, Phase::Test | Phase::Callback)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CallClass {
    Cheat,
    StdCheat,
    Assert,
    Log,
    Builtin,
    Cast,
    Internal,
    External,
    Deploy(String),
}

#[derive(Debug, Clone)]
pub struct Call<'p> {
    pub expr: &'p Expr,
    pub class: CallClass,
    pub receiver: Option<&'p Expr>,
    pub method: String,
    pub args: &'p [Expr],
}

#[derive(Debug, Clone)]
pub enum OpKind<'p> {
    Call(Call<'p>),
    Assign {
        target: String,
        ty: Option<String>,
        value: Option<&'p Expr>,
    },
    Emit {
        event: String,
        args: &'p [Expr],
    },
}

#[derive(Debug, Clone)]
pub struct Op<'p> {
    pub kind: OpKind<'p>,
    pub phase: Phase,
    pub unit: usize,
    pub pos: Pos,
    pub function: String,
}

impl<'p> Op<'p> {
    pub fn call(&self) -> Option<&Call<'p>> {
        match &self.kind {
            OpKind::Call(c) => Some(c),
            _ => None,
        }
    }
}

pub const CHEAT_RECEIVERS: &[&str] = &["vm", "cheats", "hevm", "cheat", "cheatcodes", "VM"];

pub const STD_CHEATS: &[&str] = &[
    "deal",
    "hoax",
    "startHoax",
    "changePrank",
    "makeAddr",
    "makeAddrAndKey",
    "makeAccount",
    "skip",
    "rewind",
    "bound",
    "deployCode",
    "deployCodeTo",
    "label",
];

const BUILTINS: &[&str] = &[
    "keccak256",
    "sha256",
    "ripemd160",
    "ecrecover",
    "addmod",
    "mulmod",
    "blockhash",
    "blobhash",
    "gasleft",
    "selfdestruct",
    "revert",
];

const BUILTIN_RECEIVERS: &[&str] = &["abi", "string", "bytes", "block", "msg", "tx"];

const LOG_RECEIVERS: &[&str] = &["console", "console2", "safeconsole"];

pub fn is_assert_name(name: &str) -> bool {
    name.starts_with("assert")
        || name == "require"
        || name == "fail"
        || name.starts_with("expectRevert")
        || name.starts_with("expectPartialRevert")
        || name == "expectEmit"
        || name == "expectEmitAnonymous"
        || name == "expectCall"
}

#[derive(Debug)]
pub struct Trace<'p> {
    pub ops: Vec<Op<'p>>,
    pub test: &'p Function,
    pub test_pos: usize,
}

impl<'p> Trace<'p> {
    pub fn calls(&self) -> impl Iterator<Item = (usize, &Op<'p>, &Call<'p>)> {
        self.ops
            .iter()
            .enumerate()
            .filter_map(|(i, op)| op.call().map(|c| (i, op, c)))
    }
}

#[derive(Debug, Clone, Copy)]
pub enum Sender<'p> {
    This,
    Switched(&'p Expr),
}

pub fn replay_senders<'p>(trace: &Trace<'p>) -> (Vec<Option<Sender<'p>>>, Vec<(usize, &'p Expr)>) {
    let mut senders = vec![None; trace.ops.len()];
    let mut switches = Vec::new();
    let mut once: Option<&'p Expr> = None;
    let mut persistent: Option<&'p Expr> = None;
    let mut phase = Phase::Setup;
    for (i, op) in trace.ops.iter().enumerate() {
        if op.phase != phase {
            phase = op.phase;
            once = None;
            persistent = None;
        }
        let Some(call) = op.call() else { continue };
        let first = call.args.first();
        match (&call.class, call.method.as_str()) {
            (CallClass::Cheat, "prank") | (CallClass::StdCheat, "hoax") => {
                if let Some(a) = first {
                    once = Some(a);
                    switches.push((i, a));
                }
            }
            (CallClass::Cheat, "startPrank")
            | (CallClass::Cheat, "changePrank")
            | (CallClass::StdCheat, "changePrank")
            | (CallClass::StdCheat, "startHoax") => {
                if let Some(a) = first {
                    persistent = Some(a);
                    switches.push((i, a));
                }
            }
            (CallClass::Cheat, "broadcast") => {
                once = first;
                if let Some(a) = first {
                    switches.push((i, a));
                }
            }
            (CallClass::Cheat, "startBroadcast") => {
                persistent = first;
                if let Some(a) = first {
                    switches.push((i, a));
                }
            }
            (CallClass::Cheat, "stopPrank") | (CallClass::Cheat, "stopBroadcast") => {
                persistent = None;
            }
            (CallClass::External, _) | (CallClass::Deploy(_), _) => {
                senders[i] = Some(match once.take().or(persistent) {
                    Some(e) => Sender::Switched(e),
                    None => Sender::This,
                });
            }
            _ => {}
        }
    }
    (senders, switches)
}

const MAX_INLINE_DEPTH: usize = 8;

pub struct SuiteBase<'p> {
    setup: Vec<Op<'p>>,
    callbacks: Vec<Op<'p>>,
    positions: HashMap<String, usize>,
    values: HashMap<String, &'p Expr>,
}

impl<'p> SuiteBase<'p> {
    pub fn new(project: &'p Project, suite: &Suite<'p>) -> SuiteBase<'p> {
        let mut positions = HashMap::new();
        for (pos, located) in suite.linear.iter().enumerate() {
            for f in &located.contract.functions {
                if f.body.is_some() {
                    positions.entry(f.name.clone()).or_insert(pos);
                }
            }
        }
        let mut b = Builder {
            project,
            suite,
            ops: Vec::new(),
            stack: Vec::new(),
            values: HashMap::new(),
        };

        // Most base first: initializers and constructors run base to derived.
        for (pos, located) in suite.linear.iter().enumerate().rev() {
            for var in &located.contract.vars {
                if let Some(init) = &var.init {
                    b.visit(init, Phase::Setup, located.unit, "<state>");
                }
                b.bind(&var.name, var.init.as_ref());
                b.ops.push(Op {
                    kind: OpKind::Assign {
                        target: var.name.clone(),
                        ty: Some(var.ty.clone()),
                        value: var.init.as_ref(),
                    },
                    phase: Phase::Setup,
                    unit: located.unit,
                    pos: var.pos,
                    function: "<state>".to_string(),
                });
            }
            if let Some(ctor) = located
                .contract
                .functions
                .iter()
                .find(|f| f.kind == FnKind::Constructor)
            {
                b.walk_function(pos, ctor, Phase::Setup);
            }
        }
        if let Some((pos, set_up)) = suite.function("setUp") {
            b.walk_function(pos, set_up, Phase::Setup);
        }
        let setup = std::mem::take(&mut b.ops);
        let values = b.values.clone();

        let mut seen: std::collections::HashSet<&str> = std::collections::HashSet::new();
        for (pos, located) in suite.linear.iter().enumerate() {
            for f in &located.contract.functions {
                let callback = matches!(f.kind, FnKind::Fallback | FnKind::Receive)
                    || (f.kind == FnKind::Function
                        && f.is_externally_callable()
                        && !is_test_function(f)
                        && f.name != "setUp"
                        && !f.name.starts_with("invariant")
                        && !f.name.starts_with("test"));
                if callback && f.body.is_some() && seen.insert(f.name.as_str()) {
                    b.walk_function(pos, f, Phase::Callback);
                }
            }
        }
        SuiteBase {
            setup,
            callbacks: b.ops,
            positions,
            values,
        }
    }

    fn position(&self, name: &str) -> Option<usize> {
        self.positions.get(name).copied()
    }
}

struct Builder<'p, 's> {
    project: &'p Project,
    suite: &'s Suite<'p>,
    ops: Vec<Op<'p>>,
    stack: Vec<(usize, String)>,
    values: HashMap<String, &'p Expr>,
}

pub fn build<'p>(project: &'p Project, suite: &Suite<'p>, test: &'p Function) -> Trace<'p> {
    let base = SuiteBase::new(project, suite);
    build_with(project, suite, test, &base)
}

pub fn build_with<'p>(
    project: &'p Project,
    suite: &Suite<'p>,
    test: &'p Function,
    base: &SuiteBase<'p>,
) -> Trace<'p> {
    let found = base
        .position(&test.name)
        .or_else(|| suite.function(&test.name).map(|(pos, _)| pos));
    let test_pos = found.unwrap_or(0);
    let mut b = Builder {
        project,
        suite,
        ops: base.setup.clone(),
        stack: Vec::new(),
        values: base.values.clone(),
    };
    if found.is_some() {
        b.walk_function(test_pos, test, Phase::Test);
    }
    b.ops.extend(base.callbacks.iter().cloned());
    Trace {
        ops: b.ops,
        test,
        test_pos,
    }
}

impl<'p> Builder<'p, '_> {
    fn bind(&mut self, name: &str, value: Option<&'p Expr>) {
        match value {
            Some(v) => self.values.insert(name.to_string(), v),
            None => self.values.remove(name),
        };
    }

    fn cheatcode(&self, callee: &'p Expr, args: &'p [Expr]) -> Option<(String, &'p [Expr])> {
        let resolve = |n: &str| self.values.get(n).copied();
        if let Some(found) = cheatcall::low_level(callee, args, &resolve) {
            return Some(found);
        }
        match &callee.kind {
            ExprKind::Member(base, method) if cheatcall::is_cheat_address(base, &resolve) => {
                Some((method.clone(), args))
            }
            _ => None,
        }
    }

    fn walk_function(&mut self, pos: usize, f: &'p Function, phase: Phase) {
        if self.stack.len() >= MAX_INLINE_DEPTH
            || self.stack.iter().any(|(p, n)| *p == pos && *n == f.name)
        {
            return;
        }
        self.walk_modified(pos, f, 0, phase);
    }

    fn walk_modified(&mut self, pos: usize, f: &'p Function, from: usize, phase: Phase) {
        for (i, name) in f.modifiers.iter().enumerate().skip(from) {
            let Some((mpos, m)) = self.suite.function(name) else {
                continue;
            };
            if m.kind != FnKind::Modifier || self.stack.iter().any(|(p, n)| *p == mpos && n == name)
            {
                continue;
            }
            let Some(body) = &m.body else { continue };
            let unit = self.suite.linear[mpos].unit;
            self.stack.push((mpos, name.clone()));
            for stmt in body {
                if matches!(stmt.kind, StmtKind::Placeholder) {
                    self.walk_modified(pos, f, i + 1, phase);
                } else {
                    self.walk_stmt(stmt, phase, unit, name);
                }
            }
            self.stack.pop();
            return;
        }
        let Some(body) = &f.body else { return };
        let unit = self.suite.linear[pos].unit;
        self.stack.push((pos, f.name.clone()));
        for stmt in body {
            self.walk_stmt(stmt, phase, unit, &f.name);
        }
        self.stack.pop();
    }

    fn walk_stmt(&mut self, stmt: &'p Stmt, phase: Phase, unit: usize, function: &str) {
        match &stmt.kind {
            StmtKind::Expr(e) => self.visit(e, phase, unit, function),
            StmtKind::Decl { vars, init } => {
                if let Some(init) = init {
                    self.visit(init, phase, unit, function);
                }
                for (name, ty) in vars {
                    if name.is_empty() {
                        continue;
                    }
                    self.bind(name, init.as_ref());
                    self.ops.push(Op {
                        kind: OpKind::Assign {
                            target: name.clone(),
                            ty: Some(ty.clone()),
                            value: init.as_ref(),
                        },
                        phase,
                        unit,
                        pos: stmt.pos,
                        function: function.to_string(),
                    });
                }
            }
            StmtKind::Emit { event, args } => {
                for a in args {
                    self.visit(a, phase, unit, function);
                }
                self.ops.push(Op {
                    kind: OpKind::Emit {
                        event: event.clone(),
                        args,
                    },
                    phase,
                    unit,
                    pos: stmt.pos,
                    function: function.to_string(),
                });
            }
            StmtKind::Return(Some(e)) => self.visit(e, phase, unit, function),
            StmtKind::Return(None)
            | StmtKind::Revert
            | StmtKind::Assembly
            | StmtKind::Placeholder => {}
        }
    }

    fn visit(&mut self, e: &'p Expr, phase: Phase, unit: usize, function: &str) {
        match &e.kind {
            ExprKind::Call { callee, args, .. } => {
                for child in callee.children() {
                    self.visit(child, phase, unit, function);
                }
                for a in args {
                    self.visit(a, phase, unit, function);
                }
                let (mut class, receiver, mut method, inline) = self.classify(callee);
                let mut args = args.as_slice();
                if class == CallClass::External
                    && let Some((name, given)) = self.cheatcode(callee, args)
                {
                    class = if is_assert_name(&name) {
                        CallClass::Assert
                    } else {
                        CallClass::Cheat
                    };
                    method = name;
                    args = given;
                }
                self.ops.push(Op {
                    kind: OpKind::Call(Call {
                        expr: e,
                        class,
                        receiver,
                        method,
                        args,
                    }),
                    phase,
                    unit,
                    pos: e.pos,
                    function: function.to_string(),
                });
                if let Some((pos, f)) = inline {
                    self.walk_function(pos, f, phase);
                }
            }
            ExprKind::Assign(lhs, rhs) => {
                self.visit(rhs, phase, unit, function);
                for child in lhs.children() {
                    self.visit(child, phase, unit, function);
                }
                self.bind(&crate::identity::key(lhs), Some(rhs));
                self.ops.push(Op {
                    kind: OpKind::Assign {
                        target: crate::identity::key(lhs),
                        ty: None,
                        value: Some(rhs),
                    },
                    phase,
                    unit,
                    pos: e.pos,
                    function: function.to_string(),
                });
            }
            _ => {
                for child in e.children() {
                    self.visit(child, phase, unit, function);
                }
            }
        }
    }

    #[allow(clippy::type_complexity)]
    fn classify(
        &self,
        callee: &'p Expr,
    ) -> (
        CallClass,
        Option<&'p Expr>,
        String,
        Option<(usize, &'p Function)>,
    ) {
        let current = self.stack.last().map(|(p, _)| *p).unwrap_or(0);
        match &callee.kind {
            ExprKind::New(ty) => (CallClass::Deploy(ty.clone()), None, "new".to_string(), None),
            ExprKind::Type(ty) => (CallClass::Cast, None, ty.clone(), None),
            ExprKind::Ident(name) => {
                if let Some(found) = self.suite.function(name) {
                    return (CallClass::Internal, None, name.clone(), Some(found));
                }
                let class = if is_assert_name(name) || name == "assert" {
                    CallClass::Assert
                } else if STD_CHEATS.contains(&name.as_str()) {
                    CallClass::StdCheat
                } else if BUILTINS.contains(&name.as_str()) {
                    CallClass::Builtin
                } else if name.starts_with(|c: char| c.is_ascii_uppercase()) {
                    CallClass::Cast
                } else {
                    CallClass::Internal
                };
                (class, None, name.clone(), None)
            }
            ExprKind::Member(base, method) => {
                if let Some(r) = base.as_ident() {
                    if CHEAT_RECEIVERS.contains(&r) {
                        let class = if is_assert_name(method) {
                            CallClass::Assert
                        } else {
                            CallClass::Cheat
                        };
                        return (class, Some(base), method.clone(), None);
                    }
                    if LOG_RECEIVERS.contains(&r) {
                        return (CallClass::Log, Some(base), method.clone(), None);
                    }
                    if BUILTIN_RECEIVERS.contains(&r) || self.project.is_library(r) {
                        return (CallClass::Builtin, Some(base), method.clone(), None);
                    }
                    if r == "super" {
                        let found = self.suite.function_after(current, method);
                        return (CallClass::Internal, None, method.clone(), found);
                    }
                    if let Some(pos) = self.suite.position_of(r) {
                        let found = self.suite.linear[pos]
                            .contract
                            .function(method)
                            .map(|f| (pos, f));
                        return (CallClass::Internal, None, method.clone(), found);
                    }
                }
                if matches!(base.kind, ExprKind::Type(_)) {
                    return (CallClass::Builtin, Some(base), method.clone(), None);
                }
                (CallClass::External, Some(base), method.clone(), None)
            }
            _ => (CallClass::External, None, String::new(), None),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn trace_of(src: &str) -> Vec<String> {
        let p = Project::from_sources(&[("t.sol", src)]);
        let suites = p.suites();
        let s = &suites[0];
        let t = build(&p, s, s.tests[0]);
        t.ops
            .iter()
            .filter_map(|op| match &op.kind {
                OpKind::Call(c) => Some(format!("{:?}:{:?}:{}", op.phase, c.class, c.method)),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn helpers_are_inlined_and_phases_assigned() {
        let ops = trace_of(
            r#"
            contract T {
                function setUp() public { vm.createSelectFork("x", 1); }
                function test_a() public { _go(); assertEq(1, 1); }
                function _go() internal { vm.prank(bob); pool.swap(1); }
                function onFlashLoan() external { deal(address(t), address(this), 1); }
            }
        "#,
        );
        assert_eq!(
            ops,
            vec![
                "Setup:Cheat:createSelectFork",
                "Test:Internal:_go",
                "Test:Cheat:prank",
                "Test:External:swap",
                "Test:Assert:assertEq",
                "Callback:Cast:address",
                "Callback:Cast:address",
                "Callback:StdCheat:deal",
            ]
        );
    }

    #[test]
    fn nested_calls_run_before_the_outer_call() {
        let ops = trace_of(
            "contract T { function test_a() public { vault.withdraw(token.balanceOf(me)); } }",
        );
        assert_eq!(
            ops,
            vec!["Test:External:balanceOf", "Test:External:withdraw"]
        );
    }

    #[test]
    fn super_calls_resolve_to_the_base_definition() {
        let p = Project::from_sources(&[(
            "t.sol",
            r#"
            abstract contract B { function setUp() public virtual { vm.store(a, b, c); } }
            contract T is B {
                function setUp() public override { super.setUp(); }
                function test_a() public {}
            }
        "#,
        )]);
        let suites = p.suites();
        let t = build(&p, &suites[0], suites[0].tests[0]);
        assert!(
            t.ops
                .iter()
                .any(|op| matches!(&op.kind, OpKind::Call(c) if c.method == "store"))
        );
    }

    #[test]
    fn modifiers_wrap_the_test_body() {
        let ops = trace_of(
            r#"
            contract T {
                modifier balanceLog() { a.balanceOf(me); _; a.balanceOf(me); }
                modifier other() { emitIt(); _; }
                function test_a() public balanceLog other { pool.swap(1); }
            }
        "#,
        );
        assert_eq!(
            ops,
            vec![
                "Test:External:balanceOf",
                "Test:Internal:emitIt",
                "Test:External:swap",
                "Test:External:balanceOf",
            ]
        );
    }

    #[test]
    fn recursion_does_not_loop() {
        let ops = trace_of(
            "contract T { function test_a() public { f(); } function f() internal { f(); } }",
        );
        assert_eq!(ops, vec!["Test:Internal:f", "Test:Internal:f"]);
    }
}
