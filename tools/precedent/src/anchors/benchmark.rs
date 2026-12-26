use crate::anchors::cite::cites_code;
use crate::anchors::index::{parse_repo, IndexOptions, IndexSet};
use crate::anchors::{resolve_text, ANCHORS_BENCH_SCHEMA};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::Command;

pub const DEV_CORPORA: [&str; 6] = [
    "tapioca",
    "pooltogether",
    "maia-c4",
    "panoptic-c4",
    "party-c4",
    "wildcat-c4",
];

#[derive(Debug, Clone)]
pub struct BenchOptions {
    pub benchmark_root: PathBuf,
    pub cache_root: PathBuf,
    pub sources_root: PathBuf,
    pub allow_unverified_commit: bool,
    pub corpora: Vec<String>,
}

impl BenchOptions {
    pub fn new(
        benchmark_root: impl Into<PathBuf>,
        cache_root: impl Into<PathBuf>,
        sources_root: impl Into<PathBuf>,
    ) -> Self {
        Self {
            benchmark_root: benchmark_root.into(),
            cache_root: cache_root.into(),
            sources_root: sources_root.into(),
            allow_unverified_commit: false,
            corpora: DEV_CORPORA.iter().map(|s| s.to_string()).collect(),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum CorpusStatus {
    Measured,
    Blocked,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Rate {
    pub resolved: usize,
    pub citing: usize,
    pub point: f64,
    pub wilson: Option<[f64; 2]>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CorpusReport {
    pub corpus: String,
    pub status: CorpusStatus,
    pub blocked_reason: Option<String>,
    pub audited_repo: Option<String>,
    pub audited_commit: Option<String>,
    pub source_checkout: Option<String>,
    pub commit_verified: bool,
    pub files_indexed: Option<usize>,
    pub files_unparsed: Option<usize>,
    pub codebase_pins: Vec<String>,
    pub indexed_repos: Vec<String>,
    pub index_notes: Vec<String>,
    pub findings_total: usize,
    pub findings_citing_code: usize,
    pub findings_resolved: Option<usize>,
    pub resolution_rate: Option<Rate>,
    pub abstention_citations_by_reason: BTreeMap<String, usize>,
    pub unresolved_findings_by_reason: BTreeMap<String, usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PooledReport {
    pub measured_corpora: usize,
    pub blocked_corpora: usize,
    pub findings_citing_code: usize,
    pub findings_resolved: usize,
    pub resolution_rate: Rate,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BenchReport {
    pub schema: String,
    pub tool_version: String,
    pub benchmark_root: String,
    pub cache_root: String,
    pub sources_root: String,
    pub cites_code_definition: Vec<String>,
    pub corpora: Vec<CorpusReport>,
    pub pooled: Option<PooledReport>,
}

pub fn wilson(k: usize, n: usize) -> Option<[f64; 2]> {
    if n == 0 || n < 5 {
        return None;
    }
    let p = k as f64 / n as f64;
    let z = 1.959_963_984_540_054_f64;
    let denom = 1.0 + z * z / n as f64;
    let centre = (p + z * z / (2.0 * n as f64)) / denom;
    let half = z * ((p * (1.0 - p) / n as f64) + z * z / (4.0 * (n as f64).powi(2))).sqrt() / denom;
    Some([
        round4((centre - half).max(0.0)),
        round4((centre + half).min(1.0)),
    ])
}

fn round4(v: f64) -> f64 {
    (v * 10_000.0).round() / 10_000.0
}

fn rate(k: usize, n: usize) -> Rate {
    Rate {
        resolved: k,
        citing: n,
        point: if n == 0 {
            0.0
        } else {
            round4(k as f64 / n as f64)
        },
        wilson: wilson(k, n),
    }
}

pub fn bench(options: &BenchOptions) -> Result<BenchReport, String> {
    let mut corpora = Vec::new();
    for name in &options.corpora {
        corpora.push(measure_corpus(name, options));
    }
    let measured: Vec<&CorpusReport> = corpora
        .iter()
        .filter(|c| c.status == CorpusStatus::Measured)
        .collect();
    let blocked_count = corpora.len() - measured.len();
    let pooled = if measured.is_empty() {
        None
    } else {
        let citing: usize = measured.iter().map(|c| c.findings_citing_code).sum();
        let resolved: usize = measured
            .iter()
            .map(|c| c.findings_resolved.unwrap_or(0))
            .sum();
        Some(PooledReport {
            measured_corpora: measured.len(),
            blocked_corpora: blocked_count,
            findings_citing_code: citing,
            findings_resolved: resolved,
            resolution_rate: rate(resolved, citing),
        })
    };
    Ok(BenchReport {
        schema: ANCHORS_BENCH_SCHEMA.to_string(),
        tool_version: env!("CARGO_PKG_VERSION").to_string(),
        benchmark_root: normalise_root(&options.benchmark_root),
        cache_root: normalise_root(&options.cache_root),
        sources_root: normalise_root(&options.sources_root),
        cites_code_definition: vec![
            "a token ending in `.sol`, with an optional `:N`, `:N-M`, `#LN` or `#LN-LM` line fragment".to_string(),
            "a GitHub `blob`/`tree` URL to a `.sol` file, with an optional `#L` line fragment".to_string(),
            "a backticked identifier after stripping a call's parentheses and keeping the last dotted member, excluding Solidity keywords, type names and builtins".to_string(),
            "the word `function` followed by an identifier".to_string(),
            "a plain `Contract.member` pair: an uppercase type qualifier, a dot, and a member name".to_string(),
        ],
        corpora,
        pooled,
    })
}

fn normalise_root(path: &Path) -> String {
    path.to_string_lossy().replace('\\', "/")
}

fn measure_corpus(name: &str, options: &BenchOptions) -> CorpusReport {
    let benchmark_dir = if name == "tapioca" || !options.benchmark_root.join(name).is_dir() {
        options.benchmark_root.clone()
    } else {
        options.benchmark_root.join(name)
    };
    let is_root_corpus = benchmark_dir == options.benchmark_root;
    let cache_dir = if is_root_corpus {
        options.cache_root.clone()
    } else {
        options.cache_root.join(name)
    };

    let mut report = CorpusReport {
        corpus: name.to_string(),
        status: CorpusStatus::Blocked,
        blocked_reason: None,
        audited_repo: None,
        audited_commit: None,
        source_checkout: None,
        commit_verified: false,
        files_indexed: None,
        files_unparsed: None,
        codebase_pins: Vec::new(),
        indexed_repos: Vec::new(),
        index_notes: Vec::new(),
        findings_total: 0,
        findings_citing_code: 0,
        findings_resolved: None,
        resolution_rate: None,
        abstention_citations_by_reason: BTreeMap::new(),
        unresolved_findings_by_reason: BTreeMap::new(),
    };

    // The pinned audited repository and commit are in the committed
    // cache.lock.json, as the `known-issues` source. For every DEV corpus that
    // repository is the contest snapshot the findings cite.
    let lock_path = benchmark_dir.join("cache.lock.json");
    let lock = match std::fs::read_to_string(&lock_path)
        .ok()
        .and_then(|text| serde_json::from_str::<serde_json::Value>(&text).ok())
    {
        Some(lock) => lock,
        None => {
            report.blocked_reason = Some(format!("lock-missing: {}", normalise_root(&lock_path)));
            return report;
        }
    };
    let roles = lock.get("sources").and_then(|s| s.as_object());
    let known = roles.and_then(|r| {
        r.iter()
            .find(|(_, v)| v.get("role").and_then(|x| x.as_str()) == Some("known-issues"))
            .map(|(id, v)| (id.clone(), v.clone()))
    });
    let judging = roles.and_then(|r| {
        r.iter()
            .find(|(_, v)| v.get("role").and_then(|x| x.as_str()) == Some("judging"))
            .map(|(id, v)| (id.clone(), v.clone()))
    });
    let (known_id, known) = match known {
        Some(pair) => pair,
        None => {
            report.blocked_reason = Some("lock has no known-issues source".to_string());
            return report;
        }
    };
    let repo = known
        .get("repo")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let commit = known
        .get("commit")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let known_path = known
        .get("path")
        .and_then(|v| v.as_str())
        .unwrap_or("README.md");
    report.audited_repo = Some(repo.clone());
    report.audited_commit = Some(commit.clone());

    // A Sherlock contest snapshot may split the code across repositories and
    // name each one, with its commit, in the cached README. Those pins are
    // supplementary indexes; the snapshot itself stays the required source.
    let pins = read_codebase_pins(&cache_dir, &known_id, known_path);
    report.codebase_pins = pins
        .iter()
        .map(|pin| format!("{}@{}", pin.repo, pin.commit))
        .collect();

    // Findings live in the judging source's cache directory.
    let finding_paths = match judging {
        Some((judging_id, _)) => {
            let root = cache_dir.join(&judging_id);
            if !root.is_dir() {
                report.blocked_reason = Some(format!(
                    "judging-cache-missing: the local cache has no {judging_id}"
                ));
                return report;
            }
            enumerate_findings(&root)
        }
        None => {
            report.blocked_reason = Some("lock has no judging source".to_string());
            return report;
        }
    };
    report.findings_total = finding_paths.len();

    // Read every finding once. Text-level counts do not need the audited
    // source, so a blocked corpus still reports its denominator.
    let mut texts: Vec<(String, Result<String, String>)> = Vec::with_capacity(finding_paths.len());
    for (id, path) in &finding_paths {
        let text = std::fs::read_to_string(path).map_err(|e| e.to_string());
        if text.as_ref().is_ok_and(|t| cites_code(t)) {
            report.findings_citing_code += 1;
        }
        texts.push((id.clone(), text));
    }

    let checkouts = match discover_checkouts(
        &options.sources_root.join(name),
        options.allow_unverified_commit,
    ) {
        Ok(checkouts) => checkouts,
        Err(reason) => {
            report.blocked_reason = Some(reason);
            return report;
        }
    };
    let source = match find_checkout(&checkouts, &repo, &commit, options.allow_unverified_commit) {
        Ok(source) => source,
        Err(reason) => {
            report.blocked_reason = Some(reason);
            return report;
        }
    };
    report.source_checkout = Some(normalise_root(&source.path));
    report.commit_verified = source.verified;

    let mut indexes = Vec::new();
    match parse_repo(&source.path, &repo, &commit, &IndexOptions::default()) {
        Ok(index) => {
            report.files_indexed = Some(report.files_indexed.unwrap_or(0) + index.files.len());
            report.files_unparsed =
                Some(report.files_unparsed.unwrap_or(0) + index.parse_failures.len());
            report.indexed_repos.push(format!("{repo}@{commit}"));
            indexes.push(index);
        }
        Err(reason) => {
            report.blocked_reason = Some(format!("index-failed: {reason}"));
            return report;
        }
    }
    for pin in &pins {
        if pin.repo == repo {
            continue;
        }
        match find_pin(&checkouts, pin, options.allow_unverified_commit) {
            Ok(found) => {
                match parse_repo(
                    &found.path,
                    &pin.repo,
                    &pin.commit,
                    &IndexOptions::default(),
                ) {
                    Ok(index) => {
                        report.files_indexed =
                            Some(report.files_indexed.unwrap_or(0) + index.files.len());
                        report.files_unparsed =
                            Some(report.files_unparsed.unwrap_or(0) + index.parse_failures.len());
                        report
                            .indexed_repos
                            .push(format!("{}@{}", pin.repo, pin.commit));
                        indexes.push(index);
                    }
                    Err(reason) => report
                        .index_notes
                        .push(format!("pin-index-failed: {}: {reason}", pin.repo)),
                }
            }
            Err(note) => report.index_notes.push(note),
        }
    }
    let index = IndexSet::new(indexes);

    let mut resolved = 0usize;
    let mut unresolved_by_reason: BTreeMap<String, usize> = BTreeMap::new();
    for (_, text) in &texts {
        let text = match text {
            Ok(text) => text,
            Err(_) => {
                *report
                    .abstention_citations_by_reason
                    .entry("io-error".to_string())
                    .or_default() += 1;
                continue;
            }
        };
        let set = resolve_text(text, &index);
        if !set.cites_code {
            continue;
        }
        if set.resolved() {
            resolved += 1;
            continue;
        }
        let mut reasons: Vec<&'static str> =
            set.abstentions.iter().map(|a| a.reason.as_str()).collect();
        reasons.sort();
        reasons.dedup();
        for reason in &reasons {
            *report
                .abstention_citations_by_reason
                .entry(reason.to_string())
                .or_default() += 1;
        }
        let dominant = set
            .abstentions
            .iter()
            .map(|a| a.reason)
            .max_by_key(|r| dominant_priority(*r))
            .map(|r| r.as_str())
            .unwrap_or("not-found");
        *unresolved_by_reason
            .entry(dominant.to_string())
            .or_default() += 1;
    }
    report.status = CorpusStatus::Measured;
    report.findings_resolved = Some(resolved);
    report.resolution_rate = Some(rate(resolved, report.findings_citing_code));
    report.unresolved_findings_by_reason = unresolved_by_reason;
    report
}

fn dominant_priority(reason: crate::anchors::AbstainReason) -> u8 {
    use crate::anchors::AbstainReason::*;
    match reason {
        NoCitation => 0,
        IoError => 10,
        RepoUnavailable => 15,
        CommitMismatch => 20,
        NotFound => 30,
        Ambiguous => 40,
        LineOutOfRange => 50,
        ParseFailure => 60,
        FileMissing => 70,
    }
}

struct SourceCheckout {
    path: PathBuf,
    verified: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct CodebasePin {
    repo: String,
    commit: String,
}

struct Checkout {
    path: PathBuf,
    repo: Option<String>,
    head: Option<String>,
}

fn read_codebase_pins(cache_dir: &Path, known_id: &str, known_path: &str) -> Vec<CodebasePin> {
    let path = cache_dir.join(known_id).join(known_path);
    let Ok(text) = std::fs::read_to_string(path) else {
        return Vec::new();
    };
    let Ok(re) = regex::Regex::new(
        r"\[[^\]]+ @ ([0-9a-fA-F]{40})\]\(https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/tree/[0-9a-fA-F]{40}\)",
    ) else {
        return Vec::new();
    };
    let mut pins: Vec<CodebasePin> = Vec::new();
    for caps in re.captures_iter(&text) {
        let commit = caps.get(1).map(|m| m.as_str()).unwrap_or("");
        let owner = caps.get(2).map(|m| m.as_str()).unwrap_or("");
        let repo = caps.get(3).map(|m| m.as_str()).unwrap_or("");
        if commit.is_empty() || owner.is_empty() || repo.is_empty() {
            continue;
        }
        pins.push(CodebasePin {
            repo: format!("{owner}/{repo}"),
            commit: commit.to_ascii_lowercase(),
        });
    }
    pins.sort_by(|a, b| {
        (a.repo.as_str(), a.commit.as_str()).cmp(&(b.repo.as_str(), b.commit.as_str()))
    });
    pins.dedup();
    pins
}

fn discover_checkouts(
    corpus_sources: &Path,
    allow_unverified: bool,
) -> Result<Vec<Checkout>, String> {
    let mut out = Vec::new();
    if !corpus_sources.is_dir() {
        return Ok(out);
    }
    if is_git_checkout(corpus_sources) {
        out.push(checkout_of(corpus_sources));
    } else if allow_unverified && looks_like_snapshot(corpus_sources) {
        out.push(Checkout {
            path: corpus_sources.to_path_buf(),
            repo: None,
            head: None,
        });
    } else {
        let mut entries: Vec<PathBuf> = std::fs::read_dir(corpus_sources)
            .map_err(|e| format!("source-missing: cannot read sources root: {e}"))?
            .filter_map(|e| e.ok())
            .map(|e| e.path())
            .filter(|p| p.is_dir())
            .collect();
        entries.sort();
        for entry in entries {
            if is_git_checkout(&entry) {
                out.push(checkout_of(&entry));
            } else if allow_unverified && looks_like_snapshot(&entry) {
                out.push(Checkout {
                    path: entry,
                    repo: None,
                    head: None,
                });
            }
        }
    }
    Ok(out)
}

fn checkout_of(path: &Path) -> Checkout {
    Checkout {
        path: path.to_path_buf(),
        repo: git_remote(path).and_then(|url| owner_repo(&url)),
        head: git_head(path),
    }
}

fn checkout_matches(checkout: &Checkout, repo: &str, single: bool) -> bool {
    let expected_name = repo.rsplit('/').next().unwrap_or(repo);
    match &checkout.repo {
        Some(found) => found == repo || found.ends_with(&format!("/{expected_name}")),
        None => {
            single
                || checkout
                    .path
                    .file_name()
                    .map(|n| {
                        n.to_string_lossy().replace('-', "_") == expected_name.replace('-', "_")
                    })
                    .unwrap_or(false)
        }
    }
}

fn find_checkout(
    checkouts: &[Checkout],
    repo: &str,
    commit: &str,
    allow_unverified: bool,
) -> Result<SourceCheckout, String> {
    let mut unverified: Option<PathBuf> = None;
    let mut mismatch: Option<String> = None;
    let mut unverified_error: Option<String> = None;
    for checkout in checkouts {
        if !checkout_matches(checkout, repo, checkouts.len() == 1) {
            continue;
        }
        match &checkout.head {
            Some(head) if head.eq_ignore_ascii_case(commit) => {
                return Ok(SourceCheckout {
                    path: checkout.path.clone(),
                    verified: true,
                });
            }
            Some(head) => {
                if allow_unverified {
                    unverified.get_or_insert_with(|| checkout.path.clone());
                } else {
                    mismatch.get_or_insert_with(|| {
                        format!("commit-mismatch: {repo} checkout is at {head}, expected {commit}")
                    });
                }
            }
            None => {
                if allow_unverified {
                    unverified.get_or_insert_with(|| checkout.path.clone());
                } else {
                    unverified_error.get_or_insert_with(|| {
                        format!(
                            "commit-unverified: {} is not a git checkout; pass --allow-unverified-commit only for a snapshot pinned by other means",
                            normalise_root(&checkout.path)
                        )
                    });
                }
            }
        }
    }
    if let Some(path) = unverified {
        return Ok(SourceCheckout {
            path,
            verified: false,
        });
    }
    if let Some(reason) = mismatch {
        return Err(reason);
    }
    if let Some(reason) = unverified_error {
        return Err(reason);
    }
    Err(format!(
        "source-missing: no checkout of {repo}@{commit} under the corpus sources directory"
    ))
}

fn find_pin(
    checkouts: &[Checkout],
    pin: &CodebasePin,
    allow_unverified: bool,
) -> Result<SourceCheckout, String> {
    for checkout in checkouts {
        if !checkout_matches(checkout, &pin.repo, false) {
            continue;
        }
        match &checkout.head {
            Some(head) if head.eq_ignore_ascii_case(&pin.commit) => {
                return Ok(SourceCheckout {
                    path: checkout.path.clone(),
                    verified: true,
                });
            }
            Some(head) => {
                return Err(format!(
                    "pin-mismatch: {} is at {head}, expected {}",
                    pin.repo, pin.commit
                ));
            }
            None => {
                if allow_unverified {
                    return Ok(SourceCheckout {
                        path: checkout.path.clone(),
                        verified: false,
                    });
                }
                return Err(format!(
                    "pin-unverified: {} is not a git checkout",
                    pin.repo
                ));
            }
        }
    }
    Err(format!("pin-missing: {}@{}", pin.repo, pin.commit))
}

fn is_git_checkout(dir: &Path) -> bool {
    // `.git` is a directory in a normal clone and a file in a worktree; either
    // way its presence makes the directory itself the checkout. Without this
    // guard, `git -C` walks up to an enclosing repository and reports its HEAD.
    dir.join(".git").exists()
}

fn looks_like_snapshot(dir: &Path) -> bool {
    dir.join("contracts").is_dir()
        || dir.join("src").is_dir()
        || dir.join("foundry.toml").is_file()
        || dir.join("hardhat.config.js").is_file()
        || dir.join("hardhat.config.ts").is_file()
}

fn git_head(dir: &Path) -> Option<String> {
    if !is_git_checkout(dir) {
        return None;
    }
    let out = Command::new("git")
        .arg("-C")
        .arg(dir)
        .args(["rev-parse", "HEAD"])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let text = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if text.is_empty() {
        None
    } else {
        Some(text)
    }
}

fn git_remote(dir: &Path) -> Option<String> {
    if !is_git_checkout(dir) {
        return None;
    }
    let out = Command::new("git")
        .arg("-C")
        .arg(dir)
        .args(["remote", "get-url", "origin"])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let text = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if text.is_empty() {
        None
    } else {
        Some(text)
    }
}

fn owner_repo(url: &str) -> Option<String> {
    let url = url.trim().trim_end_matches(".git");
    for prefix in [
        "https://github.com/",
        "http://github.com/",
        "git@github.com:",
        "ssh://git@github.com/",
    ] {
        if let Some(rest) = url.strip_prefix(prefix) {
            return Some(rest.trim_end_matches('/').replace("//", "/"));
        }
    }
    None
}

fn enumerate_findings(root: &Path) -> Vec<(String, PathBuf)> {
    let mut out = Vec::new();
    let mut dirs: Vec<PathBuf> = match std::fs::read_dir(root) {
        Ok(entries) => entries
            .filter_map(|e| e.ok())
            .map(|e| e.path())
            .filter(|p| p.is_dir())
            .collect(),
        Err(_) => return out,
    };
    dirs.sort();
    for dir in dirs {
        let name = dir
            .file_name()
            .map(|n| n.to_string_lossy().to_string())
            .unwrap_or_default();
        let is_accepted = name.len() == 5
            && name.as_bytes()[3] == b'-'
            && (name.ends_with("-H") || name.ends_with("-M"))
            && name.as_bytes()[..3].iter().all(u8::is_ascii_digit);
        if is_accepted {
            if let Some(rep) = representative(&dir) {
                out.push((format!("acc:{name}"), rep));
            }
        } else if name == "invalid" {
            let mut files = markdown_files(&dir);
            files.sort();
            for file in files {
                let stem = file
                    .file_stem()
                    .map(|s| s.to_string_lossy().to_string())
                    .unwrap_or_default();
                out.push((format!("inv:{stem}"), file));
            }
            // Judged invalid groups live *inside* `invalid/`, as
            // `invalid-NNN/` with a `*-best.md` representative, exactly as
            // fetch.py enumerates them.
            let mut groups: Vec<PathBuf> = match std::fs::read_dir(&dir) {
                Ok(entries) => entries
                    .filter_map(|e| e.ok())
                    .map(|e| e.path())
                    .filter(|p| {
                        p.is_dir()
                            && p.file_name()
                                .map(|n| n.to_string_lossy().starts_with("invalid-"))
                                .unwrap_or(false)
                    })
                    .collect(),
                Err(_) => Vec::new(),
            };
            groups.sort();
            for group in groups {
                if let Some(rep) = representative(&group) {
                    let name = group
                        .file_name()
                        .map(|n| n.to_string_lossy().to_string())
                        .unwrap_or_default();
                    out.push((format!("inv:{name}"), rep));
                }
            }
        }
    }
    out
}

fn representative(dir: &Path) -> Option<PathBuf> {
    let mut files = markdown_files(dir);
    files.sort();
    files
        .iter()
        .find(|p| {
            p.file_name()
                .map(|n| n.to_string_lossy().ends_with("-best.md"))
                .unwrap_or(false)
        })
        .cloned()
        .or_else(|| files.into_iter().next())
}

fn markdown_files(dir: &Path) -> Vec<PathBuf> {
    match std::fs::read_dir(dir) {
        Ok(entries) => entries
            .filter_map(|e| e.ok())
            .map(|e| e.path())
            .filter(|p| p.is_file() && p.extension().and_then(|e| e.to_str()) == Some("md"))
            .collect(),
        Err(_) => Vec::new(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn bench_root() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/anchors-bench")
    }

    fn fixture() -> BenchReport {
        let root = bench_root();
        let options = BenchOptions {
            benchmark_root: root.join("benchmark"),
            cache_root: root.join("cache"),
            sources_root: root.join("sources"),
            allow_unverified_commit: true,
            corpora: vec!["tiny".to_string()],
        };
        bench(&options).expect("tiny corpus measures")
    }

    #[test]
    fn a_blocked_corpus_reports_its_denominator_but_no_rate() {
        let root = bench_root();
        let options = BenchOptions {
            benchmark_root: root.join("benchmark"),
            cache_root: root.join("cache"),
            sources_root: root.join("missing-sources"),
            allow_unverified_commit: true,
            corpora: vec!["tiny".to_string()],
        };
        let report = bench(&options).expect("blocked corpus still reports");
        let row = &report.corpora[0];
        assert_eq!(row.status, CorpusStatus::Blocked);
        assert_eq!(row.findings_total, 3);
        assert_eq!(row.findings_citing_code, 1);
        assert_eq!(row.findings_resolved, None);
        assert!(row.resolution_rate.is_none());
        assert!(report.pooled.is_none());
    }

    #[test]
    fn a_measured_corpus_reports_k_over_n() {
        let report = fixture();
        let row = &report.corpora[0];
        assert_eq!(row.status, CorpusStatus::Measured, "{row:#?}");
        assert_eq!(row.findings_total, 3);
        assert_eq!(row.findings_citing_code, 1);
        assert_eq!(row.findings_resolved, Some(1));
        let rate = row.resolution_rate.as_ref().expect("rate");
        assert_eq!((rate.resolved, rate.citing), (1, 1));
        assert_eq!(rate.point, 1.0);
        assert!(rate.wilson.is_none(), "n < 5 has no interval");
    }

    #[test]
    fn wilson_matches_the_known_value() {
        // 90 of 100 under the standard Wilson score interval: 82.56% - 94.48%.
        let [lo, hi] = wilson(90, 100).expect("n >= 5");
        assert!((lo - 0.8256).abs() < 0.001, "{lo}");
        assert!((hi - 0.9448).abs() < 0.001, "{hi}");
        assert!(wilson(1, 4).is_none());
    }

    #[test]
    fn owner_repo_parses_the_common_remote_forms() {
        for url in [
            "https://github.com/a/b.git",
            "git@github.com:a/b.git",
            "ssh://git@github.com/a/b",
        ] {
            assert_eq!(owner_repo(url).as_deref(), Some("a/b"), "{url}");
        }
    }

    #[test]
    fn the_report_is_deterministic() {
        let a = fixture();
        let b = fixture();
        assert_eq!(
            serde_json::to_vec(&a).expect("a"),
            serde_json::to_vec(&b).expect("b")
        );
    }
}
