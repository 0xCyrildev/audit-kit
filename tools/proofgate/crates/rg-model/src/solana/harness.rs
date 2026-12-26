use super::trace::Call;
use crate::identity::words;
use crate::ir::{Expr, ExprKind};

pub const METHODS: &[&str] = &[
    "add_account",
    "add_account_with_base64_data",
    "add_account_with_file_data",
    "add_program",
    "add_program_from_file",
    "add_upgradeable_program_to_genesis",
    "airdrop",
    "execute_instruction",
    "execute_instructions",
    "get_account",
    "get_balance",
    "latest_blockhash",
    "get_latest_blockhash",
    "process_instruction",
    "process_and_validate_instruction",
    "process_instruction_chain",
    "process_and_validate_instruction_chain",
    "process_transaction",
    "process_transaction_with_metadata",
    "request_airdrop",
    "rpc",
    "send_and_confirm",
    "send_transaction",
    "set_account",
    "simulate_transaction",
    "start",
    "start_with_context",
    "try_process_transaction",
    "warp_to_slot",
];

const MOLLUSK_RUNS: &[&str] = &[
    "process_instruction",
    "process_and_validate_instruction",
    "process_instruction_chain",
    "process_and_validate_instruction_chain",
    "process_transaction_instructions",
    "process_and_validate_transaction_instructions",
];

pub const PROVIDER_WALLET: &str = "wallet";

pub const CLIENT_PAYER: &str = "payer";

#[derive(Debug, Clone)]
pub enum Event<'p> {
    Transaction {
        signers: Vec<&'p Expr>,
        implicit: Option<&'static str>,
        payer: Option<&'p Expr>,
        instructions: Vec<&'p Expr>,
        accounts: Option<&'p Expr>,
    },
    WriteAccount {
        target: &'p Expr,
        account: Option<&'p Expr>,
    },
    LoadAccount {
        target: &'p Expr,
    },
    Airdrop {
        target: &'p Expr,
        amount: Option<&'p Expr>,
    },
    LoadProgram {
        id: &'p Expr,
        code: Vec<&'p Expr>,
    },
    LiveRpc,
    Send,
    Harness,
}

fn path_ends(path: &str, suffix: &[&str]) -> bool {
    let segs: Vec<&str> = path.rsplit("::").collect();
    suffix.len() <= segs.len() && suffix.iter().rev().zip(&segs).all(|(a, b)| a == b)
}

fn chain(e: &Expr) -> Vec<(&str, &[Expr], &Expr)> {
    let mut out = Vec::new();
    let mut cur = e;
    while let ExprKind::Call { callee, args, .. } = &cur.kind
        && let ExprKind::Member(base, m) = &callee.kind
    {
        out.push((m.as_str(), args.as_slice(), cur));
        cur = base;
    }
    out
}

fn is_methods_call(call: &Expr) -> bool {
    matches!(&call.kind, ExprKind::Call { callee, .. }
        if matches!(&callee.kind, ExprKind::Member(base, _)
            if matches!(&base.kind, ExprKind::Member(_, m) if m == "methods")))
}

fn anchor_builder<'p>(c: &Call<'p>) -> Option<Event<'p>> {
    let terminal = matches!(
        (c.name.as_str(), c.args.len()),
        ("rpc" | "rpc_and_keys", 0 | 1) | ("send", 0) | ("send_with_spinner_and_config", 1)
    );
    if !terminal {
        return None;
    }
    let links = chain(c.receiver?);
    let typescript = links.iter().any(|(_, _, call)| is_methods_call(call));
    let rust = links
        .iter()
        .any(|(m, args, _)| *m == "request" && args.is_empty());
    if !typescript && !rust {
        return None;
    }
    let mut signers = Vec::new();
    let mut instructions = Vec::new();
    let mut accounts = None;
    for (method, args, call) in links {
        match (method, args) {
            ("signers" | "signer", [s]) => signers.push(s),
            ("accounts" | "accounts_partial" | "accounts_strict", [a]) => accounts = Some(a),
            ("args" | "instruction" | "pre_instructions" | "post_instructions", [ix]) => {
                instructions.push(ix)
            }
            _ if is_methods_call(call) => instructions.push(call),
            _ => {}
        }
    }
    signers.reverse();
    instructions.reverse();
    Some(Event::Transaction {
        signers,
        implicit: Some(if typescript {
            PROVIDER_WALLET
        } else {
            CLIENT_PAYER
        }),
        payer: None,
        instructions,
        accounts,
    })
}

fn anchor_rpc_namespace<'p>(c: &Call<'p>) -> Option<Event<'p>> {
    let receiver = c.receiver?;
    if !matches!(&receiver.kind, ExprKind::Member(_, m) if m == "rpc") {
        return None;
    }
    let field = |name: &str| match c.args.last().map(|a| &a.kind) {
        Some(ExprKind::Call {
            callee, options, ..
        }) if matches!(&callee.kind, ExprKind::Type(t) if t.is_empty()) => {
            options.iter().find(|(n, _)| n == name).map(|(_, v)| v)
        }
        _ => None,
    };
    Some(Event::Transaction {
        signers: field("signers").into_iter().collect(),
        implicit: Some(PROVIDER_WALLET),
        payer: None,
        instructions: vec![c.expr],
        accounts: field("accounts"),
    })
}

fn is_list(e: &Expr) -> bool {
    match &e.kind {
        ExprKind::Unary(op, inner) if op == "&" => is_list(inner),
        ExprKind::Array(_) => true,
        ExprKind::Call { callee, .. } => callee.as_ident() == Some("vec!"),
        _ => false,
    }
}

fn sign_signers(args: &[Expr]) -> Vec<&Expr> {
    let rust_form = args.len() == 2
        && (is_list(&args[0]) || words(&args[1].text).iter().any(|w| w.contains("hash")));
    if rust_form {
        vec![&args[0]]
    } else {
        args.iter().collect()
    }
}

pub fn event<'p>(c: &Call<'p>) -> Option<Event<'p>> {
    let args = c.args;
    let arg = |i: usize| args.get(i);
    let tx = |signers: Option<&'p Expr>,
              payer: Option<&'p Expr>,
              instructions: Option<&'p Expr>|
     -> Event<'p> {
        Event::Transaction {
            signers: signers.into_iter().collect(),
            implicit: None,
            payer,
            instructions: instructions.into_iter().collect(),
            accounts: None,
        }
    };
    if !c.path.is_empty() {
        let p = c.path.as_str();
        if path_ends(p, &["Transaction", "new_signed_with_payer"]) {
            return Some(tx(arg(2), arg(1), arg(0)));
        }
        if path_ends(p, &["Transaction", "new"]) && !args.is_empty()
            || path_ends(p, &["Transaction", "new_with_compiled_instructions"])
        {
            return Some(tx(arg(0), None, arg(1)));
        }
        if path_ends(p, &["VersionedTransaction", "try_new"]) {
            return Some(tx(arg(1), None, arg(0)));
        }
        // web3.js: sendAndConfirmTransaction(connection, tx, signers). The
        // first signer pays the fee.
        if path_ends(p, &["send_and_confirm_transaction"]) && args.len() >= 3 {
            return Some(tx(arg(2), arg(2), arg(1)));
        }
        let segs: Vec<&str> = p.rsplit("::").collect();
        let (last, owner) = (segs[0], segs.get(1).copied().unwrap_or(""));
        if owner.ends_with("RpcClient") && last.starts_with("new")
            || owner == "Connection" && last == "new"
            || owner == "Client" && matches!(last, "new" | "new_with_options")
        {
            return Some(Event::LiveRpc);
        }
        if owner == "AnchorLiteSVM" && last.starts_with("build_with_program") && args.len() >= 2 {
            return Some(Event::LoadProgram {
                id: &args[0],
                code: vec![&args[1]],
            });
        }
        if matches!(owner, "ProgramTest" | "LiteSVM" | "Mollusk")
            && matches!(last, "new" | "default")
        {
            if owner == "ProgramTest" && last == "new" && args.len() >= 2 {
                return Some(Event::LoadProgram {
                    id: &args[1],
                    code: vec![&args[0]],
                });
            }
            if owner == "Mollusk" && last == "new" && args.len() >= 2 {
                return Some(Event::LoadProgram {
                    id: &args[0],
                    code: vec![&args[1]],
                });
            }
            return Some(Event::Harness);
        }
        // The Solana PoC frameworks (Neodyme's poc-framework, OtterSec's
        // solana-poc-framework): `LocalEnvironment::builder()` builds a local
        // cluster; `Environment::devnet_client()` et al. read a live one.
        if owner == "LocalEnvironment" && matches!(last, "builder" | "start" | "new") {
            return Some(Event::Harness);
        }
        if owner == "Environment"
            && matches!(
                last,
                "devnet_client" | "testnet_client" | "localhost_client"
            )
        {
            return Some(Event::LiveRpc);
        }
        if matches!(
            (owner, last),
            ("AnchorProvider", "env" | "local" | "new")
                | ("BankrunProvider" | "LiteSVMProvider", "new")
                | ("", "start_anchor")
        ) {
            return Some(Event::Harness);
        }
        return None;
    }
    c.receiver?;
    if let Some(ev) = anchor_builder(c).or_else(|| anchor_rpc_namespace(c)) {
        return Some(ev);
    }
    match (c.name.as_str(), args.len()) {
        ("sign" | "partial_sign" | "try_sign" | "try_partial_sign", n) if n >= 1 => {
            Some(Event::Transaction {
                signers: sign_signers(args),
                implicit: None,
                payer: None,
                instructions: Vec::new(),
                accounts: None,
            })
        }
        ("set_account" | "add_account", 2) => Some(Event::WriteAccount {
            target: &args[0],
            account: arg(1),
        }),
        ("add_account_with_file_data" | "add_account_with_base64_data", n) if n >= 1 => {
            Some(Event::LoadAccount { target: &args[0] })
        }
        ("airdrop" | "request_airdrop", n) if n >= 1 => Some(Event::Airdrop {
            target: &args[0],
            amount: arg(1),
        }),
        // ProgramTest::add_program(name, id, processor)
        ("add_program", 3) => Some(Event::LoadProgram {
            id: &args[1],
            code: vec![&args[0], &args[2]],
        }),
        // LiteSVM::add_program(id, bytes), Mollusk::add_program(id, name, ..)
        ("add_program" | "add_program_from_file" | "add_program_with_loader", n) if n >= 2 => {
            Some(Event::LoadProgram {
                id: &args[0],
                code: args[1..].iter().collect(),
            })
        }
        ("add_upgradeable_program_to_genesis", 2) => Some(Event::LoadProgram {
            id: &args[1],
            code: vec![&args[0]],
        }),
        (m, n) if MOLLUSK_RUNS.contains(&m) && n >= 1 => Some(tx(None, None, arg(0))),
        // anchor-litesvm: ctx.execute_instruction(ix, &[&user])
        ("execute_instruction" | "execute_instructions", 2) => Some(tx(arg(1), None, arg(0))),
        // Solana PoC frameworks: env.execute_as_transaction(&[ix], &[&signer])
        (
            "execute_as_transaction"
            | "execute_as_transactions"
            | "execute_transactions"
            | "execute_transaction",
            2,
        ) => Some(tx(arg(1), None, arg(0))),
        // web3.js: connection.sendTransaction(tx, [signers]). The first
        // signer pays the fee.
        ("send_transaction", 2) => Some(tx(arg(1), arg(1), arg(0))),
        // Anchor: provider.sendAndConfirm(tx, [signers]), signed by the wallet
        ("send_and_confirm", 1..=3) => Some(Event::Transaction {
            signers: arg(1).into_iter().collect(),
            implicit: Some(PROVIDER_WALLET),
            payer: None,
            instructions: vec![&args[0]],
            accounts: None,
        }),
        (
            "send_transaction"
            | "process_transaction"
            | "try_process_transaction"
            | "process_transaction_with_metadata"
            | "process_transaction_with_preflight"
            | "send_and_confirm_transaction"
            | "send_raw_transaction",
            1,
        ) => Some(Event::Send),
        ("start" | "start_with_context", 0) => Some(Event::Harness),
        _ => None,
    }
}

pub fn is_validating_run(name: &str) -> bool {
    MOLLUSK_RUNS.contains(&name) && name.contains("validate")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn path_suffixes_match_whole_segments() {
        assert!(path_ends(
            "solana_sdk::transaction::Transaction::new_signed_with_payer",
            &["Transaction", "new_signed_with_payer"]
        ));
        assert!(!path_ends(
            "VersionedTransaction::new",
            &["Transaction", "new"]
        ));
        assert!(!path_ends("new", &["Transaction", "new"]));
    }
}
