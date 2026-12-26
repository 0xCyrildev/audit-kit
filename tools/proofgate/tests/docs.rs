use realism_gate::rules::{RULES, catalog};
use std::path::{Path, PathBuf};
use std::process::Command;

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn bless() -> bool {
    std::env::var_os("REALISM_GATE_BLESS").is_some()
}

fn norm(s: &str) -> String {
    s.replace("\r\n", "\n")
}

#[test]
fn rule_pages_are_current() {
    let dir = root().join("docs/rules");
    for r in RULES {
        let path = dir.join(format!("{}.md", r.id));
        let want = catalog::markdown(r);
        if bless() {
            std::fs::create_dir_all(&dir).unwrap();
            std::fs::write(&path, &want).unwrap();
            continue;
        }
        let have = std::fs::read_to_string(&path).unwrap_or_else(|_| {
            panic!(
                "{} is missing; run with REALISM_GATE_BLESS=1",
                path.display()
            )
        });
        assert_eq!(
            norm(&have),
            want,
            "{} is stale; run with REALISM_GATE_BLESS=1",
            path.display()
        );
    }
    let pages = std::fs::read_dir(&dir).unwrap().count();
    assert_eq!(
        pages,
        RULES.len(),
        "docs/rules has pages for rules that do not exist"
    );
}

#[test]
fn claims_scorecard_is_current() {
    let results = std::fs::read_to_string(root().join("eval/claims/results.json"))
        .expect("eval/claims/results.json");
    let doc: serde_json::Value = serde_json::from_str(&results).expect("results.json is json");
    let want = doc["scorecard"].as_str().expect("scorecard string");
    let docs =
        std::fs::read_to_string(root().join("docs/precision.md")).expect("docs/precision.md");
    let begin = "<!-- BEGIN CLAIMS SCORECARD -->";
    let end = "<!-- END CLAIMS SCORECARD -->";
    let have = docs
        .split(begin)
        .nth(1)
        .and_then(|s| s.split(end).next())
        .expect("scorecard markers in docs/precision.md");
    assert_eq!(
        norm(have).trim(),
        norm(want).trim(),
        "docs/precision.md scorecard is stale; run python eval/claims/run.py --check"
    );
}

#[test]
fn solana_poc_table_is_current() {
    let results = std::fs::read_to_string(root().join("eval/solana-poc/results.json"))
        .expect("eval/solana-poc/results.json");
    let doc: serde_json::Value = serde_json::from_str(&results).expect("results.json is json");
    let want = doc["docs_block"].as_str().expect("docs_block string");
    let docs =
        std::fs::read_to_string(root().join("docs/precision.md")).expect("docs/precision.md");
    let begin = "<!-- BEGIN SOLANA POC TABLE -->";
    let end = "<!-- END SOLANA POC TABLE -->";
    let have = docs
        .split(begin)
        .nth(1)
        .and_then(|s| s.split(end).next())
        .expect("Solana PoC markers in docs/precision.md");
    assert_eq!(
        norm(have).trim(),
        norm(want).trim(),
        "docs/precision.md Solana PoC table is stale; run python eval/solana-poc/measure.py --check"
    );
}

fn readme_block_is_current(name: &str, dir: &str) {
    let (begin, end_mark) = (
        format!("<!-- BEGIN:{name} -->"),
        format!("<!-- END:{name} -->"),
    );
    // RG01, RG04 and RG06 ship at note on Solana until the fresh measurement
    // supports more (docs/precision.md), so the example asks for note-level
    // failures; the Solidity example fails either way.
    let out = Command::new(env!("CARGO_BIN_EXE_realism-gate"))
        .args([
            "check",
            "--color",
            "never",
            "--no-declaration",
            "--fail-on",
            "note",
        ])
        .current_dir(root().join(dir))
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(1), "{dir} is meant to fail");
    let text = String::from_utf8(out.stdout).unwrap();
    let block = format!("{begin}\n\n```text\n{text}```\n\n{end_mark}");

    let readme_path = root().join("README.md");
    let readme = norm(&std::fs::read_to_string(&readme_path).unwrap());
    let start = readme
        .find(&begin)
        .unwrap_or_else(|| panic!("README has no {name} block"));
    let end = readme
        .find(&end_mark)
        .unwrap_or_else(|| panic!("README's {name} block is not closed"))
        + end_mark.len();
    let current = &readme[start..end];
    if bless() {
        let updated = format!("{}{}{}", &readme[..start], block, &readme[end..]);
        std::fs::write(&readme_path, updated).unwrap();
        return;
    }
    assert_eq!(
        current, block,
        "README {name} block is stale; run with REALISM_GATE_BLESS=1"
    );
}

fn replace_block(name: &str, block: &str) {
    let (begin, end_mark) = (
        format!("<!-- BEGIN:{name} -->"),
        format!("<!-- END:{name} -->"),
    );
    let readme_path = root().join("README.md");
    let readme = norm(&std::fs::read_to_string(&readme_path).unwrap());
    let start = readme
        .find(&begin)
        .unwrap_or_else(|| panic!("README has no {name} block"));
    let end = readme
        .find(&end_mark)
        .unwrap_or_else(|| panic!("README's {name} block is not closed"))
        + end_mark.len();
    let current = &readme[start..end];
    if bless() {
        let updated = format!("{}{}{}", &readme[..start], block, &readme[end..]);
        std::fs::write(&readme_path, updated).unwrap();
        return;
    }
    assert_eq!(
        current, block,
        "README {name} block is stale; run with REALISM_GATE_BLESS=1"
    );
}

#[test]
fn readme_examples_are_current() {
    // One at a time: each rewrites README.md when blessing.
    readme_block_is_current("example", "examples/vault-drain");
    readme_block_is_current("example-rust", "examples/solana-vault-drain");
    readme_block_is_current("example-anchor", "examples/anchor-vault-drain");
    first_example_is_current();
}

fn first_example_is_current() {
    let dir = root().join("examples/stolen-owner");
    let test = norm(&std::fs::read_to_string(dir.join("test/StolenOwner.t.sol")).unwrap());
    let start = test
        .find("    function test_attackerDrainsVault")
        .expect("the exploit function");
    let body: String = test[start..]
        .trim_end()
        .trim_end_matches('}')
        .trim_end()
        .lines()
        .map(|l| format!("{}\n", l.strip_prefix("    ").unwrap_or(l)))
        .collect();
    let name = "first-example-test";
    replace_block(
        name,
        &format!("<!-- BEGIN:{name} -->\n\n```solidity\n{body}```\n\n<!-- END:{name} -->"),
    );

    let out = Command::new(env!("CARGO_BIN_EXE_realism-gate"))
        .args(["check", "--color", "never", "--no-declaration"])
        .current_dir(&dir)
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(1), "the first example must fail");
    let text = String::from_utf8(out.stdout).unwrap();
    // The findings and the verdict; the fixed footer is in the examples below.
    let end = text.find("realism-gate reads the test").expect("footer");
    let shown = text[..end].trim_end();
    let name = "first-example";
    replace_block(
        name,
        &format!("<!-- BEGIN:{name} -->\n\n```text\n{shown}\n```\n\n<!-- END:{name} -->"),
    );
}

fn copy_dir(from: &Path, to: &Path) {
    std::fs::create_dir_all(to).unwrap();
    for entry in std::fs::read_dir(from).unwrap() {
        let entry = entry.unwrap();
        let path = entry.path();
        let dest = to.join(entry.file_name());
        if path.is_dir() {
            copy_dir(&path, &dest);
        } else {
            std::fs::copy(&path, &dest).unwrap();
        }
    }
}

fn git(dir: &Path, args: &[&str]) -> std::process::Output {
    Command::new("git")
        .args(args)
        .current_dir(dir)
        .env("GIT_AUTHOR_DATE", "2026-11-12T00:00:00+00:00")
        .env("GIT_COMMITTER_DATE", "2026-11-12T00:00:00+00:00")
        .env("GIT_AUTHOR_NAME", "realism-gate fixture")
        .env("GIT_AUTHOR_EMAIL", "fixture@example.invalid")
        .env("GIT_COMMITTER_NAME", "realism-gate fixture")
        .env("GIT_COMMITTER_EMAIL", "fixture@example.invalid")
        .output()
        .expect("git runs")
}

fn with_target<T>(f: impl FnOnce(&str, &str) -> T) -> T {
    static LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());
    let _guard = LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let (dir, sha) = target_repo();
    f(&dir, &sha)
}

fn target_repo() -> (String, String) {
    let dir = root().join("examples/rain-usdr/.target-repo");
    let _ = std::fs::remove_dir_all(&dir);
    copy_dir(&root().join("examples/rain-usdr/protocol"), &dir);
    assert!(git(&dir, &["init", "-q"]).status.success());
    assert!(git(&dir, &["add", "-A"]).status.success());
    let commit = git(
        &dir,
        &["commit", "-q", "-m", "RAIN-USDR target tree (fixture)"],
    );
    assert!(
        commit.status.success(),
        "git commit failed: {}",
        String::from_utf8_lossy(&commit.stderr)
    );
    let out = git(&dir, &["rev-parse", "HEAD"]);
    let sha = String::from_utf8_lossy(&out.stdout).trim().to_string();
    (".target-repo".to_string(), sha)
}

fn claims_args(target: &str, commit: &str) -> Vec<String> {
    vec![
        "check".into(),
        "test".into(),
        "--report".into(),
        "finding.md".into(),
        "--target".into(),
        target.into(),
        "--target-commit".into(),
        commit.into(),
        "--no-config".into(),
        "--no-declaration".into(),
        "--color".into(),
        "never".into(),
    ]
}

fn run_claims(extra: &[&str], expected: i32) -> String {
    with_target(|target, commit| {
        let mut args = claims_args(target, commit);
        args.extend(extra.iter().map(|s| s.to_string()));
        let out = Command::new(env!("CARGO_BIN_EXE_realism-gate"))
            .args(&args)
            .current_dir(root().join("examples/rain-usdr"))
            .env("NO_COLOR", "1")
            .output()
            .unwrap();
        assert_eq!(
            out.status.code(),
            Some(expected),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        String::from_utf8(out.stdout).unwrap()
    })
}

#[test]
fn readme_claims_example_is_current() {
    let text = run_claims(&[], 0);
    let block = format!(
        "<!-- BEGIN:example-claims -->\n\n```text\n{text}```\n\n<!-- END:example-claims -->"
    );
    replace_block("example-claims", &block);
}

#[test]
fn the_golden_card_is_current() {
    with_target(the_golden_card_at);
}

fn the_golden_card_at(target: &str, commit: &str) {
    let card_dir = root().join("examples/rain-usdr");
    let bless = bless();
    let out_dir = if bless {
        card_dir.clone()
    } else {
        let dir = std::env::temp_dir().join(format!("rg-card-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    };
    let mut args = claims_args(target, commit);
    args.extend([
        "--card".to_string(),
        out_dir.join("card.md").display().to_string(),
        "--card-json".to_string(),
        out_dir.join("card.json").display().to_string(),
    ]);
    let out = Command::new(env!("CARGO_BIN_EXE_realism-gate"))
        .args(&args)
        .current_dir(&card_dir)
        .env("NO_COLOR", "1")
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(0));
    for name in ["card.md", "card.json"] {
        let generated = std::fs::read_to_string(out_dir.join(name)).unwrap();
        let path = card_dir.join(name);
        if bless {
            std::fs::write(&path, &generated).unwrap();
            continue;
        }
        let have = std::fs::read_to_string(&path).unwrap_or_else(|_| {
            panic!(
                "{} is missing; run with REALISM_GATE_BLESS=1",
                path.display()
            )
        });
        assert_eq!(
            norm(&have),
            norm(&generated),
            "{} is stale; run with REALISM_GATE_BLESS=1",
            path.display()
        );
    }
    if !bless {
        let _ = std::fs::remove_dir_all(&out_dir);
    }
}

#[test]
fn action_default_version_is_the_crate_version() {
    let action = std::fs::read_to_string(root().join("action.yml")).unwrap();
    let want = format!("RG_DEFAULT_VERSION: v{}", env!("CARGO_PKG_VERSION"));
    assert!(
        action.lines().any(|l| l.trim() == want),
        "action.yml must set `{want}`"
    );
}

#[test]
fn server_json_version_is_the_crate_version() {
    let want = env!("CARGO_PKG_VERSION");
    let text = std::fs::read_to_string(root().join("server.json")).unwrap();
    let v: serde_json::Value = serde_json::from_str(&text).expect("server.json is JSON");
    assert_eq!(v["version"], want, "server.json top-level version");
    let packages = v["packages"].as_array().expect("server.json packages");
    let pkg = packages
        .iter()
        .find(|p| p["identifier"] == "realism-gate")
        .expect("server.json packages lists realism-gate");
    assert_eq!(pkg["version"], want, "server.json package version");
}

#[test]
fn action_metadata_meets_the_marketplace_rules() {
    let action = std::fs::read_to_string(root().join("action.yml")).unwrap();
    let top = |key: &str| {
        action
            .lines()
            .find_map(|l| l.strip_prefix(&format!("{key}: ")))
            .map(|v| v.trim().trim_matches('"').to_string())
    };
    let name = top("name").expect("action.yml needs a top-level name");
    assert!(!name.is_empty());
    let description = top("description").expect("action.yml needs a top-level description");
    assert!(
        description.chars().count() < 125,
        "action.yml description is {} characters; the Marketplace needs fewer than 125",
        description.chars().count()
    );
    let branding: Vec<&str> = action
        .lines()
        .skip_while(|l| *l != "branding:")
        .skip(1)
        .take_while(|l| l.starts_with("  "))
        .collect();
    assert!(
        branding.iter().any(|l| l.trim().starts_with("icon: ")),
        "branding.icon"
    );
    let colours = [
        "white",
        "yellow",
        "blue",
        "green",
        "orange",
        "red",
        "purple",
        "gray-dark",
    ];
    assert!(
        branding
            .iter()
            .filter_map(|l| l.trim().strip_prefix("color: "))
            .any(|c| colours.contains(&c)),
        "branding.color must be one of {colours:?}"
    );
    let roots = ["action.yml", "action.yaml"]
        .iter()
        .filter(|f| root().join(f).exists())
        .count();
    assert_eq!(roots, 1, "exactly one action metadata file at the root");
}
