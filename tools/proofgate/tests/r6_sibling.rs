// R6 A2 fixtures: the assertion behaviour the model must have.
//
// Written BEFORE the model change, so the prediction is on the record with a
// timestamp earlier than the fix. The tests that assert post-fix behaviour are
// `#[ignore]`d until the fix lands; the fix PR un-ignores them. A test that
// asserted the post-fix behaviour could not be committed before the fix.
//
// The `expected.json` beside the fixtures is the machine-readable half: the
// fixture name, what 1.6.0 does, what A2 must do, and the corpus site each
// fixture mirrors (the five findings the R5 B1 diagnosis named, plus the
// review's own probe).

use std::path::PathBuf;
use std::process::Command;

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn binary() -> PathBuf {
    // The test harness runs the built binary; CARGO_BIN_EXE_ points at it.
    PathBuf::from(env!("CARGO_BIN_EXE_realism-gate"))
}

fn rules_fired(file: &str) -> Vec<String> {
    let out = Command::new(binary())
        .args([
            "check",
            &root().join(file).display().to_string(),
            "--no-declaration",
            "--no-config",
            "--format",
            "json",
            "--fail-on",
            "never",
        ])
        .output()
        .expect("the binary runs");
    let stdout = String::from_utf8_lossy(&out.stdout);
    let json: serde_json::Value = serde_json::from_str(&stdout).expect("json report");
    let mut r: Vec<String> = json["findings"]
        .as_array()
        .map(|a| {
            a.iter()
                .map(|f| f["rule"].as_str().unwrap_or("").to_string())
                .collect()
        })
        .unwrap_or_default();
    r.sort();
    r.dedup();
    r
}

fn has_rg08(file: &str) -> bool {
    rules_fired(file).iter().any(|r| r == "RG08")
}

#[test]
fn fixtures_are_present() {
    for f in [
        "eval/recall/fixtures/r6/sib-alone.ts",
        "eval/recall/fixtures/r6/sib-after-passing-sibling.ts",
        "eval/recall/fixtures/r6/b1-03-checked-add.ts",
        "eval/recall/fixtures/r6/b1-03-summary.ts",
        "eval/recall/fixtures/r6/b1-05-closing-authority.ts",
        "eval/recall/fixtures/r6/b1-05-summary.ts",
        "eval/recall/fixtures/r6/b1-woofi-swap.ts",
    ] {
        assert!(root().join(f).exists(), "{f} is missing");
    }
}

// The review's probe, alone. RG08 fires on 1.6.0 already and must keep firing.
#[test]
fn probe_alone_fires_rg08() {
    assert!(has_rg08("eval/recall/fixtures/r6/sib-alone.ts"));
}

// The review's probe, after a passing sibling. Silent on 1.6.0 (the defect);
// RG08 must fire after A2.
#[test]
#[ignore = "A2: the model change that makes this pass is not merged yet"]
fn probe_after_passing_sibling_fires_rg08() {
    assert!(has_rg08(
        "eval/recall/fixtures/r6/sib-after-passing-sibling.ts"
    ));
}

// The five B1 sites. Each is silent on 1.6.0 because an earlier sibling's
// assertion is counted as the later test's; each must fire after A2.
#[test]
#[ignore = "A2: the model change that makes this pass is not merged yet"]
fn b1_sites_fire_rg08() {
    for f in [
        "eval/recall/fixtures/r6/b1-03-checked-add.ts",
        "eval/recall/fixtures/r6/b1-03-summary.ts",
        "eval/recall/fixtures/r6/b1-05-closing-authority.ts",
        "eval/recall/fixtures/r6/b1-05-summary.ts",
        "eval/recall/fixtures/r6/b1-woofi-swap.ts",
    ] {
        assert!(has_rg08(f), "RG08 must fire on {f} after A2");
    }
}
