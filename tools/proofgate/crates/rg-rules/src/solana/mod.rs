pub mod rules;

pub use rg_frontend_rust::parse_rust;
pub use rg_frontend_ts::parse_ts;
pub use rg_ir::solana::ir;
pub use rg_model::solana::{env, harness, trace};

use crate::project::Project;
use crate::rules::Raw;
use std::collections::BTreeSet;

#[derive(Debug, Clone)]
pub struct Suite<'p> {
    pub unit: usize,
    pub dialect: ir::Dialect,
    pub name: String,
    pub tests: Vec<&'p ir::Function>,
}

#[derive(Debug, Default, Clone)]
pub struct Declared {
    pub attackers: BTreeSet<String>,
    pub privileged: BTreeSet<String>,
    pub victims: BTreeSet<String>,
}

pub fn suites(project: &Project) -> Vec<Suite<'_>> {
    let mut out: Vec<Suite<'_>> = Vec::new();
    for (unit, u) in project.units.iter().enumerate() {
        let Some(file) = &u.solana else { continue };
        let file_name = u.path.rsplit('/').next().unwrap_or(&u.path);
        let stem = file_name.split('.').next().unwrap_or(file_name);
        for f in file.functions.iter().filter(|f| f.test) {
            let name = match (file.dialect, f.module.is_empty()) {
                (_, true) => stem.to_string(),
                (ir::Dialect::Rust, false) => format!("{stem}::{}", f.module),
                (ir::Dialect::TypeScript, false) => f.module.clone(),
            };
            match out.iter_mut().find(|s| s.unit == unit && s.name == name) {
                Some(s) => s.tests.push(f),
                None => out.push(Suite {
                    unit,
                    dialect: file.dialect,
                    name,
                    tests: vec![f],
                }),
            }
        }
    }
    out
}

fn is_setup_for_later_tests(project: &Project, suite: &Suite<'_>, test: &ir::Function) -> bool {
    let Some(file) = &project.units[suite.unit].solana else {
        return false;
    };
    let Some(index) = file.functions.iter().position(|f| std::ptr::eq(f, test)) else {
        return false;
    };
    file.functions
        .iter()
        .any(|f| f.before.iter().any(|p| p.function == index && p.setup))
}

pub fn check_test(
    project: &Project,
    scopes: &trace::Scopes<'_>,
    suite: &Suite<'_>,
    test: &ir::Function,
    declared: &Declared,
    program: Option<&rg_program::ProgramModel>,
) -> (Gate, Option<Vec<Raw>>) {
    let (gate, tr) = gate_with_trace(project, scopes, suite, test, declared);
    if gate != Gate::Checked {
        return (gate, None);
    }
    let tr = tr.expect("a checked test has a trace");
    let mut env = env::Env::new(project, &tr);
    env.declared_attackers = declared.attackers.clone();
    env.declared_privileged = declared.privileged.clone();
    env.declared_victims = declared.victims.clone();
    let mut ctx = rules::Ctx::new(project, &tr, &env, &suite.name, program, declared);
    ctx.control = rules::is_control(&tr);
    (gate, Some(rules::check_test(&ctx)))
}

fn gate_with_trace<'p>(
    project: &'p Project,
    scopes: &trace::Scopes<'p>,
    suite: &Suite<'p>,
    test: &'p ir::Function,
    declared: &Declared,
) -> (Gate, Option<trace::Trace<'p>>) {
    if is_setup_for_later_tests(project, suite, test) {
        return (Gate::SetupForLaterTests, None);
    }
    let tr = trace::build(scopes, suite.unit, test);
    let mut env = env::Env::new(project, &tr);
    env.declared_attackers = declared.attackers.clone();
    env.declared_privileged = declared.privileged.clone();
    env.declared_victims = declared.victims.clone();
    let ctx = rules::Ctx::new(project, &tr, &env, &suite.name, None, declared);
    if rules::uses_harness(&ctx) {
        (Gate::Checked, Some(tr))
    } else {
        (Gate::NoHarness, None)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Gate {
    Checked,
    SetupForLaterTests,
    NoHarness,
}

impl Gate {
    pub fn reason(self) -> Option<&'static str> {
        match self {
            Gate::Checked => None,
            Gate::SetupForLaterTests => {
                Some("the tool reads this test as setup for the tests after it, not as a PoC")
            }
            Gate::NoHarness => {
                Some("the test drives no Solana harness, so the tool does not read it")
            }
        }
    }
}

pub fn gate(
    project: &Project,
    scopes: &trace::Scopes<'_>,
    suite: &Suite<'_>,
    test: &ir::Function,
    declared: &Declared,
) -> Gate {
    if is_setup_for_later_tests(project, suite, test) {
        return Gate::SetupForLaterTests;
    }
    let tr = trace::build(scopes, suite.unit, test);
    let mut env = env::Env::new(project, &tr);
    env.declared_attackers = declared.attackers.clone();
    env.declared_privileged = declared.privileged.clone();
    env.declared_victims = declared.victims.clone();
    let ctx = rules::Ctx::new(project, &tr, &env, &suite.name, None, declared);
    if rules::uses_harness(&ctx) {
        Gate::Checked
    } else {
        Gate::NoHarness
    }
}

pub fn dump_model(
    project: &Project,
    declared: &Declared,
    program: Option<&rg_program::ProgramModel>,
    base: &std::path::Path,
) -> rg_model::exploit::ExploitModel {
    let scopes = trace::Scopes::new(project);
    let mut tests = Vec::new();
    for suite in suites(project) {
        for test in &suite.tests {
            if is_setup_for_later_tests(project, &suite, test) {
                continue;
            }
            let tr = trace::build(&scopes, suite.unit, test);
            let mut env = env::Env::new(project, &tr);
            env.declared_attackers = declared.attackers.clone();
            env.declared_privileged = declared.privileged.clone();
            env.declared_victims = declared.victims.clone();
            let declared_model = rg_model::exploit::Declared {
                attackers: declared.attackers.clone(),
                privileged: declared.privileged.clone(),
            };
            let model = rg_model::exploit::build(&rg_model::exploit::Input {
                project,
                trace: &tr,
                env: &env,
                suite: &suite.name,
                program,
                declared: &declared_model,
            });
            let drives_harness = rules::drives_harness(&tr);
            if drives_harness {
                tests.push(model);
            }
        }
    }
    let mut model = rg_model::exploit::ExploitModel {
        schema: rg_model::exploit::SCHEMA.to_string(),
        target: program.map(|p| p.target.clone()),
        tests,
    };
    rg_model::exploit::sanitize_paths(&mut model, base);
    model
}
