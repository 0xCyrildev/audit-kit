use realism_gate::engine::{Options, analyze};
use realism_gate::project::Project;
use std::path::PathBuf;

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord)]
struct Flag {
    rule: String,
    line: u32,
    column: u32,
    severity: String,
}

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn flags(sources: &[(&str, &str)]) -> Vec<Flag> {
    let project = Project::from_sources(sources);
    let report = analyze(&project, None, &Options::default());
    let mut out: Vec<Flag> = report
        .active()
        .map(|f| Flag {
            rule: f.rule.to_string(),
            line: f.line,
            column: f.column,
            severity: format!("{:?}", f.severity),
        })
        .collect();
    out.sort();
    out
}

fn one(path: &str, source: &str) -> Vec<Flag> {
    flags(&[(path, source)])
}

fn bad_fixtures() -> Vec<(String, String)> {
    let dir = root().join("tests/fixtures/bad");
    let mut out = Vec::new();
    let mut entries: Vec<_> = std::fs::read_dir(&dir)
        .expect("tests/fixtures/bad")
        .filter_map(Result::ok)
        .map(|e| e.path())
        .collect();
    entries.sort();
    for path in entries {
        let ext_ok = matches!(
            path.extension().and_then(|e| e.to_str()),
            Some("sol" | "rs" | "ts")
        );
        if !ext_ok || !path.is_file() {
            continue;
        }
        let rel = format!(
            "tests/fixtures/bad/{}",
            path.file_name().unwrap().to_string_lossy()
        );
        let text = std::fs::read_to_string(&path).unwrap();
        out.push((rel, text));
    }
    assert!(out.len() >= 40, "only {} fixtures found", out.len());
    out
}

fn shifted(flags: &[Flag], by: u32) -> Vec<Flag> {
    let mut out: Vec<Flag> = flags
        .iter()
        .map(|f| Flag {
            line: f.line + by,
            ..f.clone()
        })
        .collect();
    out.sort();
    out
}

#[test]
fn appending_comments_does_not_change_a_finding() {
    for (path, source) in bad_fixtures() {
        let before = one(&path, &source);
        let after = one(
            &path,
            &format!("{source}\n// appended: not part of the PoC\n"),
        );
        assert_eq!(
            before, after,
            "{path}: a trailing comment changed a finding"
        );
    }
}

#[test]
fn leading_blank_lines_only_shift_the_line_numbers() {
    for (path, source) in bad_fixtures() {
        let before = one(&path, &source);
        let after = one(&path, &format!("\n\n\n{source}"));
        assert_eq!(
            shifted(&before, 3),
            after,
            "{path}: leading blank lines changed more than the line numbers"
        );
    }
}

fn renamed_test(source: &str) -> Option<String> {
    for (needle, replacement) in [
        ("function test_", "function test_renamedX"),
        ("fn test_", "fn test_renamedX"),
    ] {
        if let Some(i) = source.find(needle) {
            let mut out = String::with_capacity(source.len() + 8);
            out.push_str(&source[..i]);
            out.push_str(replacement);
            // Skip the original identifier characters that follow the prefix.
            let rest = &source[i + needle.len()..];
            let skip = rest
                .find(|c: char| !(c.is_ascii_alphanumeric() || c == '_'))
                .unwrap_or(rest.len());
            out.push_str(&rest[skip..]);
            return Some(out);
        }
    }
    None
}

#[test]
fn renaming_a_test_function_does_not_change_a_finding() {
    let mut renamed = 0;
    for (path, source) in bad_fixtures() {
        if path.ends_with(".ts") {
            // An Anchor test title is a documented name input (`is_setup_title`);
            // the TypeScript relation is pinned separately below.
            continue;
        }
        let Some(after_src) = renamed_test(&source) else {
            continue;
        };
        renamed += 1;
        let before = one(&path, &source);
        let after = one(&path, &after_src);
        assert_eq!(
            before, after,
            "{path}: renaming the test function changed a finding"
        );
    }
    assert!(renamed >= 20, "only {renamed} test functions renamed");
}

#[test]
fn renaming_a_plain_local_does_not_change_a_finding() {
    // `before` is a measurement local in RG04_storage_write.t.sol; its name is
    // not identity-shaped and no rule reads it.
    let path = "tests/fixtures/bad/RG04_storage_write.t.sol";
    let source = std::fs::read_to_string(root().join(path)).unwrap();
    let renamed = source.replace("before", "baseline");
    assert_ne!(source, renamed);
    assert_eq!(
        one(path, &source),
        one(path, &renamed),
        "renaming a plain local changed a finding"
    );
}

#[test]
fn renaming_a_solidity_helper_does_not_change_a_finding() {
    // `_checkDrained` is an internal helper called from the test; its name is
    // not identity-shaped and no rule reads it.
    let path = "tests/fixtures/good/HelperAttack.t.sol";
    let source = std::fs::read_to_string(root().join(path)).unwrap();
    let renamed = source.replace("_checkDrained", "_verifyDrained");
    assert_ne!(source, renamed);
    assert_eq!(
        one(path, &source),
        one(path, &renamed),
        "renaming a helper changed a finding"
    );
}

// ---------------------------------------------------------------------------
// Documented exceptions: the two places a name is read on purpose.

#[test]
fn a_setup_word_on_the_only_attack_does_not_hide_it() {
    // The same PoC as RG10_no_baseline.ts with the only transaction renamed
    // `initializeWithdraw`. The setup-word fallback is a tiebreak between
    // setup and attack, so it must not demote the last transaction. This is
    // the 1.5.4 regression, pinned here as the documented name-reading rule.
    let text =
        std::fs::read_to_string(root().join("tests/fixtures/bad/RG10_no_baseline.ts")).unwrap();
    let mut renamed = text.clone();
    for name in ["withdraw", "withdrawAll", "claim", "drain"] {
        if renamed.contains(name) {
            renamed = renamed.replace(name, "initializeWithdraw");
            break;
        }
    }
    if text == renamed {
        // The fixture's instruction name is unknown to this list; find the
        // method call and rename it instead.
        if let Some(i) = text.find(".methods.") {
            let start = i + ".methods.".len();
            let end = text[start..].find('(').map(|e| start + e).unwrap_or(start);
            renamed = format!("{}initializeWithdraw{}", &text[..start], &text[end..]);
        }
    }
    let path = "tests/fixtures/bad/RG10_no_baseline.ts";
    assert_eq!(
        one(path, &text),
        one(path, &renamed),
        "a setup word on the only attack changed the finding"
    );
}

#[test]
fn renaming_a_non_setup_test_title_does_not_change_a_finding() {
    // `drains the vault` does not lead with a setup verb, so `is_setup_title`
    // is false before and after; the title is not read by any rule here.
    let path = "tests/fixtures/bad/RG10_setup_word_exploit.ts";
    let source = std::fs::read_to_string(root().join(path)).unwrap();
    let renamed = source.replace("drains the vault", "takes the funds");
    assert_ne!(source, renamed);
    assert_eq!(
        one(path, &source),
        one(path, &renamed),
        "renaming a non-setup test title changed a finding"
    );
}
