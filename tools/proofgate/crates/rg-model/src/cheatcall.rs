use crate::ir::{Expr, ExprKind, Lit};
use crate::trace::CHEAT_RECEIVERS;

pub const UNREADABLE: &str = "<unreadable cheatcode>";

const CHEAT_ADDRESS: &str = "0x7109709ecfa91a80626ff3989d68f67f5b1dd12d";

const CHEAT_CONSTANTS: &[&str] = &["VM_ADDRESS", "HEVM_ADDRESS", "CHEATCODE_ADDRESS"];

const SIGNATURES: &[(&str, &str)] = &[
    ("prank(address)", "0xca669fa7"),
    ("prank(address,address)", "0x47e50cce"),
    ("startPrank(address)", "0x06447d56"),
    ("startPrank(address,address)", "0x45b56078"),
    ("stopPrank()", "0x90c5013b"),
    ("store(address,bytes32,bytes32)", "0x70ca10bb"),
    ("etch(address,bytes)", "0xb4d6c782"),
    ("deal(address,uint256)", "0xc88a5e6d"),
    ("mockCall(address,bytes,bytes)", "0xb96213e4"),
    ("mockCall(address,uint256,bytes,bytes)", "0x81409b91"),
];

pub type Resolve<'a, 'p> = &'a dyn Fn(&str) -> Option<&'p Expr>;

const MAX_ALIASES: usize = 6;

pub fn is_cheat_address(e: &Expr, resolve: Resolve<'_, '_>) -> bool {
    cheat_address(e, resolve, 0)
}

fn cheat_address(e: &Expr, resolve: Resolve<'_, '_>, depth: usize) -> bool {
    if depth > MAX_ALIASES {
        return false;
    }
    match &e.kind {
        ExprKind::Ident(n) => {
            CHEAT_RECEIVERS.contains(&n.as_str())
                || CHEAT_CONSTANTS.contains(&n.as_str())
                || resolve(n).is_some_and(|v| cheat_address(v, resolve, depth + 1))
        }
        ExprKind::Member(_, n) => CHEAT_CONSTANTS.contains(&n.as_str()),
        ExprKind::Lit(Lit::Address | Lit::Number) => e.text.eq_ignore_ascii_case(CHEAT_ADDRESS),
        ExprKind::Lit(Lit::Str(s)) => s == "hevm cheat code",
        // A cast or the hash: `address(vm)`, `keccak256("hevm cheat code")`.
        ExprKind::Call { callee, args, .. } if args.len() == 1 => {
            let wraps = match &callee.kind {
                ExprKind::Type(_) => true,
                ExprKind::Ident(n) => {
                    matches!(n.as_str(), "payable" | "keccak256" | "bytes")
                        || n.starts_with(|c: char| c.is_ascii_uppercase())
                }
                _ => false,
            };
            wraps && cheat_address(&args[0], resolve, depth + 1)
        }
        ExprKind::Tuple(items) if items.len() == 1 => cheat_address(&items[0], resolve, depth + 1),
        _ => false,
    }
}

pub fn is_low_level(callee: &Expr) -> bool {
    matches!(
        &callee.kind,
        ExprKind::Member(_, how) if matches!(
            how.as_str(),
            "call" | "staticcall" | "delegatecall" | "functionCall" | "functionStaticCall"
        )
    )
}

pub fn low_level<'p>(
    callee: &'p Expr,
    args: &'p [Expr],
    resolve: Resolve<'_, 'p>,
) -> Option<(String, &'p [Expr])> {
    let ExprKind::Member(base, _) = &callee.kind else {
        return None;
    };
    if !is_low_level(callee) {
        return None;
    }
    let payload = args.first().and_then(|a| payload(a, resolve, 0));
    if is_cheat_address(base, resolve) {
        return Some(match payload {
            Some(p) => (p.method, p.args),
            None => (UNREADABLE.to_string(), args),
        });
    }
    payload
        .filter(|p| p.is_cheatcode)
        .map(|p| (p.method, p.args))
}

struct Payload<'p> {
    method: String,
    args: &'p [Expr],
    is_cheatcode: bool,
}

fn payload<'p>(e: &'p Expr, resolve: Resolve<'_, 'p>, depth: usize) -> Option<Payload<'p>> {
    if depth > MAX_ALIASES {
        return None;
    }
    let (callee, args) = match &e.kind {
        ExprKind::Ident(n) => return payload(resolve(n)?, resolve, depth + 1),
        ExprKind::Tuple(items) if items.len() == 1 => {
            return payload(&items[0], resolve, depth + 1);
        }
        ExprKind::Call { callee, args, .. } => (callee, args),
        _ => return None,
    };
    // `bytes(...)`: a cast around the payload.
    if matches!(&callee.kind, ExprKind::Type(t) if t == "bytes") && args.len() == 1 {
        return payload(&args[0], resolve, depth + 1);
    }
    let ExprKind::Member(_, how) = &callee.kind else {
        return None;
    };
    let first = args.first()?;
    let (function, rest) = match how.as_str() {
        "encodeWithSignature" => (signature(first, resolve, depth)?, &args[1..]),
        "encodeWithSelector" => (selector(first, resolve, depth)?, &args[1..]),
        "encodeCall" => {
            let values = match args.get(1).map(|a| &a.kind) {
                Some(ExprKind::Tuple(items)) => items.as_slice(),
                _ => &args[1..],
            };
            (function_name(first, resolve)?, values)
        }
        "encodePacked" | "concat" => {
            let values = match args.get(1).map(|a| &a.kind) {
                None => &args[1..],
                Some(ExprKind::Call { callee, args, .. }) if matches!(&callee.kind, ExprKind::Member(_, m) if m == "encode") => {
                    args.as_slice()
                }
                Some(_) => return None,
            };
            (selector(first, resolve, depth)?, values)
        }
        _ => return None,
    };
    Some(Payload {
        method: function.0,
        args: rest,
        is_cheatcode: function.1,
    })
}

type Named = (String, bool);

fn signature(e: &Expr, resolve: Resolve<'_, '_>, depth: usize) -> Option<Named> {
    if depth > MAX_ALIASES {
        return None;
    }
    match &e.kind {
        ExprKind::Lit(Lit::Str(s)) => {
            let sig: String = s.split_whitespace().collect();
            let name = sig.split('(').next().filter(|n| !n.is_empty())?;
            let known = SIGNATURES.iter().any(|(k, _)| *k == sig);
            Some((name.to_string(), known))
        }
        ExprKind::Ident(n) => signature(resolve(n)?, resolve, depth + 1),
        // `bytes("prank(address)")`, as `keccak256` takes it.
        ExprKind::Call { callee, args, .. }
            if args.len() == 1 && matches!(callee.kind, ExprKind::Type(_)) =>
        {
            signature(&args[0], resolve, depth + 1)
        }
        _ => None,
    }
}

fn selector(e: &Expr, resolve: Resolve<'_, '_>, depth: usize) -> Option<Named> {
    if depth > MAX_ALIASES {
        return None;
    }
    match &e.kind {
        ExprKind::Member(f, m) if m == "selector" => function_name(f, resolve),
        ExprKind::Ident(n) => selector(resolve(n)?, resolve, depth + 1),
        ExprKind::Lit(_) => {
            let text = e.text.to_ascii_lowercase();
            let (sig, _) = SIGNATURES.iter().find(|(_, s)| *s == text)?;
            Some((sig.split('(').next().unwrap_or(sig).to_string(), true))
        }
        ExprKind::Call { callee, args, .. } if args.len() == 1 => match &callee.kind {
            ExprKind::Type(_) => selector(&args[0], resolve, depth + 1),
            ExprKind::Ident(n) if n == "keccak256" => signature(&args[0], resolve, depth + 1),
            _ => None,
        },
        _ => None,
    }
}

fn function_name(e: &Expr, resolve: Resolve<'_, '_>) -> Option<Named> {
    let ExprKind::Member(owner, name) = &e.kind else {
        return None;
    };
    let interface = matches!(
        owner.as_ident(),
        Some("Vm" | "VmSafe" | "Hevm" | "CheatCodes")
    );
    Some((name.clone(), interface || is_cheat_address(owner, resolve)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ir::StmtKind;

    fn expr(text: &str) -> &'static Expr {
        let src = format!("contract T {{ function f() public {{ return {text}; }} }}");
        let unit = Box::leak(Box::new(rg_frontend_sol::parse_source("T.sol", &src)));
        let body = unit.contracts[0].functions[0].body.as_ref().unwrap();
        match &body[0].kind {
            StmtKind::Return(Some(e)) => e,
            other => panic!("{text}: {other:?}"),
        }
    }

    fn chain(core: &str) -> impl Fn(&str) -> Option<&'static Expr> {
        let core = expr(core);
        move |n| match n.strip_prefix('a')?.parse::<usize>().ok()? {
            0 => Some(core),
            k => Some(expr(&format!("a{}", k - 1))),
        }
    }

    fn nested(times: usize, open: &str, core: &str) -> &'static Expr {
        expr(&format!(
            "{}{core}{}",
            open.repeat(times),
            ")".repeat(times)
        ))
    }

    fn no_alias(_: &str) -> Option<&'static Expr> {
        None
    }

    fn is_cheat(text: &str) -> bool {
        is_cheat_address(expr(text), &no_alias)
    }

    fn read(text: &str) -> Option<(String, usize, bool)> {
        payload(expr(text), &no_alias, 0).map(|p| (p.method, p.args.len(), p.is_cheatcode))
    }

    fn name(text: &str) -> Option<(String, bool)> {
        selector(expr(text), &no_alias, 0)
    }

    fn prank() -> Option<(String, bool)> {
        Some(("prank".to_string(), true))
    }

    #[test]
    fn the_cheatcode_address_in_every_form() {
        for yes in [
            "vm",
            "address(vm)",
            "payable(address(vm))",
            "(vm)",
            "Vm(address(vm))",
            "VM_ADDRESS",
            "StdConstants.VM_ADDRESS",
            "0x7109709ECfa91a80626fF3989D68f67F5b1DD12D",
            "address(uint160(uint256(keccak256(\"hevm cheat code\"))))",
            "address(uint160(uint256(keccak256(bytes(\"hevm cheat code\")))))",
        ] {
            assert!(is_cheat(yes), "{yes}");
        }
        for no in [
            "vault",
            "address(vault)",
            "config.target",
            "0x00000000000000000000000000000000000000A1",
            "keccak256(\"other\")",
            "sha256(vm)",
            "pick(vm)",
            "Vm()",
            "Pair(vm, vault)",
            "(vm, vault)",
        ] {
            assert!(!is_cheat(no), "{no}");
        }
    }

    #[test]
    fn a_payload_gives_the_function_and_its_arguments() {
        let some = |m: &str, n: usize, known: bool| Some((m.to_string(), n, known));
        for (text, want) in [
            (
                "abi.encodeWithSignature(\"store(address, bytes32, bytes32)\", a, b, c)",
                some("store", 3, true),
            ),
            (
                "abi.encodeWithSignature(\"store(uint256)\", a)",
                some("store", 1, false),
            ),
            ("abi.encodeWithSignature(\"\", a)", None),
            (
                "abi.encodeWithSelector(vm.store.selector, a, b, c)",
                some("store", 3, true),
            ),
            (
                "abi.encodeWithSelector(vault.store.selector, a)",
                some("store", 1, false),
            ),
            (
                "abi.encodeCall(vm.store, (a, b, c))",
                some("store", 3, true),
            ),
            ("abi.encodeCall(vm.prank, (a))", some("prank", 1, true)),
            ("abi.encodeCall(vm.prank, a)", some("prank", 1, true)),
            (
                "abi.encodeCall(vm.stopPrank, ())",
                some("stopPrank", 0, true),
            ),
            (
                "abi.encodePacked(vm.store.selector, abi.encode(a, b, c))",
                some("store", 3, true),
            ),
            (
                "bytes.concat(vm.prank.selector, abi.encode(a))",
                some("prank", 1, true),
            ),
            (
                "abi.encodePacked(vm.stopPrank.selector)",
                some("stopPrank", 0, true),
            ),
            ("abi.encodePacked(vm.prank.selector, pack(a))", None),
            ("abi.encodePacked(vm.prank.selector, abi.decode(a))", None),
            ("abi.encodePacked(vm.prank.selector, a)", None),
            (
                "bytes(abi.encodeWithSignature(\"prank(address)\", a))",
                some("prank", 1, true),
            ),
            ("(abi.encodeCall(vm.prank, (a)))", some("prank", 1, true)),
            ("(abi.encodeCall(vm.prank, (a)), b)", None),
            ("other(abi.encodeCall(vm.prank, (a)))", None),
        ] {
            assert_eq!(read(text), want, "{text}");
        }
    }

    #[test]
    fn a_selector_in_every_form() {
        for text in [
            "vm.prank.selector",
            "Vm.prank.selector",
            "VmSafe.prank.selector",
            "0xca669fa7",
            "0xCA669FA7",
            "bytes4(0xca669fa7)",
            "bytes4(keccak256(\"prank(address)\"))",
            "bytes4(keccak256(bytes(\"prank(address)\")))",
        ] {
            assert_eq!(name(text), prank(), "{text}");
        }
        assert_eq!(
            name("vault.prank.selector"),
            Some(("prank".to_string(), false))
        );
        for text in [
            "vm.prank.address",
            "0x00000000",
            "bytes4(vm.prank.selector, a)",
            "bytes4(sha256(\"prank(address)\"))",
            "pick(vm.prank.selector)",
        ] {
            assert_eq!(name(text), None, "{text}");
        }
    }

    #[test]
    fn only_a_cast_of_one_value_passes_a_signature_through() {
        let read = |text: &str| signature(expr(text), &no_alias, 0);
        assert_eq!(read("bytes(\"prank(address)\")"), prank());
        for text in [
            "pick(\"prank(address)\")",
            "bytes(\"prank(address)\", x)",
            "bytes()",
            "pick()",
        ] {
            assert_eq!(read(text), None, "{text}");
        }
    }

    #[test]
    fn aliases_and_casts_are_followed_to_a_fixed_depth() {
        let vm = chain("vm");
        assert!(is_cheat_address(expr("a5"), &vm));
        assert!(!is_cheat_address(expr("a6"), &vm));
        for open in ["(", "address("] {
            assert!(is_cheat_address(nested(6, open, "vm"), &no_alias), "{open}");
            assert!(
                !is_cheat_address(nested(7, open, "vm"), &no_alias),
                "{open}"
            );
        }

        let call = "abi.encodeCall(vm.prank, (x))";
        let data = chain(call);
        assert!(payload(expr("a5"), &data, 0).is_some());
        assert!(payload(expr("a6"), &data, 0).is_none());
        for open in ["(", "bytes("] {
            assert!(
                payload(nested(6, open, call), &no_alias, 0).is_some(),
                "{open}"
            );
            assert!(
                payload(nested(7, open, call), &no_alias, 0).is_none(),
                "{open}"
            );
        }

        let sig = chain("\"prank(address)\"");
        assert_eq!(signature(expr("a5"), &sig, 0), prank());
        assert_eq!(signature(expr("a6"), &sig, 0), None);
        let text = "\"prank(address)\"";
        assert_eq!(signature(nested(6, "bytes(", text), &no_alias, 0), prank());
        assert_eq!(signature(nested(7, "bytes(", text), &no_alias, 0), None);

        let sel = chain("vm.prank.selector");
        assert_eq!(selector(expr("a5"), &sel, 0), prank());
        assert_eq!(selector(expr("a6"), &sel, 0), None);
        let text = "vm.prank.selector";
        assert_eq!(selector(nested(6, "bytes4(", text), &no_alias, 0), prank());
        assert_eq!(selector(nested(7, "bytes4(", text), &no_alias, 0), None);
        let hash = expr("keccak256(\"prank(address)\")");
        assert_eq!(selector(hash, &no_alias, 5), prank());
        assert_eq!(selector(hash, &no_alias, 6), None);
    }
}
