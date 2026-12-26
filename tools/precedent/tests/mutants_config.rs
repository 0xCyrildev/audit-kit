use regex::Regex;
use std::path::Path;

#[test]
fn every_excluded_mutant_still_points_at_its_operator() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let config = std::fs::read_to_string(root.join(".cargo/mutants.toml")).unwrap();
    let entry =
        Regex::new(r"^'([^:]+):\(?([\d|]+)\)?:\(?([\d|]+)\)?: (?:replace match guard|replace|delete) (.+?)(?: with .*)?',$")
            .unwrap();
    let mut checked = 0;
    for line in config.lines().map(str::trim) {
        if !line.starts_with('\'') {
            continue;
        }
        let part = entry
            .captures(line)
            .unwrap_or_else(|| panic!("cannot read {line}"));
        let file = part[1].replace('\\', "");
        let operator = part[4].replace('\\', "");
        let source = std::fs::read_to_string(root.join(&file)).unwrap();
        for row in part[2].split('|').map(|n| n.parse::<usize>().unwrap()) {
            for col in part[3].split('|').map(|n| n.parse::<usize>().unwrap()) {
                let text: String = source
                    .lines()
                    .nth(row - 1)
                    .unwrap_or("")
                    .chars()
                    .skip(col - 1)
                    .collect();
                let next = text.strip_prefix(operator.as_str());
                assert!(
                    next.is_some_and(|rest| !rest.starts_with('=')),
                    "{file}:{row}:{col} no longer has `{operator}`: {text:?}"
                );
                checked += 1;
            }
        }
    }
    assert!(checked > 0, "no exclusion was read");
}
