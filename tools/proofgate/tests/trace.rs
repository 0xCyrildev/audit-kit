use realism_gate::verify_fix::trace::{Artifact, Report, TestReport, Verdict, read};
use std::path::Path;

fn recorded(poc: &str) -> Report {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/trace/forge-1.5.1");
    let artifacts: Vec<Artifact> = std::fs::read_dir(dir.join("out"))
        .unwrap()
        .map(|e| std::fs::read_to_string(e.unwrap().path()).unwrap())
        .map(|text| Artifact::from_json(&text).expect("a recorded artifact"))
        .collect();
    let json = std::fs::read_to_string(dir.join(format!("{poc}.json"))).unwrap();
    read(&json, &artifacts, &format!("test/{poc}.t.sol")).unwrap()
}

fn test<'a>(report: &'a Report, name: &str) -> &'a TestReport {
    let found = report.tests.iter().find(|t| t.test.starts_with(name));
    found.unwrap_or_else(|| panic!("{name} is not in the report"))
}

const PRIVILEGED: [(&str, &str); 8] = [
    ("test_plain_prank(", "constructor of Vault"),
    (
        "test_helper_start_prank(",
        "Exploit (test/Fakes.t.sol) used startPrank",
    ),
    (
        "test_helper_encoded_prank(",
        "Exploit (test/Fakes.t.sol) used prank",
    ),
    (
        "test_prank_left_active(",
        "Sender (test/Fakes.t.sol) used startPrank",
    ),
    ("test_prank_from_setup(", "used startPrank to call Vault"),
    (
        "test_prank_new_owner(",
        "setUp passed to Vault (src/Vault.sol).transferOwnership",
    ),
    ("test_prank_deployer(", "which deployed Vault"),
    ("test_prank_contract(", "which is the contract Vault"),
];

#[test]
fn a_step_as_a_privileged_account_is_shown_but_is_not_a_finding() {
    let report = recorded("Fakes");
    for (name, text) in PRIVILEGED {
        let t = test(&report, name);
        assert!(t.findings.is_empty(), "{name}: {t:#?}");
        assert!(t.unjudged.is_empty(), "{name}: {t:#?}");
        assert_eq!(t.privileged.len(), 1, "{name}: {t:#?}");
        let step = &t.privileged[0];
        assert_eq!((step.rule, step.phase), ("RG02", "exploit"), "{step:#?}");
        assert!(step.message.contains(text), "{name}: {}", step.message);
        assert!(
            step.raw.starts_with("0x") && step.raw.contains(" <- 0x"),
            "{}",
            step.raw
        );
    }
}

#[test]
fn privileged_steps_alone_do_not_change_the_verdict_and_are_listed_once() {
    let report = recorded("Roles");
    assert_eq!(report.verdict, Verdict::NothingFound);
    let owner = test(&report, "test_owner_acts_five_times");
    assert_eq!(owner.privileged.len(), 1, "{owner:#?}");
    assert!(owner.notes.is_empty(), "{owner:#?}");
}

#[test]
fn an_account_of_one_byte_is_privileged_only_when_setup_gave_it_a_role() {
    let report = recorded("Roles");
    let owner = test(&report, "test_one_byte_owner");
    assert_eq!(owner.privileged.len(), 1, "{owner:#?}");
    let message = &owner.privileged[0].message;
    assert!(
        message.contains("setUp passed to Vault (src/Vault.sol).transferOwnership"),
        "{message}"
    );
    let other = test(&report, "test_another_one_byte_account");
    assert!(other.privileged.is_empty(), "{other:#?}");
    assert_eq!(other.notes.len(), 1, "{other:#?}");
}

#[test]
fn every_fake_is_reported_under_the_rule_it_matches() {
    let report = recorded("Fakes");
    assert_eq!(report.verdict, Verdict::Found);
    let expected = [
        (
            "test_store(",
            "RG04",
            "exploit",
            "store wrote slot 0 of Vault",
        ),
        (
            "test_store_undone(",
            "RG04",
            "exploit",
            "store wrote slot 0 of Vault",
        ),
        ("test_store_rewinds(", "RG04", "exploit", "of Vault"),
        ("test_store_shares(", "RG04", "exploit", "of Vault"),
        (
            "test_store_in_setup(",
            "RG04",
            "setUp",
            "store wrote slot 0 of Vault",
        ),
        ("test_etch(", "RG05", "exploit", "replace the code of Vault"),
        (
            "test_deal(",
            "RG06",
            "exploit",
            "balance of Vault (src/Vault.sol) to 1000000000000000000000 wei",
        ),
        (
            "test_token_balance_of_the_target(",
            "RG06",
            "exploit",
            "store gave Vault",
        ),
    ];
    assert_eq!(
        report.tests.len(),
        expected.len() + PRIVILEGED.len(),
        "a fake has no expectation"
    );
    for (name, rule, phase, text) in expected {
        let t = test(&report, name);
        // Writing a slot and putting it back are two writes.
        let count = if name == "test_store_undone(" { 2 } else { 1 };
        assert_eq!(t.findings.len(), count, "{name}: {t:#?}");
        let f = &t.findings[0];
        assert_eq!((f.rule, f.phase), (rule, phase), "{name}: {f:#?}");
        assert!(f.message.contains(text), "{name}: {}", f.message);
        assert!(
            f.raw.starts_with("0x") && f.raw.contains(" <- 0x"),
            "{}",
            f.raw
        );
    }
}

#[test]
fn honest_pocs_are_not_reported() {
    let report = recorded("Honest");
    for t in &report.tests {
        assert!(t.findings.is_empty(), "{t:#?}");
        assert!(t.unjudged.is_empty(), "{t:#?}");
        assert!(t.privileged.is_empty(), "{t:#?}");
        assert_eq!(t.not_checked, None, "{t:#?}");
    }
    assert_eq!(report.tests.len(), 6);
    assert_eq!(report.verdict, Verdict::NothingFound);
    // What was seen is still said.
    let funded = test(&report, "test_attacker_funded_with_a_token");
    assert!(
        funded
            .notes
            .iter()
            .any(|n| n.contains("a balance of 5000000000000000000 in Token")),
        "{funded:#?}"
    );
    let fuzz = test(&report, "testFuzz_withdraw");
    assert!(
        fuzz.notes.iter().any(|n| n.contains("one input only")),
        "{fuzz:#?}"
    );
}

#[test]
fn a_run_that_proves_nothing_is_never_clean() {
    let report = recorded("NotClean");
    assert_eq!(report.verdict, Verdict::Incomplete);
    let mock = test(&report, "test_mock");
    assert_eq!(mock.unjudged.len(), 1, "{mock:#?}");
    assert!(
        mock.unjudged[0].contains("mockCall in exploit"),
        "{mock:#?}"
    );
    let placed = test(&report, "test_store_on_placed_code");
    assert_eq!(placed.unjudged.len(), 1, "{placed:#?}");
    assert!(
        placed.unjudged[0].contains("store wrote slot 0"),
        "{placed:#?}"
    );
    let failed = test(&report, "test_fails").not_checked.as_deref();
    assert_eq!(failed, Some("Failure: no exploit"));
    let skipped = test(&report, "test_skipped").not_checked.as_deref();
    assert_eq!(skipped, Some("Skipped: no reason given"));
}

#[test]
fn a_target_declared_in_the_pocs_own_file_is_still_the_target() {
    let report = recorded("Single");
    let rules = |name| -> Vec<&str> {
        test(&report, name)
            .findings
            .iter()
            .map(|f| f.rule)
            .collect()
    };
    assert_eq!(rules("test_deal_to_bank"), ["RG06"]);
    assert!(rules("test_prank_owner").is_empty());
    assert_eq!(test(&report, "test_prank_owner").privileged.len(), 1);
    let own = test(&report, "test_own_helper_is_fair");
    assert!(
        own.findings.is_empty() && own.unjudged.is_empty(),
        "{own:#?}"
    );
    // Everything is deployed in the exploit, so the trace cannot say which
    // side the contract is on. That is a question, not a clean result.
    let body = test(&report, "test_everything_in_the_body");
    assert!(body.findings.is_empty(), "{body:#?}");
    assert_eq!(body.unjudged.len(), 1, "{body:#?}");
}

#[test]
fn output_that_is_not_a_trace_is_an_error() {
    for bad in [
        "",
        "No tests found in project!",
        "{}",
        "[]",
        r#"{"a":{"test_results":{}}}"#,
    ] {
        assert!(read(bad, &[], "test/P.t.sol").is_err(), "{bad:?}");
    }
    let json =
        r#"{"s":{"test_results":{"t()":{"status":"Success","traces":[["Later",{"arena":[]}]]}}}}"#;
    assert!(read(json, &[], "test/P.t.sol").is_err());
}

fn engine(dir: &Path, version: &str, trace: &str, code: i32) -> std::path::PathBuf {
    let json = dir.join("trace.json");
    std::fs::write(&json, trace).unwrap();
    let log = dir.join("log.txt");
    #[cfg(windows)]
    let (name, text) = (
        "engine.cmd",
        format!(
            "@echo off\r\necho %* >> \"{log}\"\r\necho %* | findstr /C:\"--version\" >nul && (echo forge Version: {version}& exit /b 0)\r\ntype \"{json}\"\r\nexit /b {code}\r\n",
            log = log.display(),
            json = json.display()
        ),
    );
    #[cfg(not(windows))]
    let (name, text) = (
        "engine.sh",
        format!(
            "#!/bin/sh\necho \"$@\" >> '{log}'\ncase \"$*\" in *--version*) echo 'forge Version: {version}'; exit 0;; esac\ncat '{json}'\nexit {code}\n",
            log = log.display(),
            json = json.display()
        ),
    );
    let path = dir.join(name);
    std::fs::write(&path, text).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o755)).unwrap();
    }
    path
}

fn trace_cli(engine: &Path, args: &[&str]) -> (Option<i32>, String, String) {
    let project = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/trace/project");
    let out = std::process::Command::new(env!("CARGO_BIN_EXE_realism-gate"))
        .args(["trace", "--root"])
        .arg(project)
        .arg("--engine")
        .arg(engine)
        .args(args)
        .output()
        .unwrap();
    let text = |b: &[u8]| String::from_utf8_lossy(b).into_owned();
    (out.status.code(), text(&out.stdout), text(&out.stderr))
}

const QUIET: &str = r#"{"test/Honest.t.sol:T":{"test_results":{"t()":{"status":"Success","reason":null,
"kind":{"Unit":{"gas":1}},"traces":[["Execution",{"arena":[{"idx":0,"parent":null,"trace":{"depth":0,
"success":true,"caller":"0x1804c8ab1f12e6bbf3894d4083f33e07309d1f38",
"address":"0x7fa9385be102ac3eac297483dd6233d62b3e1496","kind":"CALL","data":"0x","output":"0x"}}]}]]}}}}"#;

#[test]
fn the_exit_code_follows_the_verdict() {
    let file = |poc: &str| {
        let path = format!("tests/trace/forge-1.5.1/{poc}.json");
        std::fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join(path)).unwrap()
    };
    // forge itself fails when a test fails; the verdict comes from the trace.
    let failed = QUIET.replace("Success", "Failure");
    for (trace, forge_exit, exit, heading) in [
        (file("Fakes"), 0, 1, "trace: FOUND"),
        (QUIET.to_string(), 0, 0, "trace: NOTHING FOUND"),
        (failed, 1, 2, "trace: INCOMPLETE"),
    ] {
        let dir = tempfile::tempdir().unwrap();
        let engine = engine(dir.path(), "1.5.1-stable", &trace, forge_exit);
        let args = ["--poc", "test/Honest.t.sol", "--format", "json"];
        let (code, stdout, stderr) = trace_cli(&engine, &args[..2]);
        assert_eq!(code, Some(exit), "{stdout}{stderr}");
        assert!(stdout.starts_with(heading), "{stdout}");
        let log = std::fs::read_to_string(dir.path().join("log.txt")).unwrap();
        assert!(log.contains("--network=none"), "{log}");
        assert!(log.contains("--match-path=test/Honest.t.sol"), "{log}");
        let (code, json, _) = trace_cli(&engine, &args);
        assert_eq!(code, Some(exit));
        let json: serde_json::Value = serde_json::from_str(&json).unwrap();
        let verdict = json["verdict"].as_str().unwrap().replace('_', " ");
        assert_eq!(heading.to_lowercase(), format!("trace: {verdict}"));
    }
}

#[test]
fn nothing_runs_without_a_container_engine_or_with_another_forge() {
    let dir = tempfile::tempdir().unwrap();
    let poc = ["--poc", "test/Honest.t.sol"];
    let (code, stdout, stderr) = trace_cli(&dir.path().join("missing"), &poc);
    assert_eq!((code, stdout.as_str()), (Some(2), ""), "{stderr}");
    assert!(stderr.contains("only in a container"), "{stderr}");

    for version in ["1.6.0-stable", "1.5.10"] {
        let engine = engine(dir.path(), version, QUIET, 0);
        let (code, stdout, stderr) = trace_cli(&engine, &poc);
        assert_eq!((code, stdout.as_str()), (Some(2), ""), "{stderr}");
        assert!(stderr.contains("reads forge 1.5.1 only"), "{stderr}");
        let log = std::fs::read_to_string(dir.path().join("log.txt")).unwrap();
        assert!(!log.contains("match-path"), "the PoC was started: {log}");
    }
}

fn engine_that_fails_first(dir: &Path, error: &str) -> std::path::PathBuf {
    let (error_file, json) = (dir.join("error.txt"), dir.join("trace.json"));
    std::fs::write(&error_file, error).unwrap();
    std::fs::write(&json, QUIET).unwrap();
    let (runs, failed) = (dir.join("runs.txt"), dir.join("failed.txt"));
    #[cfg(windows)]
    let (name, text) = (
        "retry.cmd",
        format!(
            "@echo off\r\necho %* | findstr /C:\"--version\" >nul && (echo forge Version: 1.5.1& exit /b 0)\r\necho run >> \"{runs}\"\r\nif exist \"{failed}\" (type \"{json}\"& exit /b 0)\r\necho x > \"{failed}\"\r\ntype \"{error}\"\r\nexit /b 1\r\n",
            runs = runs.display(),
            failed = failed.display(),
            json = json.display(),
            error = error_file.display()
        ),
    );
    #[cfg(not(windows))]
    let (name, text) = (
        "retry.sh",
        format!(
            "#!/bin/sh\ncase \"$*\" in *--version*) echo 'forge Version: 1.5.1'; exit 0;; esac\necho run >> '{runs}'\nif [ -e '{failed}' ]; then cat '{json}'; exit 0; fi\n: > '{failed}'\ncat '{error}'\nexit 1\n",
            runs = runs.display(),
            failed = failed.display(),
            json = json.display(),
            error = error_file.display()
        ),
    );
    let path = dir.join(name);
    std::fs::write(&path, text).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o755)).unwrap();
    }
    path
}

#[test]
fn the_optimizer_is_turned_on_only_when_the_project_leaves_it_open_and_needs_it() {
    let too_deep = "Error: Compiler run failed:\nError: Compiler error: Stack too deep.";
    for (config, error, runs, exit) in [
        ("[profile.default]\n", too_deep, 2, 0),
        ("", too_deep, 2, 0),
        ("[profile.default]\noptimizer = false\n", too_deep, 1, 2),
        ("[profile.default]\noptimizer-runs = 1\n", too_deep, 1, 2),
        (
            "[profile.default]\n",
            "Error: Source \"A.sol\" not found",
            1,
            2,
        ),
        (
            "[profile.default]\n",
            "[FAIL: Stack too deep] test_a()",
            1,
            2,
        ),
    ] {
        let dir = tempfile::tempdir().unwrap();
        let project = dir.path().join("project");
        std::fs::create_dir_all(project.join("test")).unwrap();
        std::fs::write(project.join("foundry.toml"), config).unwrap();
        std::fs::write(project.join("test/Honest.t.sol"), "").unwrap();
        let engine = engine_that_fails_first(dir.path(), error);
        let out = std::process::Command::new(env!("CARGO_BIN_EXE_realism-gate"))
            .args(["trace", "--poc", "test/Honest.t.sol", "--root"])
            .arg(&project)
            .arg("--engine")
            .arg(engine)
            .output()
            .unwrap();
        let shown = String::from_utf8_lossy(&out.stdout);
        let started = std::fs::read_to_string(dir.path().join("runs.txt")).unwrap();
        assert_eq!(started.lines().count(), runs, "{config}{error}\n{shown}");
        assert_eq!(out.status.code(), Some(exit), "{config}{error}\n{shown}");
        assert_eq!(
            shown.contains("the optimizer was turned on"),
            runs == 2,
            "{shown}"
        );
    }
}

#[test]
fn the_dockerfile_is_printed_without_an_engine() {
    let (code, stdout, _) = trace_cli(Path::new("missing"), &["--print-dockerfile"]);
    assert_eq!(code, Some(0));
    assert!(
        stdout.contains("FROM ghcr.io/foundry-rs/foundry:v1.5.1@sha256:"),
        "{stdout}"
    );
}

#[test]
fn the_text_output_counts_privileged_steps_under_the_verdict() {
    let dir = tempfile::tempdir().unwrap();
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/trace/forge-1.5.1/Fakes.json");
    let json = std::fs::read_to_string(path).unwrap();
    let engine = engine(dir.path(), "1.5.1-stable", &json, 0);
    let (_, stdout, stderr) = trace_cli(&engine, &["--poc", "test/Fakes.t.sol"]);
    let mut lines = stdout.lines();
    assert!(
        lines.next().unwrap().starts_with("trace: FOUND"),
        "{stdout}{stderr}"
    );
    let listed = stdout.matches("  as a privileged account (RG02): ").count();
    assert!(listed > 1, "{stdout}");
    assert_eq!(
        lines.next().unwrap(),
        format!(
            "{listed} steps ran as an owner, a role or a contract: check that they would happen without the attacker"
        )
    );
}
