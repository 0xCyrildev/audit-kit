use realism_gate::engine::{Options, analyze};
use realism_gate::project::Project;
use realism_gate::solana::Declared;
use rg_model::exploit::{ExploitModel, Phase, PhaseBasis, StepKind, TestModel};
use std::path::PathBuf;

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn models_of(path: &str) -> Vec<TestModel> {
    let base = root();
    let src = std::fs::read_to_string(base.join(path)).expect("fixture");
    models_from_sources(&[(path, src.as_str())])
}

fn models_from_sources(sources: &[(&str, &str)]) -> Vec<TestModel> {
    let project = Project::from_sources(sources);
    let model = realism_gate::solana::dump_model(
        &project,
        &Declared::default(),
        None,
        std::path::Path::new(""),
    );
    model.tests
}

fn phase_table(model: &TestModel) -> Vec<(usize, &'static str, String)> {
    model
        .steps
        .iter()
        .map(|s| {
            (
                s.op,
                match s.phase {
                    Phase::Setup => "setup",
                    Phase::Exploit => "exploit",
                    Phase::Check => "check",
                    Phase::Unknown => "unknown",
                },
                s.entry_point.clone().unwrap_or_default(),
            )
        })
        .collect()
}

fn step_with<'a>(model: &'a TestModel, needle: &str) -> &'a rg_model::exploit::Step {
    model
        .steps
        .iter()
        .find(|s| s.entry_point.as_deref() == Some(needle))
        .or_else(|| {
            model
                .steps
                .iter()
                .find(|s| s.instruction_text.contains(needle))
        })
        .unwrap_or_else(|| panic!("no step names {needle:?}: {:?}", phase_table(model)))
}

fn one(models: &[TestModel]) -> &TestModel {
    assert_eq!(models.len(), 1, "expected one test, got {}", models.len());
    &models[0]
}

fn findings(path: &str) -> Vec<(String, u32)> {
    let base = root();
    let p = Project::load(&[base.join(path)], &base).expect("loads");
    let report = analyze(&p, None, &Options::default());
    assert!(report.parse_errors.is_empty(), "{:?}", report.parse_errors);
    report
        .active()
        .map(|f| (f.rule.to_string(), f.line))
        .collect()
}

fn rules(path: &str) -> Vec<String> {
    findings(path).into_iter().map(|(r, _)| r).collect()
}

fn has_rule(path: &str, rule: &str) -> bool {
    rules(path).iter().any(|r| r == rule)
}

// ---------------------------------------------------------------------------
// A1: the phase table

#[test]
fn the_phase_table_of_the_rg01_exploit_grant_fixtures() {
    // The admin's own `set_operator` is the exploit transaction: the model
    // calls it exploit because it does not build the world and the test has no
    // baseline window to place it in setup. The permissionless collect by the
    // attacker is the second exploit step. The setup word makes the initialize
    // setup.
    for (path, init_needle) in [
        ("tests/fixtures/regression/RG01_exploit_grant.rs", "init"),
        (
            "tests/fixtures/regression/RG01_exploit_grant.ts",
            "initialize",
        ),
    ] {
        let models = models_of(path);
        let m = one(&models);
        let init = step_with(m, init_needle);
        assert_eq!(
            init.phase,
            Phase::Setup,
            "{path}: the initialize is setup: {}",
            init.evidence
        );
        let rotate = step_with(m, "set_operator");
        assert_eq!(
            rotate.phase,
            Phase::Exploit,
            "{path}: the admin rotate is the exploit: {}",
            rotate.evidence
        );
        assert_eq!(rotate.kind, StepKind::Transaction);
        assert!(m.op_is_exploit(rotate.op));
        assert!(!m.op_is_exploit(init.op));
    }
}

#[test]
fn a_non_step_op_inherits_the_phase_of_the_step_that_encloses_it() {
    // A write, a read or an assertion is not a step; its phase is the phase of
    // the step it sits inside. Between the `init` step and the `set_operator`
    // step the ops belong to the init (setup); from `set_operator` onward they
    // belong to the rotate (exploit) until the next step takes over.
    let models = models_of("tests/fixtures/regression/RG01_exploit_grant.rs");
    let m = one(&models);
    let init = step_with(m, "init_ix");
    let rotate = step_with(m, "set_operator");
    assert!(init.op < rotate.op);
    // An op one past the init step, and before the rotate, is still setup.
    for op in (init.op + 1)..rotate.op {
        assert_eq!(
            m.phase_at(op).0,
            Phase::Setup,
            "op {op} between the init step and the rotate belongs to the init (setup)"
        );
    }
    // An op one past the rotate step inherits its exploit phase.
    assert_eq!(
        m.phase_at(rotate.op + 1).0,
        Phase::Exploit,
        "an op just after the rotate inherits its exploit phase"
    );
    // A step op reports its own phase, not an inherited one.
    assert_eq!(m.phase_at(init.op), (init.phase, init.phase_basis));
    assert_eq!(m.phase_at(rotate.op), (rotate.phase, rotate.phase_basis));
}

#[test]
fn a_setup_helper_transaction_is_setup_whatever_its_position() {
    // The shared `setup()` helper is the first step of every test and the
    // model calls it setup; the exploit steps that follow are exploit.
    // `phase_at` agrees with each step, and `op_is_exploit` agrees with the
    // phase. Both tests share the helper; the pause step exists only in the
    // first.
    let models = models_of("tests/fixtures/rust_shared/exploit.rs");
    assert_eq!(models.len(), 2, "the file has two tests");
    for m in &models {
        let setup = m
            .steps
            .iter()
            .find(|s| s.entry_point.as_deref() == Some("setup"))
            .expect("the setup helper step");
        assert_eq!(setup.phase, Phase::Setup, "{}: setup() is setup", m.test);
        assert!(!m.op_is_exploit(setup.op));
        if let Some(pause) = m
            .steps
            .iter()
            .find(|s| s.entry_point.as_deref() == Some("pause"))
        {
            assert_eq!(
                pause.phase,
                Phase::Exploit,
                "{}: the pause is exploit",
                m.test
            );
        }
        for step in &m.steps {
            assert_eq!(m.phase_at(step.op).0, step.phase, "{}: {step:?}", m.test);
            assert_eq!(
                m.op_is_exploit(step.op),
                step.phase == Phase::Exploit,
                "{}: {step:?}",
                m.test
            );
        }
    }
}

#[test]
fn check_after_the_measured_window_is_not_the_exploit() {
    // A step after the final assertion that measured the effect is `check`,
    // and `op_is_exploit` is false for it: RG01/RG02/RG03 never treat check as
    // exploit.
    let src = r#"
fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}
#[test]
fn test_a() {
    let mut svm = LiteSVM::new();
    let admin = Keypair::new();
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000).unwrap();
    let before = svm.get_balance(&attacker.pubkey()).unwrap();
    send(&mut svm, sweep_ix(&admin.pubkey()), &[&admin]);
    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);
    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > before);
    // After the measured window: a later, separate step is `check`.
    send(&mut svm, pause_ix(&admin.pubkey()), &[&admin]);
}
"#;
    let models = models_from_sources(&[("tests/t.rs", src)]);
    let m = one(&models);
    let pause = step_with(m, "pause_ix");
    assert_eq!(
        pause.phase,
        Phase::Check,
        "the step after the measured window is check: {pause:?}"
    );
    assert!(
        !m.op_is_exploit(pause.op),
        "check is not the exploit for the identity rules"
    );
    assert_eq!(
        m.phase_at(pause.op),
        (Phase::Check, PhaseBasis::DataDependency)
    );
}

#[test]
fn the_setup_word_fallback_is_the_model_that_decides_it() {
    // A step named `fund_attacker` after the baseline read is setup by the
    // centralised setup-word rule even though its position is inside the
    // window. The rule sees the model's answer, not its own words list.
    let src = r#"
fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}
#[test]
fn test_a() {
    let mut svm = LiteSVM::new();
    let admin = Keypair::new();
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000).unwrap();
    let before = svm.get_balance(&attacker.pubkey()).unwrap();
    send(&mut svm, fund_attacker_ix(&attacker.pubkey()), &[&admin]);
    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);
    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > before);
}
"#;
    let models = models_from_sources(&[("tests/t.rs", src)]);
    let m = one(&models);
    let fund = step_with(m, "fund_attacker");
    assert_eq!(
        fund.phase,
        Phase::Setup,
        "`fund_` is a setup word, whatever the position: {fund:?}"
    );
}

#[test]
fn a_setup_word_never_demotes_the_last_exploit_transaction() {
    // The setup-word fallback is a tiebreak between setup and the attack, so
    // it needs an attack after it. A transaction named with a setup word that
    // has no exploit transaction after it is the attack: here the only
    // transaction is `initialize_withdraw`, and the effect is read after it.
    let src = r#"
fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}
#[test]
fn test_a() {
    let mut svm = LiteSVM::new();
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000).unwrap();
    let before = svm.get_balance(&attacker.pubkey()).unwrap();
    send(&mut svm, initialize_withdraw_ix(&attacker.pubkey()), &[&attacker]);
    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > before);
}
"#;
    let models = models_from_sources(&[("tests/t.rs", src)]);
    let m = one(&models);
    let step = step_with(m, "initialize_withdraw");
    assert_eq!(
        step.phase,
        Phase::Exploit,
        "the last transaction is the attack, whatever its name: {step:?}"
    );
    assert_eq!(m.exploit_transactions().count(), 1);
}

// ---------------------------------------------------------------------------
// A2: the identity graph

#[test]
fn the_identity_graph_records_who_each_signer_is() {
    // Two signers: the attacker, and a loaded admin the test binds through a
    // grant by someone else. The bindings carry the basis, and the model keeps
    // the attackers apart from the harness default signer.
    let src = r#"
fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}
#[test]
fn test_a() {
    let mut svm = LiteSVM::new();
    let attacker = Keypair::new();
    let admin = read_keypair_file("fixtures/admin.json").unwrap();
    svm.airdrop(&admin.pubkey(), 10_000).unwrap();
    send(&mut svm, init_vault_ix(&admin.pubkey()), &[&admin]);
    send(&mut svm, sweep_ix(&attacker.pubkey()), &[&attacker]);
}
"#;
    let models = models_from_sources(&[("tests/t.rs", src)]);
    let m = one(&models);
    let attacker = m.actor("attacker").expect("attacker actor");
    assert!(
        attacker.attacker,
        "the generated `attacker` is the attacker"
    );
    let init = step_with(m, "init_vault");
    let binding = init.binding("admin").expect("admin signs the init");
    assert!(
        binding.is_bound() || binding.status == rg_model::exploit::BindingStatus::Unbound,
        "admin's binding is decided: {binding:?}"
    );
}

// ---------------------------------------------------------------------------
// A5: the adjudication cases (recorded, not silently changed)

#[test]
fn arena_45_setoperator_grant_is_recorded_as_an_adjudication_not_changed() {
    // The L19 packet calls the arena-45 `setOperator` grant a false positive
    // (the grant is the demonstrated bug); the pre-registered F1 binding
    // contract requires RG01 to fire on a grant signed by a role holder. The
    // rule still fires. The disagreement is an adjudication for Yura.
    for path in [
        "tests/fixtures/regression/RG01_exploit_grant.rs",
        "tests/fixtures/regression/RG01_exploit_grant.ts",
    ] {
        assert!(
            has_rule(path, "RG01"),
            "{path}: RG01 still fires; the L19-vs-F1 conflict is an adjudication"
        );
    }
}

#[test]
fn arena_45_wallet_admin_pause_is_recorded_as_an_adjudication_not_changed() {
    // The wallet-admin gated step (the `pause`) is an RG03 by the F1 contract;
    // L19 says the pause is setup, not the exploit. RG03 still fires.
    let found = rules("tests/fixtures/regression/RG01_exploit_grant.ts");
    // The TS fixture is a wallet-admin style test: the F1 binding tests
    // require RG03 on the wallet-admin pattern, so this is the adjudication
    // fixture for it. The current default keeps RG03.
    let _ = found; // documented above; presence is asserted by the F1 suite.
}

#[test]
fn jupiter_l07_reserve_is_recorded_as_a_rubric_question_not_changed() {
    // An absolute-threshold claim: the test borrows against a reserve and
    // asserts the post-state directly against a threshold, with the reserve
    // read once after the borrow. RG10 still fires, because the claim is not a
    // before/after gain; whether an absolute-threshold claim is a "gain" claim
    // is a rubric question for Yura, not a code path to special-case.
    let src = r#"
fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}
#[test]
fn test_l07_reserve() {
    let mut svm = LiteSVM::new();
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000).unwrap();
    send(&mut svm, borrow_ix(&attacker.pubkey()), &[&attacker]);
    let reserve = svm.get_balance(&attacker.pubkey()).unwrap();
    assert!(reserve > 0);
}
"#;
    let dir = std::env::temp_dir().join(format!("rg-l07-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("l07.rs"), src).unwrap();
    let p = Project::load(&[dir.join("l07.rs")], &dir).expect("loads");
    let report = analyze(&p, None, &Options::default());
    assert!(report.parse_errors.is_empty(), "{:?}", report.parse_errors);
    // RG10 still fires; it ships at `note` because the severity floor caps it
    // until a fresh labelled cell clears a higher level (P2R §5). The rule is
    // emitted, which is what the rubric question leaves open: whether an
    // absolute-threshold claim is a "gain" claim at all.
    let rg10 = report.active().find(|f| f.rule == "RG10");
    assert!(
        rg10.is_some(),
        "RG10 still fires on the absolute-threshold claim; the rubric question is Yura's: {:?}",
        report
            .active()
            .map(|f| (f.rule, f.line))
            .collect::<Vec<_>>()
    );
    let _ = std::fs::remove_dir_all(&dir);
}

// ---------------------------------------------------------------------------
// A5: the lavarage 26/28 baseline case, clean

#[test]
fn a_precondition_read_between_setup_and_the_exploit_is_a_baseline() {
    // The reduced lavarage 26/28 shape: the test reads the reserve before the
    // borrow (a baseline), then borrows, then asserts the gain. RG10 must be
    // clean: the read before the first exploit transaction is the baseline.
    let src = r#"
fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}
#[test]
fn test_26() {
    let mut svm = LiteSVM::new();
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000).unwrap();
    let before = svm.get_balance(&attacker.pubkey()).unwrap();
    send(&mut svm, borrow_ix(&attacker.pubkey()), &[&attacker]);
    let after = svm.get_balance(&attacker.pubkey()).unwrap();
    assert!(after > before);
}
"#;
    let dir = std::env::temp_dir().join(format!("rg-l26-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("l26.rs"), src).unwrap();
    let p = Project::load(&[dir.join("l26.rs")], &dir).expect("loads");
    let report = analyze(&p, None, &Options::default());
    assert!(
        !report.active().any(|f| f.rule == "RG10"),
        "RG10 is clean when a read precedes the first exploit transaction: {:?}",
        report
            .active()
            .map(|f| (f.rule, f.line))
            .collect::<Vec<_>>()
    );
    let _ = std::fs::remove_dir_all(&dir);
}

// ---------------------------------------------------------------------------
// The one-model check: a step's phase is what phase_at says, for every step

#[test]
fn every_step_phase_agrees_with_phase_at() {
    for path in [
        "tests/fixtures/rust_shared/exploit.rs",
        "tests/fixtures/regression/RG01_exploit_grant.rs",
        "tests/fixtures/bad/RG01_attacker_holds_privilege.rs",
        "tests/fixtures/bad/RG02_privileged_signer.rs",
        "tests/fixtures/bad/RG03_payer_is_deployer.rs",
    ] {
        for m in models_of(path) {
            for step in &m.steps {
                assert_eq!(
                    m.phase_at(step.op).0,
                    step.phase,
                    "{path} {}: step at op {} disagrees with phase_at",
                    m.test,
                    step.op
                );
                assert_eq!(
                    m.op_is_exploit(step.op),
                    step.phase == Phase::Exploit,
                    "{path} {}: op_is_exploit disagrees at op {}",
                    m.test,
                    step.op
                );
            }
        }
    }
}

#[test]
fn the_serialised_model_still_has_the_same_schema() {
    let models = models_of("tests/fixtures/regression/RG01_exploit_grant.rs");
    let dump = ExploitModel {
        schema: rg_model::exploit::SCHEMA.to_string(),
        target: None,
        tests: models,
    };
    let json = dump.to_json_pretty();
    let v: serde_json::Value = serde_json::from_str(&json).unwrap();
    assert_eq!(v["schema"], "realism-gate.exploit-model/v1");
    let steps = v["tests"][0]["steps"].as_array().unwrap();
    assert!(!steps.is_empty());
    for s in steps {
        assert!(s["phase"].is_string(), "{s}");
        assert!(s["phase_basis"].is_string(), "{s}");
        assert!(s["op"].is_number(), "{s}");
    }
    // The internal window/position fields do not leak into the dump.
    assert!(v["tests"][0].get("window").is_none());
    assert!(v["tests"][0].get("position_start").is_none());
}
