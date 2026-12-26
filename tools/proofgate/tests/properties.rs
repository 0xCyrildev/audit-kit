#[path = "support/mod.rs"]
mod support;

use proptest::prelude::*;
use realism_gate::project::Project;
use serde_json::{Value, json};
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::process::Command;
use support::validate;

const CASES: u32 = 30;

fn root() -> &'static Path {
    Path::new(env!("CARGO_MANIFEST_DIR"))
}

fn run(args: &[String]) -> String {
    let out = Command::new(env!("CARGO_BIN_EXE_realism-gate"))
        .args(args)
        .current_dir(root())
        .env("NO_COLOR", "1")
        .output()
        .expect("binary runs");
    assert!(
        !String::from_utf8_lossy(&out.stderr).contains("panicked"),
        "panic: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8_lossy(&out.stdout).into_owned()
}

fn check_json(files: &[String]) -> Value {
    let mut args = vec!["check".to_string()];
    args.extend(files.iter().cloned());
    args.extend(["--no-declaration".into(), "--format".into(), "json".into()]);
    let text = run(&args);
    serde_json::from_str(&text).unwrap_or_else(|e| panic!("not JSON ({e}): {text}"))
}

fn bad_fixtures() -> Vec<String> {
    let mut found: Vec<String> = std::fs::read_dir(root().join("tests/fixtures/bad"))
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|p| p.to_string_lossy().ends_with(".t.sol"))
        .map(|p: PathBuf| {
            p.strip_prefix(root())
                .unwrap()
                .to_string_lossy()
                .replace('\\', "/")
        })
        .collect();
    found.sort();
    assert!(found.len() >= 6, "fixture set too small");
    found
}

fn subset_shuffled(files: Vec<String>) -> impl Strategy<Value = Vec<String>> {
    proptest::sample::subsequence(files.clone(), 1..=files.len()).prop_shuffle()
}

// ---------------------------------------------------------------- property 1

proptest! {
    #![proptest_config(ProptestConfig::with_cases(CASES))]

    #[test]
    fn report_does_not_depend_on_file_order(order in subset_shuffled(bad_fixtures())) {
        let mut sorted = order.clone();
        sorted.sort();
        prop_assert_eq!(check_json(&order), check_json(&sorted));
    }
}

// ---------------------------------------------------------------- property 2

const EXTRA_BODIES: &[&str] = &[
    "        assertTrue(true);",
    "        Vault v = new Vault();\n        v.setFee(1);\n        assertEq(v.fee(), 1);",
    "        vm.prank(address(0xBEEF));\n        assertTrue(true);",
    "",
];

fn findings_of(report: &Value, keep: &BTreeSet<String>) -> Vec<Value> {
    let mut out: Vec<Value> = report["findings"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|f| {
            f["tests"]
                .as_array()
                .is_some_and(|ts| ts.iter().any(|t| keep.contains(t.as_str().unwrap_or(""))))
        })
        .map(|f| {
            // A finding can name tests the other way round; compare on the
            // kept tests only.
            let tests: Vec<&Value> = f["tests"]
                .as_array()
                .unwrap()
                .iter()
                .filter(|t| keep.contains(t.as_str().unwrap_or("")))
                .collect();
            json!({
                "rule": f["rule"],
                "severity": f["severity"],
                "suite": f["suite"],
                "message": f["message"],
                "tests": tests,
            })
        })
        .collect();
    out.sort_by_key(|v| v.to_string());
    out
}

fn test_names(source: &str) -> BTreeSet<String> {
    source
        .lines()
        .filter_map(|l| {
            let l = l.trim_start();
            l.strip_prefix("function ")
                .and_then(|r| r.split('(').next())
                .filter(|n| n.starts_with("test"))
                .map(str::to_string)
        })
        .collect()
}

fn append_to_last_contract(source: &str, function: &str) -> String {
    let close = source.rfind('}').expect("a closing brace");
    format!("{}\n{function}\n{}", &source[..close], &source[close..])
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(CASES))]

    #[test]
    fn an_unrelated_test_does_not_change_other_findings(
        fixture_index in 0usize..1000,
        body_index in 0usize..EXTRA_BODIES.len(),
        suffix in "[a-z]{1,8}",
    ) {
        let fixtures = bad_fixtures();
        let rel = &fixtures[fixture_index % fixtures.len()];
        let original = std::fs::read_to_string(root().join(rel)).unwrap();
        let names = test_names(&original);
        prop_assume!(!names.is_empty());

        let dir = std::env::temp_dir().join(format!(
            "rg-prop-{}-{}",
            std::process::id(),
            fixture_index
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let before_path = dir.join("Before.t.sol");
        let after_path = dir.join("After.t.sol");
        let extra = format!(
            "    function test_unrelated_{suffix}() public {{\n{}\n    }}",
            EXTRA_BODIES[body_index]
        );
        let extended = append_to_last_contract(&original, &extra);
        std::fs::write(&before_path, &original).unwrap();
        std::fs::write(&after_path, &extended).unwrap();

        let before = check_json(&[before_path.to_string_lossy().into_owned()]);
        let after = check_json(&[after_path.to_string_lossy().into_owned()]);
        let _ = std::fs::remove_dir_all(&dir);

        // Only the tests that existed before are compared. The new function is
        // not in `names`, so its own findings are excluded by construction.
        prop_assert_eq!(findings_of(&before, &names), findings_of(&after, &names));
    }
}

// ---------------------------------------------------------------- property 3

proptest! {
    #![proptest_config(ProptestConfig::with_cases(CASES))]

    #[test]
    fn only_a_live_literal_branch_reaches_the_trace(alive in any::<bool>()) {
        let src = format!(
            "contract T {{ function test_a() public {{ if ({alive}) {{ vm.prank(admin); }} }} }}"
        );
        let project = Project::from_sources(&[("t.sol", src.as_str())]);
        let suites = project.suites();
        let suite = &suites[0];
        let tr = realism_gate::trace::build(&project, suite, suite.tests[0]);
        let pranks = tr
            .ops
            .iter()
            .filter(|op| op.call().is_some_and(|c| c.method == "prank"))
            .count();
        prop_assert_eq!(pranks, usize::from(alive));
    }
}

// ---------------------------------------------------------------- property 4

fn sarif_violations(log: &Value) -> Vec<String> {
    let mut bad = Vec::new();
    if log["version"] != "2.1.0" {
        bad.push(format!("version is {}", log["version"]));
    }
    let Some(runs) = log["runs"].as_array() else {
        bad.push("runs is missing or not an array".into());
        return bad;
    };
    for (i, run) in runs.iter().enumerate() {
        if !run["tool"]["driver"]["name"].is_string() {
            bad.push(format!("runs[{i}].tool.driver.name is missing"));
        }
        let results = run["results"].as_array().map(Vec::as_slice).unwrap_or(&[]);
        for (j, r) in results.iter().enumerate() {
            if !r["message"]["text"].is_string() {
                bad.push(format!("runs[{i}].results[{j}].message.text is missing"));
            }
            if let Some(locs) = r["locations"].as_array() {
                for loc in locs {
                    let line = &loc["physicalLocation"]["region"]["startLine"];
                    if line.as_u64().is_none_or(|n| n < 1) {
                        bad.push(format!("runs[{i}].results[{j}] startLine is not >= 1"));
                    }
                }
            }
        }
    }
    bad
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(CASES))]

    #[test]
    fn every_report_validates(order in subset_shuffled(bad_fixtures())) {
        let mut args = vec!["check".to_string()];
        args.extend(order.iter().cloned());
        args.extend(["--no-declaration".into(), "--format".into(), "json".into()]);
        let json_text = run(&args);
        let report: Value = serde_json::from_str(&json_text).unwrap();
        let schema: Value = serde_json::from_str(
            &std::fs::read_to_string(root().join("docs/output-schema.json")).unwrap(),
        )
        .unwrap();
        let mut errors = Vec::new();
        validate(&schema, &report, "$", &mut errors);
        prop_assert!(errors.is_empty(), "schema: {errors:?}");

        let mut sarif_args = args.clone();
        let fmt = sarif_args.iter().position(|a| a == "json").unwrap();
        sarif_args[fmt] = "sarif".into();
        let log: Value = serde_json::from_str(&run(&sarif_args)).unwrap();
        prop_assert!(sarif_violations(&log).is_empty(), "sarif: {:?}", sarif_violations(&log));
    }
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(CASES))]

    #[test]
    fn rg09_flags_exactly_one_of_eq_and_ne(a in -1000i64..=1000, b in -1000i64..=1000) {
        let src = format!(
            "use litesvm::LiteSVM;\n\
             use solana_sdk::signature::{{Keypair, Signer}};\n\
             #[test]\n\
             fn test_constant_pair() {{\n\
                 let mut svm = LiteSVM::new();\n\
                 let attacker = Keypair::new();\n\
                 svm.airdrop(&attacker.pubkey(), 10_000_000_000).unwrap();\n\
                 assert_eq!({a}, {b});\n\
                 assert_ne!({a}, {b});\n\
             }}\n"
        );
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("poc.rs");
        std::fs::write(&path, &src).unwrap();
        let args = vec![
            "check".to_string(),
            path.to_string_lossy().into_owned(),
            "--no-declaration".into(),
            "--format".into(),
            "json".into(),
        ];
        let report: Value = serde_json::from_str(&run(&args)).unwrap();
        let rg09 = report["findings"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|f| f["rule"] == "RG09")
            .count();
        prop_assert_eq!(rg09, 1, "a={} b={}: {:?}", a, b, report);
    }
}
