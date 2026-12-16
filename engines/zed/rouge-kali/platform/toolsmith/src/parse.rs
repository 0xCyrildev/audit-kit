//! Pure functions over help text.

/// First line after/containing "Usage:" or "usage:" (case-insensitive on the word).
pub fn synopsis(help: &str) -> Option<String> {
    let lines: Vec<&str> = help.lines().collect();
    for (i, line) in lines.iter().enumerate() {
        let lower = line.to_lowercase();
        if let Some(pos) = lower.find("usage:") {
            // pos is a byte offset in lowercase; only trust it if it is a char boundary in the original
            let after = line.get(pos + 6..).unwrap_or("").trim();
            if !after.is_empty() {
                return Some(clip(after));
            }
            for next in lines.iter().skip(i + 1) {
                let t = next.trim();
                if !t.is_empty() {
                    return Some(clip(t));
                }
            }
            return None;
        }
    }
    None
}

/// Lines whose trimmed form starts with '-', de-duplicated, capped at 40.
pub fn options(help: &str) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for line in help.lines() {
        let t = line.trim();
        if !t.starts_with('-') || t.len() < 2 || t.chars().all(|c| c == '-' || c == '=') {
            continue;
        }
        if t.chars().any(|c| c.is_control() && c != '\t') {
            continue;
        }
        let t = clip(t);
        if !out.contains(&t) {
            out.push(t);
            if out.len() >= 40 {
                break;
            }
        }
    }
    out
}

/// Extract a version-looking token from `--version` style output.
pub fn version(text: &str) -> Option<String> {
    let first = text.lines().map(str::trim).find(|l| !l.is_empty())?;
    if first.chars().any(|c| c.is_ascii_digit()) {
        Some(clip(first))
    } else {
        None
    }
}

fn clip(s: &str) -> String {
    let s: String = s.split_whitespace().collect::<Vec<_>>().join(" ");
    if s.chars().count() > 160 {
        let mut c: String = s.chars().take(157).collect();
        c.push_str("...");
        c
    } else {
        s
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const FIX: &str = "Nmap 7.94\nUsage: nmap [opts] {target}\n  -sV  probe\n  -p <ports>\n  -sV  probe\n";

    #[test]
    fn synopsis_inline() {
        assert_eq!(synopsis(FIX).as_deref(), Some("nmap [opts] {target}"));
    }

    #[test]
    fn synopsis_next_line_and_lowercase() {
        assert_eq!(synopsis("usage:\n\n  foo [-x] file\n").as_deref(), Some("foo [-x] file"));
        assert_eq!(synopsis("usage: bar baz").as_deref(), Some("bar baz"));
    }

    #[test]
    fn synopsis_none_and_junk() {
        assert_eq!(synopsis(""), None);
        assert_eq!(synopsis("no help here"), None);
        // multibyte junk must not panic
        let _ = synopsis("İİİ usage: x");
    }

    #[test]
    fn options_dedup_and_filter() {
        let o = options(FIX);
        assert_eq!(o, vec!["-sV probe".to_string(), "-p <ports>".to_string()]);
        assert!(options("---\n-\n====\nplain").is_empty());
    }

    #[test]
    fn options_capped() {
        let big: String = (0..100).map(|i| format!("  --opt{i}  x\n")).collect();
        assert_eq!(options(&big).len(), 40);
    }

    #[test]
    fn version_parse() {
        assert_eq!(version("\nfoo 1.2.3\n").as_deref(), Some("foo 1.2.3"));
        assert_eq!(version("no digits"), None);
    }
}
