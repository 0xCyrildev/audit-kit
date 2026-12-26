pub mod catalog;
pub mod evidence;
mod injection;
pub mod measured;
mod privilege;
mod realism;

use crate::identity::{Env, key};
use crate::ir::{Expr, Pos};
use crate::project::{Project, Suite};
use crate::trace::Trace;
// Moved to `rg-model`, where the identity model reads them too; re-exported
// so rules and callers keep using `rules::replay_senders`.
pub use crate::trace::{Sender, replay_senders};
pub use catalog::{Lang, MoveNotes, RULES, RuleInfo, SolanaNotes, rule};
// Moved to `rg-ir` with the other display helpers; re-exported so rules and
// callers keep using `rules::snippet`.
pub use rg_ir::snippet;

use crate::finding::Severity;

#[derive(Debug, Clone)]
pub struct Raw {
    pub rule: &'static str,
    pub severity: Severity,
    pub unit: usize,
    pub pos: Pos,
    pub message: String,
    pub evidence: String,
}

pub struct Ctx<'p, 'a> {
    pub project: &'p Project,
    pub suite: &'a Suite<'p>,
    pub trace: &'a Trace<'p>,
    pub env: &'a Env<'p>,
    pub fee_concession: bool,
    pub senders: Vec<Option<Sender<'p>>>,
    pub switches: Vec<(usize, &'p Expr)>,
    pub test_unit: usize,
    pub program: Option<&'a rg_program::ProgramModel>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ModelGate {
    Gated,
    Ungated,
}

pub fn fee_concession(source: &str) -> bool {
    realism::file_concedes_fee_loss(&source.to_ascii_lowercase())
}

impl<'p> Ctx<'p, '_> {
    pub fn op_unit(&self, i: usize) -> usize {
        self.trace.ops[i].unit
    }

    pub fn model_gate(&self, i: usize) -> Option<ModelGate> {
        let model = self.program?;
        let call = self.trace.ops.get(i)?.call()?;
        let contract = call.receiver.and_then(|r| {
            let k = key(r);
            self.env
                .deployed_type(&k)
                .or_else(|| self.env.type_of(&k).map(str::to_string))
        });
        let solidity = || {
            model
                .programs
                .iter()
                .filter(|p| p.language == rg_program::Language::Solidity)
        };
        let named = |name: &str| -> Vec<&rg_program::EntryPoint> {
            solidity()
                .filter(|p| p.name == name)
                .flat_map(|p| p.entry_points.iter())
                .filter(|e| e.name == call.method)
                .collect()
        };
        let mut candidates: Vec<&rg_program::EntryPoint> = Vec::new();
        if let Some(t) = &contract {
            candidates = named(t);
            // `IVault vault`: the interface's implementation, by convention.
            if candidates.is_empty()
                && let Some(rest) = t.strip_prefix('I')
                && rest.starts_with(|c: char| c.is_ascii_uppercase())
            {
                candidates = named(rest);
            }
        }
        if candidates.is_empty() {
            candidates = solidity()
                .flat_map(|p| p.entry_points.iter())
                .filter(|e| e.name == call.method)
                .collect();
        }
        let mut answer: Option<ModelGate> = None;
        for entry in candidates {
            if entry
                .authorities
                .iter()
                .any(rg_program::Authority::is_unknown)
            {
                return None;
            }
            let gate = if entry.authorities.iter().any(|a| {
                matches!(
                    a,
                    rg_program::Authority::Owner { .. }
                        | rg_program::Authority::Role { .. }
                        | rg_program::Authority::Signer { .. }
                )
            }) {
                ModelGate::Gated
            } else {
                ModelGate::Ungated
            };
            match answer {
                Some(seen) if seen != gate => return None,
                _ => answer = Some(gate),
            }
        }
        answer
    }

    pub fn sender_key(&self, i: usize) -> Option<String> {
        match self.senders.get(i).copied().flatten()? {
            Sender::This => Some("this".to_string()),
            Sender::Switched(e) => Some(key(e)),
        }
    }
}

pub fn check_test<'p>(
    project: &'p Project,
    suite: &Suite<'p>,
    trace: &Trace<'p>,
    env: &Env<'p>,
    fee_concession: bool,
) -> Vec<Raw> {
    check_test_with(project, suite, trace, env, fee_concession, None)
}

pub fn check_test_with<'p>(
    project: &'p Project,
    suite: &Suite<'p>,
    trace: &Trace<'p>,
    env: &Env<'p>,
    fee_concession: bool,
    program: Option<&rg_program::ProgramModel>,
) -> Vec<Raw> {
    let (senders, switches) = replay_senders(trace);
    let test_unit = suite.linear[trace.test_pos].unit;
    let ctx = Ctx {
        project,
        suite,
        trace,
        env,
        fee_concession,
        senders,
        switches,
        test_unit,
        program,
    };
    let mut out = Vec::new();
    privilege::attacker_holds_privilege(&ctx, &mut out);
    privilege::privileged_step_in_exploit(&ctx, &mut out);
    privilege::setup_hides_storage_write(&ctx, &mut out);
    privilege::deployer_is_attacker(&ctx, &mut out);
    injection::storage_write(&ctx, &mut out);
    injection::code_replacement(&ctx, &mut out);
    injection::balance_injection(&ctx, &mut out);
    injection::mocked_call(&ctx, &mut out);
    evidence::no_assertion(&ctx, &mut out);
    evidence::tautological_assertion(&ctx, &mut out);
    evidence::no_baseline(&ctx, &mut out);
    evidence::unpinned_fork(&ctx, &mut out);
    realism::profit_ignores_costs(&ctx, &mut out);
    realism::implausible_amount(&ctx, &mut out);
    realism::unevidenced_setup(&ctx, &mut out);
    realism::revert_only(&ctx, &mut out);
    out
}

pub fn help(r: &RuleInfo, lang: Lang) -> &'static str {
    let fix = r.fix_for(lang);
    match fix.find(". ") {
        Some(end) => &fix[..=end],
        None => fix,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn help_is_the_first_sentence() {
        let r = rule("RG06").unwrap();
        assert_eq!(
            help(r, Lang::Solidity),
            "Fund the attacker with `deal`, then `transfer` from the attacker to the contract."
        );
        assert_eq!(
            help(r, Lang::Rust),
            "Fund the attacker's own accounts, then transfer from the attacker to the program's account."
        );
        // A rule Rust does not check keeps its Solidity help.
        let rg07 = rule("RG07").unwrap();
        assert_eq!(help(rg07, Lang::Rust), help(rg07, Lang::Solidity));
    }

    #[test]
    fn check_test_is_check_test_with_no_program_model() {
        // The published `check_test` keeps its signature and its findings:
        // it is `check_test_with` and no `--model-target`.
        let src = r#"
pragma solidity ^0.8.20;
import "forge-std/Test.sol";
contract VaultTest is Test {
    Vault vault;
    function setUp() public { vault = new Vault(); }
    function testSweep() public {
        vm.store(address(vault), bytes32(0), bytes32(uint256(1)));
        vault.sweep();
    }
}
"#;
        let project = Project::from_sources(&[("test/Vault.t.sol", src)]);
        let suites = project.suites();
        let suite = suites.first().expect("a suite");
        let base = crate::trace::SuiteBase::new(&project, suite);
        let test = suite.tests[0];
        let trace = crate::trace::build_with(&project, suite, test, &base);
        let env = Env::new(&project, suite.unit, &trace);
        let rules = |raws: Vec<Raw>| -> Vec<(&'static str, u32)> {
            raws.into_iter().map(|r| (r.rule, r.pos.line)).collect()
        };
        let plain = rules(check_test(&project, suite, &trace, &env, false));
        let with = rules(check_test_with(&project, suite, &trace, &env, false, None));
        assert!(!plain.is_empty(), "the fixture has findings");
        assert!(plain.iter().any(|(r, _)| *r == "RG04"), "{plain:?}");
        assert_eq!(plain, with);
    }

    #[test]
    fn snippets_are_single_line_and_bounded() {
        assert_eq!(snippet("a(\n   b,\n   c)", 80), "a( b, c)");
        assert_eq!(snippet("abcdef", 4), "abc…");
    }
}
