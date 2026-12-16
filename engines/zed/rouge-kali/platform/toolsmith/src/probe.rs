//! Locate binaries on PATH and capture their help output with a hard timeout.
use crate::parse;
use std::io::Read;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Default)]
pub struct ProbeResult {
    pub installed: bool,
    pub version: Option<String>,
    pub path: Option<String>,
    pub help_text: String,
    pub synopsis: Option<String>,
    pub options: Vec<String>,
    pub description: Option<String>,
}

pub fn find_on_path(binary: &str) -> Option<PathBuf> {
    if binary.contains('/') {
        let p = PathBuf::from(binary);
        return if is_exec(&p) { Some(p) } else { None };
    }
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path)
        .map(|d| d.join(binary))
        .find(|p| is_exec(p))
}

pub fn is_exec(p: &std::path::Path) -> bool {
    use std::os::unix::fs::PermissionsExt;
    std::fs::metadata(p)
        .map(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
        .unwrap_or(false)
}

/// Run a command with null stdin, merged stdout+stderr, killed after `timeout_secs`.
pub fn run_with_timeout(prog: &str, args: &[&str], timeout_secs: u64) -> Option<String> {
    let mut child = Command::new(prog)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .ok()?;
    // Drain pipes on threads so a chatty child can't block on a full pipe.
    let mut out = child.stdout.take()?;
    let mut err = child.stderr.take()?;
    let t1 = std::thread::spawn(move || {
        let mut b = Vec::new();
        let _ = out.by_ref().take(1 << 20).read_to_end(&mut b);
        b
    });
    let t2 = std::thread::spawn(move || {
        let mut b = Vec::new();
        let _ = err.by_ref().take(1 << 20).read_to_end(&mut b);
        b
    });
    let deadline = Instant::now() + Duration::from_secs(timeout_secs);
    let mut timed_out = false;
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) => {
                if Instant::now() >= deadline {
                    let _ = child.kill();
                    let _ = child.wait();
                    timed_out = true;
                    break;
                }
                std::thread::sleep(Duration::from_millis(20));
            }
            Err(_) => break,
        }
    }
    // After kill, grandchildren may keep pipes open; don't block on join if timed out.
    let (b1, b2) = if timed_out {
        (Vec::new(), Vec::new())
    } else {
        (t1.join().unwrap_or_default(), t2.join().unwrap_or_default())
    };
    let mut s = String::from_utf8_lossy(&b1).into_owned();
    s.push_str(&String::from_utf8_lossy(&b2));
    Some(s)
}

fn useful(s: &str) -> bool {
    !s.trim().is_empty()
}

pub fn probe(binary: &str, timeout_secs: u64) -> ProbeResult {
    let Some(path) = find_on_path(binary) else {
        return ProbeResult::default();
    };
    let p = path.to_string_lossy().into_owned();
    let mut res = ProbeResult { installed: true, path: Some(p.clone()), ..Default::default() };

    for flag in ["--help", "-h"] {
        if let Some(t) = run_with_timeout(&p, &[flag], timeout_secs) {
            if useful(&t) {
                res.help_text = t;
                break;
            }
        }
    }
    if let Some(v) = run_with_timeout(&p, &["--version"], timeout_secs) {
        if useful(&v) {
            res.version = parse::version(&v);
            if res.help_text.is_empty() {
                res.help_text = v;
            }
        }
    }
    if res.version.is_none() {
        res.version = parse::version(&res.help_text);
    }
    if let Some(m) = run_with_timeout("man", &["-P", "cat", binary], timeout_secs) {
        res.description = man_description(&m);
    }
    res.synopsis = parse::synopsis(&res.help_text);
    res.options = parse::options(&res.help_text);
    res
}

/// One-line description from the NAME section of a man page.
fn man_description(man: &str) -> Option<String> {
    let mut lines = man.lines();
    while let Some(l) = lines.next() {
        if l.trim() == "NAME" {
            let d = lines.next()?.trim();
            return if d.is_empty() { None } else { Some(d.chars().take(200).collect()) };
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_binary() {
        let r = probe("definitely-not-a-real-tool-xyz", 1);
        assert!(!r.installed);
    }

    #[test]
    fn timeout_kills_hanging_child() {
        let t = Instant::now();
        let _ = run_with_timeout("sleep", &["30"], 1);
        assert!(t.elapsed() < Duration::from_secs(5));
    }
}
