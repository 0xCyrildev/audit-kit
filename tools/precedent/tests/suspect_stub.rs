#[allow(dead_code)]
mod support;

use serde_json::Value;
use support::{manifest_dir, run, schema, validate, TempDir};

const STUB: &str = "tests/fixtures/suspect-finding-stub.md";

#[test]
fn the_suspect_stub_layout_is_pinned() {
    let text = std::fs::read_to_string(manifest_dir().join(STUB)).unwrap();
    assert!(text.starts_with("# DRAFT - NOT FOR SUBMISSION\n\n## Question\n\nDoes `"));
    assert!(text.contains("in a way an unprivileged attacker can break, reaching `"));
    assert!(text.contains("This is a hypothesis for a proof of concept, not a finding."));
    let tail: Vec<&str> = text.lines().rev().take(3).collect();
    assert!(tail[2].starts_with("- Mechanism: `") && tail[2].contains("` (generator SX"));
    assert!(tail[1].starts_with("- Assumption: "));
    assert!(tail[0].starts_with("- Falsifier: "));
}

#[test]
fn the_stub_mechanism_is_a_priorart_root_cause_id() {
    let text = std::fs::read_to_string(manifest_dir().join(STUB)).unwrap();
    let mech = text
        .lines()
        .find_map(|l| l.strip_prefix("- Mechanism: `"))
        .and_then(|l| l.split('`').next())
        .unwrap();
    let taxonomy = std::fs::read_to_string(manifest_dir().join("vocab/taxonomy.yaml")).unwrap();
    assert!(
        taxonomy.contains(&format!("id: {mech}")),
        "{mech} is not a root-cause id in vocab/taxonomy.yaml"
    );
}

#[test]
fn check_reads_the_suspect_stub_and_answers_with_valid_json() {
    let tmp = TempDir::new("suspect-stub");
    tmp.copy_dir(&manifest_dir().join("examples/dossier-demo"), "program");
    let out = tmp.join("demo.dossier");
    let b = run(&[
        "build",
        tmp.join("program").to_str().unwrap(),
        "--out",
        out.to_str().unwrap(),
    ]);
    assert_eq!(b.code, 0, "{}", b.stderr);
    let stub = manifest_dir().join(STUB);
    let r = run(&[
        "check",
        stub.to_str().unwrap(),
        "--dossier",
        out.to_str().unwrap(),
        "--json",
    ]);
    assert!(r.code == 0 || r.code == 1, "exit {}: {}", r.code, r.stderr);
    let report: Value = serde_json::from_str(&r.stdout).unwrap();
    let errors = validate(&schema("check.schema.json"), &report);
    assert!(errors.is_empty(), "{errors:#?}");
    assert_eq!(report["schema"], "priorart.check/v1");
}
