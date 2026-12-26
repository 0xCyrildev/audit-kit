#[allow(dead_code)]
mod support;

use support::{run, TempDir};

const AUDIT: &str = "# Review\n\n## H-01 Rounding strands fees\n\n\
    `settleRebate` rounds the fee index up, so `claimRewards` reverts when the \
    recorded total is one unit above the collected balance.\n";

fn found_section(finding: &str) -> String {
    let tmp = TempDir::new("matcher-limits");
    tmp.write("program/audits/review.md", AUDIT);
    let finding = tmp.write("finding.md", finding);
    let dossier = tmp.join("p.dossier");
    let (program, out) = (tmp.join("program"), dossier.to_str().unwrap());
    let built = run(&["build", program.to_str().unwrap(), "--out", out]);
    assert_eq!(built.code, 0, "{}{}", built.stdout, built.stderr);
    let checked = run(&["check", finding.to_str().unwrap(), "--dossier", out]);
    assert_eq!(checked.code, 0, "{}{}", checked.stdout, checked.stderr);
    let text = checked.stdout;
    let end = text.find("IS IT EXCLUDED?").expect("next section");
    text[..end].to_string()
}

#[test]
fn a_reworded_duplicate_with_no_identifiers_is_missed() {
    // The same bug as the audit's, told without naming any code.
    let section = found_section(
        "# Fees get stuck\n\nThe fee index is rounded up when a rebate is settled. \
         The recorded total then exceeds the collected balance by one unit, and \
         every later reward claim reverts.\n",
    );
    assert!(section.contains("nothing ranked"), "{section}");
}

#[test]
fn an_unrelated_bug_that_names_the_same_two_functions_is_listed() {
    // A missing access check, not a rounding bug. Only the names are shared.
    let section = found_section(
        "# Anyone can redirect rewards\n\n`claimRewards` lets the caller choose the \
         recipient without a permission check, and so does `settleRebate`.\n",
    );
    assert!(section.contains("1 prior item to read"), "{section}");
    assert!(section.contains("H-01 Rounding strands fees"), "{section}");
    assert!(
        section.contains("shared: claimrewards, settlerebate"),
        "{section}"
    );
}
