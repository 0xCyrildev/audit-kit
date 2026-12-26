use crate::dossier::{html, sha256};
use crate::matching::{collapse, evidence_quote, mechanism_of, Profile};
use crate::model::{Item, Payout, PriorAudit, Program, Source};
use crate::vocab;
use std::ffi::OsStr;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread;
use std::time::{Duration, Instant};

pub const MAX_INPUT_BYTES: u64 = 64 * 1024 * 1024;
pub const MAX_INPUT_FILES: usize = 1_000;
pub const MAX_TOTAL_BYTES: u64 = 512 * 1024 * 1024;
pub const MAX_WALK_DEPTH: usize = 16;
pub const MAX_WALK_ENTRIES: usize = 10_000;

pub const PDFTOTEXT_TIMEOUT: Duration = Duration::from_secs(60);
pub const PDFTOTEXT_MAX_OUTPUT: usize = 16 * 1024 * 1024;
const PDFTOTEXT_MAX_STDERR: usize = 4096;

#[derive(Debug, Clone, Copy)]
pub struct ImportOptions {
    pub use_pdftotext: bool,
}

impl Default for ImportOptions {
    fn default() -> Self {
        Self {
            use_pdftotext: true,
        }
    }
}

#[derive(Debug)]
pub struct Imported {
    pub program: Program,
    pub sources: Vec<Source>,
    pub items: Vec<Item>,
    pub notes: Vec<String>,
}

#[derive(Debug, Default, serde::Deserialize)]
struct ProgramFile {
    #[serde(default)]
    id: Option<String>,
    #[serde(default)]
    name: Option<String>,
    #[serde(default)]
    platform: Option<String>,
    #[serde(default)]
    url: Option<String>,
    #[serde(default)]
    scope_url: Option<String>,
    #[serde(default)]
    payout: Option<PayoutFile>,
    #[serde(default)]
    prior_audits: Vec<PriorAuditFile>,
}

#[derive(Debug, serde::Deserialize)]
struct PayoutFile {
    tier_shape: String,
    #[serde(default)]
    floor_status: Option<String>,
    #[serde(default)]
    floor_severity: Option<String>,
    #[serde(default)]
    source_url: Option<String>,
    #[serde(default)]
    retrieved: Option<String>,
    #[serde(default)]
    section: Option<String>,
    #[serde(default)]
    quote: Option<String>,
}

#[derive(Debug, serde::Deserialize)]
struct PriorAuditFile {
    #[serde(default)]
    firm: Option<String>,
    #[serde(default)]
    url: Option<String>,
    #[serde(default)]
    covers: Vec<String>,
    #[serde(default)]
    known_issues: Vec<String>,
}

pub fn read_program_dir(dir: &Path, program_override: Option<&str>) -> Result<Imported, String> {
    read_program_dir_with(dir, program_override, &ImportOptions::default())
}

pub fn read_program_dir_with(
    dir: &Path,
    program_override: Option<&str>,
    options: &ImportOptions,
) -> Result<Imported, String> {
    if !dir.is_dir() {
        return Err(format!(
            "{} is not a directory. Point priorart build at a folder of saved inputs; priorart init scaffolds one.",
            dir.display()
        ));
    }
    let mut notes = Vec::new();
    let program_file = read_program_file(dir, &mut notes)?;
    let program = program_of(dir, program_override, program_file.as_ref())?;

    // Order is fixed: program page, known issues, then audits by file name.
    // The dossier's item order and ids follow it, so two builds on the same
    // folder are byte-identical.
    let mut found: Vec<(PathBuf, &str)> = Vec::new();
    if let Some(path) = find_one(
        dir,
        &["scope.md", "scope.html", "scope.htm", "scope.txt"],
        &mut notes,
    )? {
        found.push((path, "program-page"));
    }
    // Pages saved by `priorart fetch` (or by hand) live in pages/ and are read
    // after the single classic scope file, in file-name order. A folder with
    // only scope.md is unchanged.
    for path in collect_saved_pages(dir, &mut notes)? {
        found.push((path, "program-page"));
    }
    if let Some(path) = find_one(
        dir,
        &[
            "known-issues.md",
            "known-issues.yaml",
            "known-issues.yml",
            "known-issues.txt",
        ],
        &mut notes,
    )? {
        found.push((path, "known-issues"));
    }
    let audits_dir = dir.join("audits");
    match fs::symlink_metadata(&audits_dir) {
        Ok(meta) if meta.file_type().is_dir() => {
            let mut walk = Walk::default();
            collect_files(&audits_dir, &mut walk, WalkLimits::DEFAULT)?;
            // The walk skips symlinks and non-regular files; name each one so
            // an audit cannot disappear from a dossier silently. Sorting keeps
            // the notes independent of filesystem order.
            walk.skipped.sort();
            for (path, kind) in &walk.skipped {
                let rel = path
                    .strip_prefix(dir)
                    .unwrap_or(path)
                    .to_string_lossy()
                    .replace('\\', "/");
                notes.push(format!(
                    "{rel} is {kind}; priorart reads regular files only and skipped it"
                ));
            }
            let mut files = walk.docs;
            // A README in audits/ is scaffolding, not a prior audit.
            files.retain(|p| {
                !p.file_name()
                    .is_some_and(|n| n.to_string_lossy().eq_ignore_ascii_case("README.md"))
            });
            files.sort();
            found.extend(files.into_iter().map(|p| (p, "audit")));
        }
        Ok(meta) => notes.push(format!(
            "audits is {}; priorart reads a regular directory and skipped it",
            file_kind(&meta.file_type())
        )),
        Err(_) => {}
    }

    if found.is_empty() {
        let skipped = if notes.is_empty() {
            String::new()
        } else {
            format!(" Skipped: {}.", notes.join("; "))
        };
        return Err(format!(
            "no inputs found in {}. Expected scope.md (or .html/.htm/.txt), known-issues.md/.yaml/.txt, or audits/*.md/.txt/.pdf. Run priorart init to scaffold the layout.{skipped}",
            dir.display()
        ));
    }
    check_input_limits(&found, MAX_INPUT_FILES, MAX_INPUT_BYTES, MAX_TOTAL_BYTES)?;
    let inputs: Vec<Input> = found
        .iter()
        .map(|(path, kind)| Input::new(path, kind, dir, options))
        .collect::<Result<_, _>>()?;

    let mut sources = Vec::new();
    let mut items = Vec::new();
    let mut program_payout = program.payout.clone();
    for input in &inputs {
        let source_id = format!("src-{:04}", sources.len() + 1);
        let Some(text) = input.text(&mut notes) else {
            continue;
        };
        if input.empty_html {
            notes.push(format!(
                "{} has no readable text. JavaScript-rendered content is not read, and images and non-href attributes are not read.",
                input.rel_path
            ));
        }
        sources.push(Source {
            id: source_id.clone(),
            kind: input.kind.clone(),
            title: Some(input.title.clone()),
            path: input.rel_path.clone(),
            sha256: input.sha256.clone(),
            pages: input.pages,
        });
        let extracted = match input.kind.as_str() {
            "program-page" => extract_program_page(&text, &source_id, &input.title),
            "known-issues" => extract_known_issues(&text, &source_id, &input.title, input.is_yaml),
            _ => extract_audit(&text, &source_id, &input.title),
        };
        // A reward-table quote is taken from the page itself when the payout
        // block names no quote, so the citation is always the page.
        if let Some(payout) = program_payout.as_mut() {
            if payout.quote.is_none() {
                for item in &extracted {
                    if item.kind == "payout-tier" {
                        let low = item.text.to_lowercase();
                        if payout
                            .floor_severity
                            .as_deref()
                            .is_some_and(|sev| low.contains(&sev.to_lowercase()))
                        {
                            payout.quote = Some(item.quote.clone());
                            payout.section = item.section.clone();
                            break;
                        }
                    }
                }
            }
        }
        items.extend(extracted);
    }
    for (n, item) in items.iter_mut().enumerate() {
        item.id = format!("item-{:04}", n + 1);
    }
    let mut program = program;
    program.payout = program_payout;
    let audit_count = sources.iter().filter(|s| s.kind == "audit").count();
    notes.push(format!(
        "{} source(s) indexed ({} audit(s)); {} item(s) extracted",
        sources.len(),
        audit_count,
        items.len()
    ));
    if items
        .iter()
        .all(|i| i.kind == "audit-finding" || i.kind == "audit-section")
    {
        notes.push(
            "no program page or known-issues items were found; the exclusion and payout gates have nothing to quote".into(),
        );
    }
    Ok(Imported {
        program,
        sources,
        items,
        notes,
    })
}

fn read_program_file(dir: &Path, notes: &mut Vec<String>) -> Result<Option<ProgramFile>, String> {
    let path = dir.join("program.yaml");
    let meta = match fs::symlink_metadata(&path) {
        Ok(meta) => meta,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(format!("cannot read {}: {e}", path.display())),
    };
    if !meta.file_type().is_file() {
        return Err(format!(
            "{} is {}; priorart reads program.yaml only as a regular file. Replace it with a regular file.",
            path.display(),
            file_kind(&meta.file_type())
        ));
    }
    check_file_size(&path, meta.len(), MAX_INPUT_BYTES)?;
    let text = read_regular_text(&path)?;
    let parsed: ProgramFile = serde_saphyr::from_str(&text).map_err(|e| {
        format!(
            "{}: not a program.yaml this build reads: {e}",
            path.display()
        )
    })?;
    if let Some(payout) = parsed.payout.as_ref() {
        if vocab::tier_shape(&payout.tier_shape).is_none() {
            return Err(format!(
                "{}: payout.tier_shape {:?} is not one of the five tier shapes ({}). Run priorart vocab list to see them.",
                path.display(),
                payout.tier_shape,
                vocab::tier_shape_ids().join(", ")
            ));
        }
        for key in [
            ("floor_status", payout.floor_status.as_deref()),
            ("floor_severity", payout.floor_severity.as_deref()),
        ] {
            if let Some(value) = key.1 {
                let ok = match key.0 {
                    "floor_status" => ["documented", "unstated", "conflicting"].contains(&value),
                    _ => ["critical", "high", "medium", "low"].contains(&value),
                };
                if !ok {
                    return Err(format!(
                        "{}: payout.{} {:?} is not a value the payout gate understands",
                        path.display(),
                        key.0,
                        value
                    ));
                }
            }
        }
        if payout.source_url.as_deref().unwrap_or("").trim().is_empty() {
            notes.push(
                "program.yaml has a payout block with no source_url: the payout gate will report the terms as uncited".into(),
            );
        }
    }
    Ok(Some(parsed))
}

fn program_of(
    dir: &Path,
    program_override: Option<&str>,
    file: Option<&ProgramFile>,
) -> Result<Program, String> {
    let from_file = file.and_then(|f| f.id.as_deref());
    let stem = dir
        .file_name()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| "program".into());
    let raw = program_override.or(from_file).unwrap_or(&stem);
    let id = slug(raw).ok_or_else(|| {
        format!(
            "program id {raw:?} is empty after slugification. Pass a --program id of letters, digits, dots, dashes or underscores."
        )
    })?;
    Ok(Program {
        id,
        name: file.and_then(|f| f.name.clone()),
        platform: file.and_then(|f| f.platform.clone()),
        url: file.and_then(|f| f.url.clone()),
        scope_url: file.and_then(|f| f.scope_url.clone()),
        payout: file.and_then(|f| f.payout.as_ref()).map(|p| Payout {
            tier_shape: p.tier_shape.clone(),
            floor_status: p.floor_status.clone(),
            floor_severity: p.floor_severity.clone(),
            source_url: p.source_url.clone(),
            retrieved: p.retrieved.clone(),
            section: p.section.clone(),
            quote: p.quote.clone(),
        }),
        prior_audits: file
            .map(|f| {
                f.prior_audits
                    .iter()
                    .map(|a| PriorAudit {
                        firm: a.firm.clone(),
                        url: a.url.clone(),
                        covers: a.covers.clone(),
                        known_issues: a.known_issues.clone(),
                    })
                    .collect()
            })
            .unwrap_or_default(),
    })
}

pub fn slug(raw: &str) -> Option<String> {
    let mut out = String::new();
    for c in raw.chars() {
        if c.is_ascii_alphanumeric() {
            out.push(c.to_ascii_lowercase());
        } else if matches!(c, '.' | '-' | '_') {
            out.push(c);
        } else if !out.ends_with('-') && !out.is_empty() {
            out.push('-');
        }
    }
    let trimmed = out.trim_matches('-').to_string();
    if trimmed.chars().any(|c| c.is_ascii_alphanumeric()) {
        Some(trimmed)
    } else {
        None
    }
}

fn find_one(
    dir: &Path,
    names: &[&str],
    notes: &mut Vec<String>,
) -> Result<Option<PathBuf>, String> {
    let mut found: Vec<PathBuf> = Vec::new();
    for name in names {
        let path = dir.join(name);
        match fs::symlink_metadata(&path) {
            Ok(meta) if meta.file_type().is_file() => found.push(path),
            // A symlink, FIFO or directory is not the file the user saved.
            // Name it instead of following or reading it.
            Ok(meta) => notes.push(format!(
                "{} is {}; priorart reads regular files only and skipped it",
                display_name(&path),
                file_kind(&meta.file_type())
            )),
            Err(_) => {}
        }
    }
    match found.len() {
        0 => Ok(None),
        1 => Ok(Some(found[0].clone())),
        _ => {
            notes.push(format!(
                "several program-page files match ({}); using {}",
                found
                    .iter()
                    .map(|p| display_name(p))
                    .collect::<Vec<_>>()
                    .join(", "),
                display_name(&found[0])
            ));
            Ok(Some(found[0].clone()))
        }
    }
}

fn collect_saved_pages(dir: &Path, notes: &mut Vec<String>) -> Result<Vec<PathBuf>, String> {
    let pages = dir.join("pages");
    let meta = match fs::symlink_metadata(&pages) {
        Ok(meta) => meta,
        Err(_) => return Ok(Vec::new()),
    };
    if !meta.file_type().is_dir() {
        notes.push(format!(
            "pages is {}; priorart reads a regular directory and skipped it",
            file_kind(&meta.file_type())
        ));
        return Ok(Vec::new());
    }
    let mut found = Vec::new();
    let rd = fs::read_dir(&pages).map_err(|e| format!("cannot read {}: {e}", pages.display()))?;
    for entry in rd.flatten() {
        let path = entry.path();
        let name = entry.file_name().to_string_lossy().to_string();
        if name.starts_with('.') {
            continue;
        }
        let Ok(meta) = fs::symlink_metadata(&path) else {
            continue;
        };
        if meta.file_type().is_symlink() {
            notes.push(format!(
                "{} is a symlink; priorart reads regular files only and skipped it",
                display_name(&path)
            ));
            continue;
        }
        if !meta.file_type().is_file() {
            continue;
        }
        let ext = path
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.to_ascii_lowercase());
        if matches!(
            ext.as_deref(),
            Some("html" | "htm" | "md" | "markdown" | "txt")
        ) {
            found.push(path);
        }
    }
    found.sort();
    Ok(found)
}

fn display_name(path: &Path) -> String {
    path.file_name()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| path.display().to_string())
}

#[derive(Default)]
struct Walk {
    docs: Vec<PathBuf>,
    skipped: Vec<(PathBuf, &'static str)>,
    entries: usize,
}

#[derive(Clone, Copy)]
struct WalkLimits {
    depth: usize,
    entries: usize,
}

impl WalkLimits {
    const DEFAULT: Self = Self {
        depth: MAX_WALK_DEPTH,
        entries: MAX_WALK_ENTRIES,
    };
}

fn collect_files(dir: &Path, walk: &mut Walk, limits: WalkLimits) -> Result<(), String> {
    collect_at_depth(dir, 0, walk, limits)
}

fn collect_at_depth(
    dir: &Path,
    depth: usize,
    walk: &mut Walk,
    limits: WalkLimits,
) -> Result<(), String> {
    if depth > limits.depth {
        return Err(format!(
            "{} is nested more than {} folders deep under audits/. priorart stops at that depth; flatten the folder.",
            dir.display(),
            limits.depth
        ));
    }
    let rd = fs::read_dir(dir).map_err(|e| format!("cannot read {}: {e}", dir.display()))?;
    for entry in rd.flatten() {
        walk.entries += 1;
        if walk.entries > limits.entries {
            return Err(format!(
                "audits/ holds more than {} entries. priorart stops there; move the rest out of the program folder.",
                limits.entries
            ));
        }
        let path = entry.path();
        let name = entry.file_name().to_string_lossy().to_string();
        let Ok(meta) = fs::symlink_metadata(&path) else {
            continue;
        };
        let ft = meta.file_type();
        if ft.is_symlink() {
            // Every symlink under audits/ is named, file or directory, hidden
            // or not. A symlinked subdirectory is a whole tree the user may
            // think was indexed, so it must not disappear silently.
            walk.skipped.push((path, "a symlink"));
            continue;
        }
        if name.starts_with('.') {
            // Hidden regular files and directories are scaffolding, not
            // audits; they stay skipped as before.
            continue;
        }
        if ft.is_dir() {
            collect_at_depth(&path, depth + 1, walk, limits)?;
        } else if is_doc(&path) {
            if ft.is_file() {
                walk.docs.push(path);
            } else {
                walk.skipped.push((path, file_kind(&ft)));
            }
        }
    }
    Ok(())
}

fn file_len(path: &Path) -> Result<u64, String> {
    Ok(require_regular_file(path)?.len())
}

fn file_kind(ft: &fs::FileType) -> &'static str {
    if ft.is_symlink() {
        "a symlink"
    } else if ft.is_dir() {
        "a directory"
    } else if ft.is_file() {
        "a regular file"
    } else {
        "a special file, not a regular file"
    }
}

pub fn require_regular_file(path: &Path) -> Result<fs::Metadata, String> {
    require_regular_file_from(path, "file")
}

pub fn require_regular_file_from(path: &Path, what: &str) -> Result<fs::Metadata, String> {
    let meta = fs::symlink_metadata(path)
        .map_err(|e| format!("cannot read {what} {}: {e}", path.display()))?;
    let ft = meta.file_type();
    if !ft.is_file() {
        return Err(format!(
            "cannot read {what} {}: it is {}; priorart reads regular files only (no symlinks, FIFOs or devices). Replace it with a regular file.",
            path.display(),
            file_kind(&ft)
        ));
    }
    Ok(meta)
}

pub fn read_regular_file(path: &Path) -> Result<Vec<u8>, String> {
    require_regular_file(path)?;
    fs::read(path).map_err(|e| format!("cannot read {}: {e}", path.display()))
}

fn check_input_limits(
    found: &[(PathBuf, &str)],
    max_files: usize,
    max_file_bytes: u64,
    max_total_bytes: u64,
) -> Result<(), String> {
    if found.len() > max_files {
        return Err(format!(
            "{} input documents found; priorart reads at most {max_files} per program folder. Move the rest out of the folder, or build them in smaller folders.",
            found.len()
        ));
    }
    let mut total = 0u64;
    for (path, _) in found {
        let len = file_len(path)?;
        check_file_size(path, len, max_file_bytes)?;
        total = total.saturating_add(len);
    }
    if total > max_total_bytes {
        return Err(format!(
            "the input documents total {}; priorart reads at most {} per program folder. Split the folder.",
            mib(total),
            mib(max_total_bytes)
        ));
    }
    Ok(())
}

fn check_file_size(path: &Path, len: u64, max: u64) -> Result<(), String> {
    if len > max {
        return Err(format!(
            "{} is {}; priorart reads each input up to {}. Convert or split it, then build again.",
            path.display(),
            mib(len),
            mib(max)
        ));
    }
    Ok(())
}

pub(crate) fn mib(bytes: u64) -> String {
    format!("{:.1} MiB", bytes as f64 / (1024.0 * 1024.0))
}
fn is_doc(path: &Path) -> bool {
    matches!(
        path.extension()
            .and_then(|e| e.to_str())
            .map(|e| e.to_ascii_lowercase())
            .as_deref(),
        Some("md" | "markdown" | "txt" | "pdf")
    )
}

struct Input {
    kind: String,
    rel_path: String,
    title: String,
    sha256: String,
    pages: usize,
    is_yaml: bool,
    text: Option<String>,
    warning: Option<String>,
    empty_html: bool,
}

impl Input {
    fn new(path: &Path, kind: &str, root: &Path, options: &ImportOptions) -> Result<Self, String> {
        // Re-check at read time: discovery and reading are two steps.
        let meta = require_regular_file(path)?;
        check_file_size(path, meta.len(), MAX_INPUT_BYTES)?;
        let bytes = fs::read(path).map_err(|e| format!("cannot read {}: {e}", path.display()))?;
        let rel = path
            .strip_prefix(root)
            .unwrap_or(path)
            .to_string_lossy()
            .replace('\\', "/");
        let title = path
            .file_name()
            .map(|s| s.to_string_lossy().into_owned())
            .unwrap_or_else(|| rel.clone());
        let is_yaml = matches!(
            path.extension()
                .and_then(|e| e.to_str())
                .map(|e| e.to_ascii_lowercase())
                .as_deref(),
            Some("yaml" | "yml")
        );
        let mut text = None;
        let mut pages = 1;
        let mut warning = None;
        let mut empty_html = false;
        if is_pdf(path) {
            match pdf_to_text_with(path, options.use_pdftotext) {
                Ok(t) => {
                    pages = 1 + t.matches('\u{0c}').count();
                    text = Some(t);
                }
                Err(e) => warning = Some(e),
            }
        } else {
            let raw = String::from_utf8_lossy(&bytes).to_string();
            let raw = strip_bom(&raw);
            let t = if html::is_html_path(path) {
                // A saved page is converted conservatively: headings, bullets,
                // tables and hrefs survive; markup and scripts do not. The
                // base is the final URL recorded by `priorart fetch`, when
                // this file is one of those pages.
                let base = fetch_base(root, &rel);
                html::to_text_with_base(&raw, base.as_deref())
            } else {
                raw.replace("\r\n", "\n").replace('\r', "\n")
            };
            pages = 1 + t.matches('\u{0c}').count();
            empty_html = html::is_html_path(path) && t.trim().is_empty();
            text = Some(t);
        }
        Ok(Self {
            kind: kind.into(),
            rel_path: rel,
            title,
            sha256: sha256::hex(&bytes),
            pages,
            is_yaml,
            text,
            warning,
            empty_html,
        })
    }

    fn text(&self, notes: &mut Vec<String>) -> Option<String> {
        match &self.text {
            Some(t) => Some(t.clone()),
            None => {
                if let Some(w) = &self.warning {
                    notes.push(format!("{w} - source skipped"));
                }
                None
            }
        }
    }
}

fn is_pdf(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("pdf"))
}

fn read_regular_text(path: &Path) -> Result<String, String> {
    let bytes = read_regular_file(path)?;
    Ok(strip_bom(&String::from_utf8_lossy(&bytes)).replace("\r\n", "\n"))
}

pub fn strip_bom(s: &str) -> String {
    s.strip_prefix('\u{feff}').unwrap_or(s).to_string()
}

pub fn pdf_to_text(path: &Path) -> Result<String, String> {
    pdf_to_text_with(path, true)
}

pub fn pdf_to_text_with(path: &Path, use_pdftotext: bool) -> Result<String, String> {
    // A PDF is read as a regular file like every other input: a symlink, FIFO
    // or device is refused by name before anything is opened.
    let bytes = read_regular_file(path)?;
    let scraped = scrape_pdf_literals(&bytes);
    let letters = scraped.chars().filter(|c| c.is_alphanumeric()).count();
    if letters > 40 {
        return Ok(scraped);
    }
    if !use_pdftotext {
        return Err(format!(
            "{}: no extractable text (the uncompressed scrape found nothing and pdftotext is disabled with --no-pdftotext). Convert it with a text tool and pass the .txt.",
            path.display()
        ));
    }
    let Some(program) = find_on_path(std::env::var_os("PATH").as_deref()) else {
        return Err(format!(
            "{}: no extractable text (the uncompressed scrape found nothing and pdftotext is not installed). Convert it with pdftotext -layout and pass the .txt.",
            path.display()
        ));
    };
    run_pdftotext(&program, path, PDFTOTEXT_TIMEOUT, PDFTOTEXT_MAX_OUTPUT)
        .map_err(|e| format!("{}: {e}", path.display()))
}

pub fn find_on_path(path_var: Option<&OsStr>) -> Option<PathBuf> {
    let names: &[&str] = if cfg!(windows) {
        &["pdftotext.exe", "pdftotext.bat", "pdftotext.cmd"]
    } else {
        &["pdftotext"]
    };
    for dir in std::env::split_paths(path_var?) {
        if !dir.is_absolute() {
            continue;
        }
        for name in names {
            let candidate = dir.join(name);
            if candidate.is_file() {
                return Some(candidate);
            }
        }
    }
    None
}

pub fn run_pdftotext(
    program: &Path,
    pdf: &Path,
    timeout: Duration,
    max_output: usize,
) -> Result<String, String> {
    let abs = std::path::absolute(pdf).map_err(|e| format!("cannot resolve the path: {e}"))?;
    let mut cmd = Command::new(program);
    cmd.arg("-layout")
        .arg("-q")
        .arg(&abs)
        .arg("-")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = spawn_with_retry(&mut cmd)
        .map_err(|e| format!("could not start {}: {e}", program.display()))?;
    let stdout = child.stdout.take().expect("stdout is piped");
    let stderr = child.stderr.take().expect("stderr is piped");

    let overflow = Arc::new(AtomicBool::new(false));
    let (out_tx, out_rx) = mpsc::channel();
    let flag = Arc::clone(&overflow);
    thread::spawn(move || {
        let _ = out_tx.send(read_capped(stdout, max_output, &flag));
    });
    let (err_tx, err_rx) = mpsc::channel();
    thread::spawn(move || {
        let _ = err_tx.send(read_head(stderr, PDFTOTEXT_MAX_STDERR));
    });

    let started = Instant::now();
    let status = loop {
        if overflow.load(Ordering::SeqCst) {
            let _ = child.kill();
            let _ = child.wait();
            return Err(format!(
                "pdftotext wrote more than {} MiB of text; killed",
                max_output / (1024 * 1024)
            ));
        }
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) => {}
            Err(e) => {
                let _ = child.kill();
                return Err(format!("could not wait for pdftotext: {e}"));
            }
        }
        if started.elapsed() >= timeout {
            let _ = child.kill();
            let _ = child.wait();
            return Err(format!(
                "pdftotext did not finish within {} s; killed",
                timeout.as_secs()
            ));
        }
        thread::sleep(Duration::from_millis(10));
    };

    // The child has exited. Its stdout is read to the end by the thread; a
    // pipe still held by a grandchild is reported, not waited on forever.
    let received = out_rx.recv_timeout(Duration::from_secs(5));
    if overflow.load(Ordering::SeqCst) {
        return Err(format!(
            "pdftotext wrote more than {} MiB of text",
            max_output / (1024 * 1024)
        ));
    }
    let bytes = match received {
        Ok(Ok(bytes)) => bytes,
        Ok(Err(e)) => return Err(format!("could not read pdftotext output: {e}")),
        Err(_) => return Err("pdftotext output did not end".into()),
    };
    if !status.success() {
        let err = err_rx
            .recv_timeout(Duration::from_secs(1))
            .unwrap_or_default();
        return Err(format!(
            "pdftotext failed ({})",
            String::from_utf8_lossy(&err).trim()
        ));
    }
    let text = String::from_utf8_lossy(&bytes).to_string();
    if text.trim().is_empty() {
        Err("pdftotext returned no text".into())
    } else {
        Ok(text)
    }
}

fn spawn_with_retry(cmd: &mut Command) -> std::io::Result<std::process::Child> {
    retry_while_busy(|| cmd.spawn())
}

fn retry_while_busy<T>(mut start: impl FnMut() -> std::io::Result<T>) -> std::io::Result<T> {
    let mut last = None;
    for _ in 0..10 {
        match start() {
            Ok(started) => return Ok(started),
            Err(e) if matches!(e.raw_os_error(), Some(26) | Some(32)) => {
                thread::sleep(Duration::from_millis(20));
                last = Some(e);
            }
            Err(e) => return Err(e),
        }
    }
    Err(last.expect("a retryable error was recorded"))
}

fn read_capped(mut pipe: impl Read, max: usize, overflow: &AtomicBool) -> Result<Vec<u8>, String> {
    let mut out = Vec::new();
    let mut chunk = [0u8; 8192];
    loop {
        match pipe.read(&mut chunk) {
            Ok(0) => return Ok(out),
            Ok(n) => {
                if out.len() + n > max {
                    overflow.store(true, Ordering::SeqCst);
                    return Err("output limit reached".into());
                }
                out.extend_from_slice(&chunk[..n]);
            }
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
            Err(e) => return Err(e.to_string()),
        }
    }
}

fn read_head(mut pipe: impl Read, max: usize) -> Vec<u8> {
    let mut kept = Vec::new();
    let mut chunk = [0u8; 1024];
    while let Ok(n) = pipe.read(&mut chunk) {
        if n == 0 {
            break;
        }
        let room = max.saturating_sub(kept.len()).min(n);
        kept.extend_from_slice(&chunk[..room]);
    }
    kept
}

pub fn scrape_pdf_literals(bytes: &[u8]) -> String {
    let mut out = String::new();
    let mut i = 0usize;
    while i < bytes.len() {
        if bytes[i] == b'(' {
            let mut j = i + 1;
            let mut buf: Vec<u8> = Vec::new();
            let mut escaped = false;
            let mut depth = 1i32;
            while j < bytes.len() {
                let c = bytes[j];
                if escaped {
                    match c {
                        b'n' => buf.push(b'\n'),
                        b'r' => buf.push(b'\r'),
                        b't' => buf.push(b'\t'),
                        b'b' => buf.push(0x08),
                        b'f' => buf.push(0x0c),
                        b'0'..=b'7' => {
                            // A PDF octal escape is up to three digits.
                            let mut value = (c - b'0') as u16;
                            let mut digits = 1;
                            while digits < 3 {
                                match bytes.get(j + 1) {
                                    Some(&next) if (b'0'..=b'7').contains(&next) => {
                                        value = value * 8 + (next - b'0') as u16;
                                        j += 1;
                                        digits += 1;
                                    }
                                    _ => break,
                                }
                            }
                            buf.push(value as u8);
                        }
                        other => buf.push(other),
                    }
                    escaped = false;
                    j += 1;
                    continue;
                }
                match c {
                    b'\\' => escaped = true,
                    b'(' => {
                        depth += 1;
                        buf.push(c);
                    }
                    b')' => {
                        depth -= 1;
                        if depth == 0 {
                            j += 1;
                            break;
                        }
                        buf.push(c);
                    }
                    _ => buf.push(c),
                }
                j += 1;
            }
            let after = skip_pdf_whitespace(bytes, j);
            if (starts_with_bytes(bytes, after, b"Tj")
                || bytes.get(after) == Some(&b'\'')
                || starts_with_bytes(bytes, after, b"TJ"))
                && buf.iter().any(|b| !b.is_ascii_whitespace())
            {
                let decoded = decode_pdf_string(&buf);
                let trimmed = decoded.trim();
                if !trimmed.is_empty() {
                    out.push_str(trimmed);
                    out.push('\n');
                }
            }
            i = j;
        } else {
            i += 1;
        }
    }
    out
}

fn skip_pdf_whitespace(bytes: &[u8], mut i: usize) -> usize {
    while bytes.get(i).is_some_and(|c| c.is_ascii_whitespace()) {
        i += 1;
    }
    i
}

fn starts_with_bytes(bytes: &[u8], at: usize, needle: &[u8]) -> bool {
    bytes.len() >= at + needle.len() && &bytes[at..at + needle.len()] == needle
}

fn decode_pdf_string(bytes: &[u8]) -> String {
    if let Some(rest) = bytes.strip_prefix(&[0xFE, 0xFF]) {
        return utf16_to_string(rest, u16::from_be_bytes);
    }
    if let Some(rest) = bytes.strip_prefix(&[0xFF, 0xFE]) {
        return utf16_to_string(rest, u16::from_le_bytes);
    }
    if let Ok(text) = std::str::from_utf8(bytes) {
        return text.to_string();
    }
    bytes.iter().map(|b| char::from(*b)).collect()
}

fn utf16_to_string(bytes: &[u8], decode: fn([u8; 2]) -> u16) -> String {
    let units: Vec<u16> = bytes
        .as_chunks::<2>()
        .0
        .iter()
        .map(|pair| decode(*pair))
        .collect();
    String::from_utf16_lossy(&units)
}

// ------------------------------------------------------------ extraction

struct Line {
    text: String,
    page: usize,
}

fn lines_with_pages(text: &str) -> Vec<Line> {
    let mut page = 1usize;
    let mut out = Vec::new();
    for raw in text.split('\n') {
        let mut line = raw.to_string();
        while let Some(at) = line.find('\u{0c}') {
            line.replace_range(at..at + 1, "");
            page += 1;
        }
        out.push(Line { text: line, page });
    }
    out
}

struct Section {
    heading: Option<String>,
    page: usize,
    lines: Vec<String>,
}

fn sections(lines: &[Line], max_level: usize) -> Vec<Section> {
    let mut out: Vec<Section> = Vec::new();
    let mut current = Section {
        heading: None,
        page: lines.first().map(|l| l.page).unwrap_or(1),
        lines: Vec::new(),
    };
    for line in lines {
        if let Some((level, heading)) = heading_of(&line.text) {
            if level <= max_level && (current.heading.is_some() || !current.lines.is_empty()) {
                out.push(current);
                current = Section {
                    heading: None,
                    page: line.page,
                    lines: Vec::new(),
                };
            }
            if current.heading.is_none() && level <= max_level {
                current.heading = Some(heading);
                current.page = line.page;
                continue;
            }
        }
        current.lines.push(line.text.clone());
    }
    if current.heading.is_some() || !current.lines.is_empty() {
        out.push(current);
    }
    out
}

fn heading_of(line: &str) -> Option<(usize, String)> {
    let t = line.trim_start();
    let hashes = t.chars().take_while(|c| *c == '#').count();
    if hashes == 0 || hashes > 6 {
        return None;
    }
    let rest = t[hashes..].trim();
    if rest.is_empty() {
        return None;
    }
    Some((hashes, rest.to_string()))
}

fn bullets(lines: &[String]) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    // A blank line closes the open bullet. An indented wrap has no blank line
    // between it and the bullet, so it still joins.
    let mut open = false;
    for line in lines {
        let t = line.trim();
        if t.is_empty() {
            open = false;
            continue;
        }
        let item = t
            .strip_prefix("- ")
            .or_else(|| t.strip_prefix("* "))
            .or_else(|| t.strip_prefix('\u{2022}'));
        if let Some(item) = item {
            let item = item.trim();
            if !item.is_empty() {
                out.push(item.to_string());
                open = true;
            }
        } else if open && !t.starts_with('#') {
            // A wrapped bullet's continuation line belongs to the bullet
            // above it; before this fix each line became an item of its own.
            let last = out.last_mut().expect("non-empty");
            last.push(' ');
            last.push_str(t);
        }
    }
    out
}

fn item(
    source_id: &str,
    kind: &str,
    title: Option<String>,
    section: Option<String>,
    page: usize,
    text: &str,
    clause_class: Option<String>,
) -> Item {
    // The heading is part of the claim: a prior item titled "M-03:
    // settle_rebate loses the rebate" names the symbol even when the body
    // does not repeat it.
    let mut profile_text = String::new();
    if let Some(section) = &section {
        profile_text.push_str(section);
        profile_text.push('\n');
    }
    profile_text.push_str(text);
    let profile = Profile::from_text(&profile_text);
    Item {
        id: String::new(),
        source_id: source_id.to_string(),
        kind: kind.to_string(),
        title,
        section,
        page,
        quote: evidence_quote(text),
        identifiers: profile.all_identifiers(),
        mechanism_class: mechanism_of(text).map(str::to_string),
        clause_class,
        text: text.trim().to_string(),
    }
}

fn is_reward_heading(h: &str) -> bool {
    let low = h.to_lowercase();
    [
        "reward",
        "payout",
        "severity",
        "bounty",
        "impacts in scope",
        "impact in scope",
    ]
    .iter()
    .any(|n| low.contains(n))
}

fn is_exclusion_heading(h: &str) -> bool {
    let low = h.to_lowercase();
    [
        "out of scope",
        "out-of-scope",
        "exclusion",
        "prohibited",
        "not eligible",
        "ineligible",
        "not in scope",
    ]
    .iter()
    .any(|n| low.contains(n))
}

fn is_scope_heading(h: &str) -> bool {
    let low = h.to_lowercase();
    (low.contains("scope") || low.contains("assets in scope") || low.contains("in-scope"))
        && !is_exclusion_heading(h)
}

fn is_known_heading(h: &str) -> bool {
    let low = h.to_lowercase();
    [
        "known issue",
        "previously known",
        "prior audit",
        "previous audit",
        "already known",
    ]
    .iter()
    .any(|n| low.contains(n))
}

fn is_issue_heading(h: &str) -> bool {
    let trimmed = h.trim().trim_start_matches('#').trim();
    let low = trimmed.to_lowercase();
    if low.starts_with("finding") || low.starts_with("issue ") {
        return true;
    }
    trimmed
        .split(|c: char| !c.is_ascii_alphanumeric() && c != '-')
        .any(|token| {
            let low = token.to_lowercase();
            let mut chars = low.chars();
            let Some(first) = chars.next() else {
                return false;
            };
            if !"chmliqs".contains(first) {
                return false;
            }
            if chars.next() != Some('-') {
                return false;
            }
            let rest: String = chars.collect();
            (1..=3).contains(&rest.len()) && rest.chars().all(|c| c.is_ascii_digit())
        })
}

fn fetch_base(root: &Path, rel: &str) -> Option<String> {
    let bytes = fs::read(root.join("fetch.json")).ok()?;
    let value: serde_json::Value = serde_json::from_slice(&bytes).ok()?;
    let pages = value.get("pages")?.as_array()?;
    for page in pages {
        if page.get("path").and_then(|p| p.as_str()) == Some(rel) {
            return page
                .get("final_url")
                .and_then(|u| u.as_str())
                .map(str::to_string);
        }
    }
    None
}

fn severity_only(line: &str) -> Option<&'static str> {
    let t = line.trim().trim_start_matches('#').trim();
    let t = t.trim_end_matches(':').trim();
    match t.to_ascii_lowercase().as_str() {
        "critical" => Some("Critical"),
        "high" => Some("High"),
        "medium" => Some("Medium"),
        "low" => Some("Low"),
        _ => None,
    }
}

fn is_markdown_section(line: &str) -> bool {
    let t = line.trim_start();
    let n = t.chars().take_while(|c| *c == '#').count();
    (1..=3).contains(&n) && t[n..].starts_with(|c: char| c.is_whitespace())
}

fn is_bullet_line(line: &str) -> bool {
    let t = line.trim_start();
    t.starts_with("- ") || t.starts_with("* ") || t.starts_with('\u{2022}')
}

fn strip_bullet_marker(line: &str) -> String {
    let t = line.trim();
    t.strip_prefix("- ")
        .or_else(|| t.strip_prefix("* "))
        .or_else(|| t.strip_prefix('\u{2022}'))
        .unwrap_or(t)
        .trim()
        .to_string()
}

fn is_reward_amount_line(line: &str) -> bool {
    let t = strip_bullet_marker(line).to_ascii_lowercase();
    let money = t.contains('$')
        || t.contains("usd")
        || t.contains("usdc")
        || t.contains("usdt")
        || t.contains("dai");
    if !money {
        return false;
    }
    t.contains("reward")
        || t.contains("max:")
        || t.contains("min:")
        || t.contains("flat:")
        || (t.contains("minimum") && t.contains("maximum"))
        || t.contains("up to")
}

fn attach_forward_severity(text: &str) -> String {
    let lines: Vec<&str> = text.split('\n').collect();
    let mut out: Vec<String> = Vec::new();
    let mut i = 0usize;
    while i < lines.len() {
        if let Some(sev) = severity_only(lines[i]) {
            i += 1;
            let mut rewards: Vec<String> = Vec::new();
            while i < lines.len()
                && severity_only(lines[i]).is_none()
                && !is_markdown_section(lines[i])
            {
                let line = lines[i];
                if is_reward_amount_line(line) {
                    rewards.push(strip_bullet_marker(line));
                } else {
                    if !rewards.is_empty() {
                        out.push(format!("- {sev}: {}", rewards.join("; ")));
                        rewards.clear();
                    }
                    if line.trim().is_empty()
                        || is_bullet_line(line)
                        || line.trim_start().starts_with('#')
                    {
                        out.push(line.to_string());
                    } else {
                        out.push(format!("###### {}", line.trim()));
                    }
                }
                i += 1;
            }
            if !rewards.is_empty() {
                out.push(format!("- {sev}: {}", rewards.join("; ")));
            }
            continue;
        }
        out.push(lines[i].to_string());
        i += 1;
    }
    out.join("\n")
}

fn has_severity_label(text: &str) -> bool {
    let spaced: String = text
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() {
                c.to_ascii_lowercase()
            } else {
                ' '
            }
        })
        .collect();
    let padded = format!(" {spaced} ");
    [" critical ", " high ", " medium ", " low "]
        .iter()
        .any(|w| padded.contains(w))
}

fn has_currency_amount(text: &str) -> bool {
    let lower = text.to_ascii_lowercase();
    let digits = lower.chars().any(|c| c.is_ascii_digit());
    if !digits {
        return false;
    }
    if lower.contains("up to") {
        return true;
    }
    lower.contains('$')
        || lower.contains("usd")
        || lower.contains("usdc")
        || lower.contains("usdt")
        || lower.contains("dai")
        || lower.contains(" eth")
}

fn is_payout_tier_line(text: &str) -> bool {
    has_severity_label(text) && has_currency_amount(text)
}

fn is_impact_line(text: &str) -> bool {
    if !has_severity_label(text) || has_currency_amount(text) {
        return false;
    }
    let spaced: String = text
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() {
                c.to_ascii_lowercase()
            } else {
                ' '
            }
        })
        .collect();
    let rest = [
        "critical", "high", "medium", "low", "severity", "title", "impact",
    ]
    .iter()
    .fold(spaced, |acc, word| acc.replace(word, " "));
    rest.chars().filter(|c| c.is_ascii_alphanumeric()).count() >= 3
}

fn program_bullet_kind(heading: &str, bullet: &str) -> Option<&'static str> {
    if is_payout_tier_line(bullet) {
        return Some("payout-tier");
    }
    if crate::fetch::url::contains_scope_target(bullet) {
        return Some("scope-path");
    }
    if is_impact_line(bullet) {
        return Some("impact");
    }
    if is_known_heading(heading) {
        return Some("known-issue");
    }
    if is_scope_heading(heading) && !is_reward_heading(heading) {
        return Some("scope-path");
    }
    None
}

fn extract_program_page(text: &str, source_id: &str, title: &str) -> Vec<Item> {
    // A severity word in its own block labels the reward lines that follow it,
    // not the line before it. Markdown that already puts the severity on the
    // reward bullet is left as written.
    let text = attach_forward_severity(text);
    let mut out = Vec::new();
    for section in sections(&lines_with_pages(&text), 3) {
        let heading = section.heading.clone();
        let h = heading.as_deref().unwrap_or("");
        if is_exclusion_heading(h) {
            for b in bullets(&section.lines) {
                let class = vocab::classify_clause(&b).map(str::to_string);
                out.push(item(
                    source_id,
                    "scope-clause",
                    Some(title.to_string()),
                    heading.clone(),
                    section.page,
                    &b,
                    class,
                ));
            }
        } else if is_reward_heading(h) || is_scope_heading(h) || is_known_heading(h) {
            for b in bullets(&section.lines) {
                let kind = program_bullet_kind(h, &b);
                let Some(kind) = kind else {
                    continue;
                };
                let class = if kind == "scope-clause" {
                    vocab::classify_clause(&b).map(str::to_string)
                } else {
                    None
                };
                out.push(item(
                    source_id,
                    kind,
                    Some(title.to_string()),
                    heading.clone(),
                    section.page,
                    &b,
                    class,
                ));
            }
        }
    }
    if out.is_empty() {
        // A page with no bullets is still evidence: index its sections so a
        // finding can match its text.
        for section in sections(&lines_with_pages(&text), 2) {
            let body = section.lines.join("\n");
            if body.trim().chars().count() < 40 {
                continue;
            }
            out.push(item(
                source_id,
                "page-section",
                Some(title.to_string()),
                section.heading.clone(),
                section.page,
                &body,
                None,
            ));
        }
    }
    out
}

fn extract_known_issues(text: &str, source_id: &str, title: &str, is_yaml: bool) -> Vec<Item> {
    if is_yaml {
        if let Some(items) = known_issues_yaml(text, source_id, title) {
            return items;
        }
    }
    let lines = lines_with_pages(text);
    let mut out = Vec::new();
    for section in sections(&lines, 3) {
        let body = section.lines.join("\n");
        let heading = section.heading.clone();
        let kind = "known-issue";
        let bullets_here = bullets(&section.lines);
        if bullets_here.is_empty() {
            if body.trim().chars().count() >= 20 {
                out.push(item(
                    source_id,
                    kind,
                    Some(title.to_string()),
                    heading,
                    section.page,
                    &body,
                    None,
                ));
            }
        } else {
            for b in bullets_here {
                out.push(item(
                    source_id,
                    kind,
                    Some(title.to_string()),
                    heading.clone(),
                    section.page,
                    &b,
                    None,
                ));
            }
        }
    }
    out
}

#[derive(Debug, serde::Deserialize)]
struct KnownIssueRow {
    #[serde(default)]
    id: Option<String>,
    #[serde(default)]
    summary: Option<String>,
    #[serde(default)]
    text: Option<String>,
}

#[derive(Debug, serde::Deserialize)]
struct KnownIssueFile {
    #[serde(default)]
    known_issues: Vec<KnownIssueRow>,
}

fn known_issues_yaml(text: &str, source_id: &str, title: &str) -> Option<Vec<Item>> {
    let rows: Vec<KnownIssueRow> =
        if let Ok(rows) = serde_saphyr::from_str::<Vec<KnownIssueRow>>(text) {
            rows
        } else {
            let file: KnownIssueFile = serde_saphyr::from_str(text).ok()?;
            file.known_issues
        };
    let mut out = Vec::new();
    for row in rows {
        let Some(body) = row.summary.or(row.text) else {
            continue;
        };
        if body.trim().is_empty() {
            continue;
        }
        let section = row.id.clone();
        out.push(item(
            source_id,
            "known-issue",
            Some(title.to_string()),
            section,
            1,
            &body,
            None,
        ));
    }
    Some(out)
}

fn extract_audit(text: &str, source_id: &str, title: &str) -> Vec<Item> {
    let lines = lines_with_pages(text);
    let issue_sections: Vec<Section> = sections(&lines, 4)
        .into_iter()
        .filter(|s| s.heading.as_deref().is_some_and(is_issue_heading))
        .collect();
    let chosen = if issue_sections.is_empty() {
        let h2: Vec<Section> = sections(&lines, 2)
            .into_iter()
            .filter(|s| s.heading.is_some())
            .collect();
        if h2.is_empty() {
            let body = text.trim();
            if body.chars().count() < 20 {
                return Vec::new();
            }
            return vec![item(
                source_id,
                "audit-section",
                Some(title.to_string()),
                None,
                1,
                body,
                None,
            )];
        }
        h2
    } else {
        issue_sections
    };
    let mut out = Vec::new();
    for section in chosen {
        let body = section.lines.join("\n");
        let heading = section.heading.clone();
        let kind = if heading.as_deref().is_some_and(is_issue_heading) {
            "audit-finding"
        } else {
            "audit-section"
        };
        if body.trim().chars().count() < 20 {
            continue;
        }
        out.push(item(
            source_id,
            kind,
            Some(title.to_string()),
            heading,
            section.page,
            &body,
            None,
        ));
    }
    out
}

pub fn excerpt(text: &str) -> String {
    collapse(text)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slug_is_stable_and_rejects_empty_input() {
        assert_eq!(slug("EXAMPLE LEND"), Some("example-lend".into()));
        assert_eq!(slug("  "), None);
        assert_eq!(slug("../.."), None);
        assert_eq!(slug("a.b_c-d"), Some("a.b_c-d".into()));
    }

    #[test]
    fn headings_and_pages_are_tracked() {
        let text = "# Rewards\n- Critical: $50,000\n\u{0c}# Second page\n- High: $10,000\n";
        let sections = sections(&lines_with_pages(text), 3);
        assert_eq!(sections.len(), 2);
        assert_eq!(sections[0].heading.as_deref(), Some("Rewards"));
        assert_eq!(sections[0].page, 1);
        assert_eq!(sections[1].page, 2, "form feed starts page 2");
    }

    #[test]
    fn audit_findings_are_split_on_issue_headings() {
        let text = "# Audit report\n## H-01 Rebate rounding\nThe settle_rebate helper rounds the rebate down twice.\n## M-02 Oracle\nThe oracle price can be stale.\n";
        let items = extract_audit(text, "src-0001", "audit.md");
        assert_eq!(items.len(), 2, "{items:?}");
        assert_eq!(items[0].section.as_deref(), Some("H-01 Rebate rounding"));
        assert_eq!(items[0].kind, "audit-finding");
    }

    #[test]
    fn out_of_scope_bullets_are_classified_from_the_taxonomy() {
        let text = "# Scope\n## In scope\n- src/Vault.sol\n## Out of scope\n- Attacks requiring access to privileged addresses\n";
        let items = extract_program_page(text, "src-0001", "scope.md");
        let clause = items
            .iter()
            .find(|i| i.kind == "scope-clause")
            .expect("a clause item");
        assert_eq!(clause.clause_class.as_deref(), Some("privileged_role"));
        assert!(items.iter().any(|i| i.kind == "scope-path"));
    }

    #[test]
    fn an_uncompressed_pdf_literal_is_scraped() {
        let pdf = b"BT (settle_rebate rounds the rebate down twice) Tj ET";
        let text = scrape_pdf_literals(pdf);
        assert!(text.contains("settle_rebate"), "{text}");
    }

    #[test]
    fn a_symlinked_pdf_is_refused_before_it_is_read() {
        let dir = scratch("symlink-pdf");
        let real = dir.join("real.pdf");
        fs::write(&real, b"%PDF-1.4\nBT (settle_rebate) Tj ET\n").unwrap();
        let link = dir.join("link.pdf");
        let made = {
            #[cfg(unix)]
            {
                std::os::unix::fs::symlink(&real, &link).is_ok()
            }
            #[cfg(windows)]
            {
                std::os::windows::fs::symlink_file(&real, &link).is_ok()
            }
        };
        if !made {
            eprintln!("SKIP: this account cannot create a file symlink");
            return;
        }
        let err = pdf_to_text_with(&link, false).expect_err("a symlink is not read");
        assert!(err.contains("symlink"), "{err}");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_utf16be_pdf_literal_is_decoded() {
        let mut pdf = b"BT (".to_vec();
        pdf.extend_from_slice(&[0xFE, 0xFF]);
        for unit in "settle_rebate rounds the rebate down twice".encode_utf16() {
            pdf.extend_from_slice(&unit.to_be_bytes());
        }
        pdf.extend_from_slice(b") Tj ET");
        let text = scrape_pdf_literals(&pdf);
        assert!(
            text.contains("settle_rebate rounds the rebate down twice"),
            "{text:?}"
        );
        assert!(!text.contains('\u{0}'), "NUL characters survived: {text:?}");
    }

    #[test]
    fn a_utf16le_pdf_literal_is_decoded() {
        let mut pdf = b"BT (".to_vec();
        pdf.extend_from_slice(&[0xFF, 0xFE]);
        for unit in "FeeLedger.distributeFees".encode_utf16() {
            pdf.extend_from_slice(&unit.to_le_bytes());
        }
        pdf.extend_from_slice(b") Tj ET");
        let text = scrape_pdf_literals(&pdf);
        assert!(text.contains("FeeLedger.distributeFees"), "{text:?}");
        assert!(!text.contains('\u{0}'), "NUL characters survived: {text:?}");
    }

    #[test]
    fn a_utf8_pdf_literal_is_not_read_as_latin1() {
        let mut pdf = b"BT (r".to_vec();
        pdf.extend_from_slice("é".as_bytes());
        pdf.extend_from_slice(b"serve) Tj ET");
        let text = scrape_pdf_literals(&pdf);
        assert!(text.contains("réserve"), "{text:?}");
        assert!(
            !text.contains('\u{00c3}'),
            "UTF-8 was read as Latin-1: {text:?}"
        );
    }

    #[test]
    fn pdf_octal_escapes_are_decoded() {
        let text = scrape_pdf_literals(b"BT (\\101\\102\\103) Tj ET");
        assert!(text.contains("ABC"), "{text:?}");
    }

    fn scratch(label: &str) -> PathBuf {
        static N: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
        let n = N.fetch_add(1, Ordering::SeqCst);
        let dir =
            std::env::temp_dir().join(format!("priorart-unit-{}-{label}-{n}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn fake_pdftotext(dir: &Path, body: &str) -> PathBuf {
        let script = dir.join(if cfg!(windows) {
            "pdftotext.sh"
        } else {
            "pdftotext"
        });
        let tmp = dir.join("script.tmp");
        fs::write(&tmp, format!("#!/bin/sh\n{body}\n")).unwrap();
        fs::rename(&tmp, &script).unwrap();
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&script, fs::Permissions::from_mode(0o755)).unwrap();
            script
        }
        #[cfg(windows)]
        {
            let bash = [
                "C:\\Program Files\\Git\\bin\\bash.exe",
                "C:\\Program Files\\Git\\usr\\bin\\bash.exe",
            ]
            .into_iter()
            .find(|p| Path::new(p).is_file())
            .unwrap_or("bash");
            let bat = dir.join("pdftotext.bat");
            fs::write(
                &bat,
                format!(
                    "@echo off\r\nset \"d=%~dp0\"\r\nset \"d=%d:\\=/%\"\r\n\"{bash}\" \"%d%pdftotext.sh\" %*\r\n"
                ),
            )
            .unwrap();
            bat
        }
    }

    #[test]
    fn pdftotext_is_looked_up_on_absolute_path_entries_only() {
        let dir = scratch("path");
        let name = if cfg!(windows) {
            "pdftotext.exe"
        } else {
            "pdftotext"
        };
        fs::write(dir.join(name), b"not run").unwrap();
        // A relative entry that holds a pdftotext is never used.
        let rel = PathBuf::from("target").join(format!("priorart-rel-{}", std::process::id()));
        fs::create_dir_all(&rel).unwrap();
        fs::write(rel.join(name), b"not run").unwrap();

        let path_var = std::env::join_paths([rel.as_path(), dir.as_path()]).unwrap();
        assert_eq!(
            find_on_path(Some(path_var.as_os_str())),
            Some(dir.join(name))
        );

        let only_relative = std::env::join_paths([rel.as_path()]).unwrap();
        assert_eq!(find_on_path(Some(only_relative.as_os_str())), None);
        assert_eq!(find_on_path(None), None);
        let _ = fs::remove_dir_all(&rel);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn the_pdf_path_reaches_pdftotext_absolute_and_never_as_an_option() {
        let dir = scratch("args");
        // Echo the arguments, one per line. The text is then non-empty, so the
        // call succeeds and the test can read what pdftotext was given.
        let program = fake_pdftotext(&dir, "printf '%s\\n' \"$@\"");
        let pdf = Path::new("-evil.pdf");
        let text = run_pdftotext(&program, pdf, Duration::from_secs(30), 1 << 20)
            .expect("the fake echoes its arguments");
        let lines: Vec<&str> = text.lines().collect();
        assert_eq!(&lines[..2], ["-layout", "-q"], "{text}");
        let given = Path::new(lines[2]);
        assert!(given.is_absolute(), "not absolute: {}", lines[2]);
        assert_eq!(given.file_name().unwrap(), "-evil.pdf");
        assert_eq!(lines[3], "-");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_pdftotext_that_runs_past_the_timeout_is_killed() {
        let dir = scratch("timeout");
        let program = fake_pdftotext(&dir, "exec sleep 30");
        let started = Instant::now();
        let err = run_pdftotext(
            &program,
            Path::new("a.pdf"),
            Duration::from_secs(1),
            1 << 20,
        )
        .expect_err("it must time out");
        assert!(err.contains("did not finish within 1 s"), "{err}");
        assert!(
            started.elapsed() < Duration::from_secs(20),
            "the timeout did not stop the wait: {:?}",
            started.elapsed()
        );
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_pdftotext_that_floods_stdout_is_killed_at_the_cap() {
        let dir = scratch("flood");
        let program = fake_pdftotext(&dir, "exec yes 0123456789abcdef");
        let err = run_pdftotext(
            &program,
            Path::new("a.pdf"),
            Duration::from_secs(60),
            1 << 20,
        )
        .expect_err("it must hit the output cap");
        assert!(err.contains("wrote more than 1 MiB"), "{err}");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_failing_pdftotext_reports_its_stderr() {
        let dir = scratch("fail");
        let program = fake_pdftotext(&dir, "echo broken-pdf >&2; exit 3");
        let err = run_pdftotext(
            &program,
            Path::new("a.pdf"),
            Duration::from_secs(30),
            1 << 20,
        )
        .expect_err("exit 3 is a failure");
        assert!(err.contains("pdftotext failed (broken-pdf)"), "{err}");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn input_size_is_checked_per_file_and_in_total() {
        let dir = scratch("sizes");
        let a = dir.join("a.md");
        let b = dir.join("b.md");
        fs::write(&a, [b'x'; 10]).unwrap();
        fs::write(&b, [b'y'; 10]).unwrap();
        let one = vec![(a.clone(), "audit")];
        let err = check_input_limits(&one, 10, 5, 100).expect_err("10 bytes over a 5-byte cap");
        assert!(err.contains("a.md") && err.contains("up to"), "{err}");
        let two = vec![(a, "audit"), (b, "audit")];
        let err = check_input_limits(&two, 10, 100, 15).expect_err("20 bytes over a 15-byte total");
        assert!(err.contains("total"), "{err}");
        let err =
            check_input_limits(&two, 1, 100, 100).expect_err("two documents over a count of one");
        assert!(err.contains("2 input documents"), "{err}");
        assert!(check_input_limits(&two, 2, 10, 20).is_ok());
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn the_audits_walk_stops_at_its_depth_and_entry_limits() {
        let dir = scratch("walk");
        let deep = dir.join("a").join("b").join("c");
        fs::create_dir_all(&deep).unwrap();
        fs::write(deep.join("x.md"), "x").unwrap();
        let mut walk = Walk::default();
        let limits = WalkLimits {
            depth: 2,
            entries: 100,
        };
        let err = collect_files(&dir, &mut walk, limits).expect_err("depth 3 is over a limit of 2");
        assert!(err.contains("nested more than 2"), "{err}");

        let flat = scratch("walk-flat");
        for i in 0..5 {
            fs::write(flat.join(format!("{i}.md")), "x").unwrap();
        }
        let mut walk = Walk::default();
        let limits = WalkLimits {
            depth: 16,
            entries: 3,
        };
        let err = collect_files(&flat, &mut walk, limits).expect_err("5 entries over a limit of 3");
        assert!(err.contains("more than 3 entries"), "{err}");
        let _ = fs::remove_dir_all(&dir);
        let _ = fs::remove_dir_all(&flat);
    }

    #[test]
    fn a_heading_identifier_is_part_of_the_item() {
        let it = item(
            "src",
            "audit-finding",
            None,
            Some("M-03 settle_rebate loses the rebate".to_string()),
            1,
            "The body names no symbol.",
            None,
        );
        assert!(
            it.identifiers.iter().any(|i| i.contains("settle_rebate")),
            "{:?}",
            it.identifiers
        );
    }

    #[test]
    fn a_severity_label_in_its_own_block_labels_the_following_reward() {
        // Synthetic replica of a nested-div reward grid plus a prose list
        // whose severity is a paragraph between the lists. The label must not
        // stick to the previous amount.
        let html = "<h2>Rewards by Threat Level</h2>\
<div><div>Critical</div><div><span>Max: <!-- -->$2,000,000</span><span>Min: <!-- -->$100,000</span></div><div>Primacy of Rules</div></div>\
<div><div>High</div><div><span>Max: $1,000,000</span><span>Min: $50,000</span></div></div>\
<h3>Rewards breakdown</h3>\
<p><strong>Critical</strong></p><ul><li>Reward: Minimum 100,000 USD, Maximum 2,000,000 USD</li>\
<li>Reward: Minimum 50,000 USD, Maximum 1,000,000 USD</li></ul>\
<p><strong>High</strong></p><ul><li>Reward: Minimum 10,000 USD, Maximum 250,000 USD</li></ul>";
        let items = extract_program_page(&html::to_text(html), "src-0001", "scope.html");
        let tiers: Vec<&str> = items
            .iter()
            .filter(|i| i.kind == "payout-tier")
            .map(|i| i.text.as_str())
            .collect();
        assert!(
            tiers.iter().any(|t| t.contains("Critical")
                && t.contains("2,000,000")
                && t.contains("100,000")),
            "{tiers:?}"
        );
        assert!(
            tiers
                .iter()
                .any(|t| t.starts_with("High") && t.contains("1,000,000") && t.contains("50,000")),
            "{tiers:?}"
        );
        assert!(
            tiers
                .iter()
                .any(|t| t.contains("High") && t.contains("10,000") && t.contains("250,000")),
            "{tiers:?}"
        );
        assert!(
            tiers
                .iter()
                .all(|t| !t.contains("USD High") && !t.contains("USD Medium")),
            "a severity was glued to the previous amount: {tiers:?}"
        );
    }

    #[test]
    fn an_impacts_table_is_not_a_payout_tier_and_an_empty_link_is_a_scope_path() {
        let html = "<h2>Assets in scope</h2><table><thead><tr><th>Target</th><th>Name</th></tr></thead>\
<tbody><tr><td><a href=\"https://github.com/acme/vault?utm_source=x\"></a></td><td></td></tr>\
<tr><td><a href=\"https://etherscan.io/address/0x1234567890abcdef1234567890abcdef12345678\"></a></td><td>Vault</td></tr></tbody></table>\
<h2>Impacts in scope</h2><table><tr><td>Critical</td><td><p>Direct theft</p><ul><li>Commenting</li><li>Voting</li></ul></td></tr>\
<tr><td>High</td><td>Email</td></tr></table>";
        let items = extract_program_page(&html::to_text(html), "src-0001", "scope.html");
        let paths: Vec<&str> = items
            .iter()
            .filter(|i| i.kind == "scope-path")
            .map(|i| i.text.as_str())
            .collect();
        assert!(
            paths
                .iter()
                .any(|t| t.contains("https://github.com/acme/vault") && !t.contains("utm_")),
            "{paths:?}"
        );
        assert!(
            paths
                .iter()
                .any(|t| t
                    .contains("etherscan.io/address/0x1234567890abcdef1234567890abcdef12345678")),
            "{paths:?}"
        );
        assert!(
            items.iter().all(|i| i.kind != "payout-tier"),
            "an impacts row became a payout tier: {:?}",
            items.iter().map(|i| (&i.kind, &i.text)).collect::<Vec<_>>()
        );
        let impacts: Vec<&str> = items
            .iter()
            .filter(|i| i.kind == "impact")
            .map(|i| i.text.as_str())
            .collect();
        assert!(
            impacts.iter().any(|t| t.contains("Critical")
                && t.contains("Commenting")
                && t.contains("Voting")),
            "{impacts:?}"
        );
        assert!(
            impacts
                .iter()
                .any(|t| t.contains("High") && t.contains("Email")),
            "{impacts:?}"
        );
        assert_eq!(
            impacts.len(),
            2,
            "inner list items must stay in the cell: {impacts:?}"
        );
    }

    #[test]
    fn a_wrapped_bullet_is_one_item_not_several() {
        let lines = vec![
            "- first line".to_string(),
            "  wrapped line".to_string(),
            "- second".to_string(),
        ];
        assert_eq!(
            bullets(&lines),
            vec!["first line wrapped line".to_string(), "second".to_string()]
        );
    }

    #[test]
    fn build_limits_are_the_documented_sizes() {
        assert_eq!(MAX_INPUT_BYTES, 67_108_864);
        assert_eq!(MAX_TOTAL_BYTES, 536_870_912);
    }

    #[test]
    fn an_audit_only_folder_says_the_gates_have_nothing_to_quote() {
        let dir = scratch("audit-only");
        fs::create_dir_all(dir.join("audits")).unwrap();
        fs::write(
            dir.join("audits/report.md"),
            "# Report\n\n## H-01 settle_rebate rounds down\n\nThe settle_rebate helper rounds down.\n",
        )
        .unwrap();
        let imported = read_program_dir(&dir, Some("unit")).expect("an audit-only folder builds");
        assert!(
            imported
                .notes
                .iter()
                .any(|n| n.contains("nothing to quote")),
            "{:?}",
            imported.notes
        );
        fs::write(
            dir.join("known-issues.md"),
            "- The settle_rebate rounding is known.\n",
        )
        .unwrap();
        let with_page = read_program_dir(&dir, Some("unit")).expect("builds");
        assert!(
            !with_page
                .notes
                .iter()
                .any(|n| n.contains("nothing to quote")),
            "{:?}",
            with_page.notes
        );
        let _ = fs::remove_dir_all(&dir);
    }

    // Unix only: on Windows, a path through a regular file reports NotFound.
    #[cfg(unix)]
    #[test]
    fn a_program_file_error_other_than_not_found_is_reported() {
        let dir = scratch("not-a-dir");
        fs::create_dir_all(&dir).unwrap();
        let file = dir.join("plain-file");
        fs::write(&file, "x").unwrap();
        let mut notes = Vec::new();
        // file/program.yaml fails with "not a directory", not "not found".
        assert!(read_program_file(&file, &mut notes).is_err());
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn slug_collapses_runs_of_separators() {
        assert_eq!(slug("a  b"), Some("a-b".into()));
        assert_eq!(slug(" a"), Some("a".into()));
    }

    #[test]
    fn small_helpers_answer_exactly() {
        assert_eq!(mib(1_048_576), "1.0 MiB");
        assert!(is_doc(Path::new("a.md")));
        assert!(!is_doc(Path::new("a.png")));
        assert!(starts_with_bytes(b"abc", 0, b"ab"));
        assert!(!starts_with_bytes(b"abc", 0, b"x"));
        assert!(!starts_with_bytes(b"ab", 1, b"bc"));
        assert_eq!(excerpt("a  b\nc"), "a b c");
    }

    #[test]
    fn heading_predicates() {
        assert!(is_scope_heading("Assets in scope"));
        assert!(!is_scope_heading("Out of scope"));
        assert!(!is_scope_heading("Rewards"));
        assert!(is_known_heading("Known issues"));
        assert!(!is_known_heading("Rewards"));
        assert!(is_issue_heading("## M-01 Fee rounding"));
        assert!(is_issue_heading("Finding 1"));
        assert!(is_issue_heading("Issue 3: stale price"));
        assert!(!is_issue_heading("Rewards"));
        assert!(!is_issue_heading("H-12a summary"));
        assert_eq!(severity_only("Medium"), Some("Medium"));
        assert_eq!(severity_only("### low:"), Some("Low"));
        assert_eq!(severity_only("Lowest"), None);
        assert!(is_markdown_section("## Title"));
        assert!(!is_markdown_section("#Title"));
        assert!(!is_markdown_section("#### Title"));
        assert!(!is_markdown_section("plain"));
    }

    #[test]
    fn bullet_lines() {
        assert!(is_bullet_line("- a"));
        assert!(is_bullet_line("  * a"));
        assert!(is_bullet_line("\u{2022} a"));
        assert!(!is_bullet_line("-a"));
        assert!(!is_bullet_line("text"));
    }

    #[test]
    fn reward_amount_lines_need_money_and_a_reward_word() {
        for yes in [
            "Reward: 500 DAI",
            "- Max: $5,000",
            "Min: $500",
            "Flat: $1,000",
            "Minimum $1,000, Maximum $5,000",
            "up to 10,000 USD",
        ] {
            assert!(is_reward_amount_line(yes), "{yes}");
        }
        for no in [
            "When a minimum of 2,000,000 USD of assets is at risk",
            "Reward: see the table",
            "Max: 5",
        ] {
            assert!(!is_reward_amount_line(no), "{no}");
        }
        assert!(has_currency_amount("500 dai"));
        assert!(has_currency_amount("about 2 eth"));
        assert!(has_currency_amount("up to 5"));
        assert!(!has_currency_amount("five dai"));
        assert!(!has_currency_amount("500 apples"));
    }

    #[test]
    fn fetch_base_reads_the_final_url_of_that_page_only() {
        let dir = scratch("fetch-base");
        fs::create_dir_all(&dir).unwrap();
        assert_eq!(fetch_base(&dir, "pages/001.html"), None);
        fs::write(
            dir.join("fetch.json"),
            r#"{"pages":[{"path":"pages/001.html","final_url":"https://a.test/x"},{"path":"pages/002.html","final_url":"https://a.test/y"}]}"#,
        )
        .unwrap();
        assert_eq!(
            fetch_base(&dir, "pages/002.html").as_deref(),
            Some("https://a.test/y")
        );
        assert_eq!(
            fetch_base(&dir, "pages/001.html").as_deref(),
            Some("https://a.test/x")
        );
        assert_eq!(fetch_base(&dir, "pages/003.html"), None);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn known_issues_yaml_reads_both_shapes_and_skips_empty_rows() {
        let list = known_issues_yaml(
            "- id: KI-1\n  summary: settle_rebate rounds down\n- id: KI-2\n  text: \"\"\n",
            "src-0001",
            "Known issues",
        )
        .unwrap();
        assert_eq!(list.len(), 1);
        assert_eq!(list[0].section.as_deref(), Some("KI-1"));
        assert_eq!(list[0].kind, "known-issue");
        let file = known_issues_yaml(
            "known_issues:\n  - text: claim_rebate double counts\n",
            "src-0001",
            "Known issues",
        )
        .unwrap();
        assert_eq!(file.len(), 1);
        assert!(known_issues_yaml(": : :", "src-0001", "Known issues").is_none());
    }

    #[test]
    fn only_a_busy_executable_is_retried() {
        let attempts = |code: i32, busy_for: usize| {
            let mut n = 0;
            let result = retry_while_busy(|| {
                n += 1;
                if n <= busy_for {
                    Err(std::io::Error::from_raw_os_error(code))
                } else {
                    Ok(())
                }
            });
            (n, result.is_ok())
        };
        assert_eq!(attempts(26, 2), (3, true), "ETXTBSY is retried");
        assert_eq!(attempts(32, 2), (3, true), "a sharing violation is retried");
        assert_eq!(attempts(2, 2), (1, false), "not found is returned at once");
        assert_eq!(attempts(26, 99), (10, false), "ten attempts at most");
    }

    #[test]
    fn saved_pages_are_the_documents_directly_under_pages() {
        let dir = scratch("saved-pages");
        let pages = dir.join("pages");
        fs::create_dir_all(pages.join("sub.html")).unwrap();
        for name in ["b.txt", "a.HTML", "fetch.json", ".hidden.md"] {
            fs::write(pages.join(name), "x").unwrap();
        }
        let mut notes = Vec::new();
        let found = collect_saved_pages(&dir, &mut notes).unwrap();
        let names: Vec<String> = found.iter().map(|p| display_name(p)).collect();
        assert_eq!(names, ["a.HTML", "b.txt"]);
        assert!(notes.is_empty(), "{notes:?}");

        let file = scratch("saved-pages-file");
        fs::write(file.join("pages"), "x").unwrap();
        assert!(collect_saved_pages(&file, &mut notes).unwrap().is_empty());
        assert!(notes[0].starts_with("pages is "), "{notes:?}");
        let _ = fs::remove_dir_all(&dir);
        let _ = fs::remove_dir_all(&file);
    }

    #[test]
    fn the_audits_walk_accepts_exactly_its_limits() {
        let dir = scratch("walk-exact");
        let deep = dir.join("a").join("b");
        fs::create_dir_all(&deep).unwrap();
        fs::write(deep.join("x.md"), "x").unwrap();
        // Two folders deep, three entries: a, b and x.md.
        let limits = WalkLimits {
            depth: 2,
            entries: 3,
        };
        let mut walk = Walk::default();
        collect_files(&dir, &mut walk, limits).expect("exactly at both limits");
        assert_eq!(walk.docs.len(), 1);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_pdf_needs_more_than_forty_letters_to_count_as_readable() {
        let dir = scratch("pdf-letters");
        let pdf = |letters: usize| {
            let path = dir.join(format!("{letters}.pdf"));
            fs::write(&path, format!("BT ({}) Tj ET", "a".repeat(letters))).unwrap();
            path
        };
        assert!(pdf_to_text_with(&pdf(40), false).is_err());
        let want = format!("{}\n", "a".repeat(41));
        assert_eq!(pdf_to_text_with(&pdf(41), false).unwrap(), want);
        assert_eq!(pdf_to_text(&pdf(41)).unwrap(), want);
        let _ = fs::remove_dir_all(&dir);
    }

    struct Scripted(std::collections::VecDeque<std::io::Result<Vec<u8>>>);

    impl Read for Scripted {
        fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
            let Some(next) = self.0.pop_front() else {
                return Ok(0);
            };
            let bytes = next?;
            buf[..bytes.len()].copy_from_slice(&bytes);
            Ok(bytes.len())
        }
    }

    #[test]
    fn read_capped_keeps_the_cap_and_only_rides_out_interruptions() {
        use std::io::{Error, ErrorKind};
        let read = |steps: Vec<std::io::Result<Vec<u8>>>, max| {
            let overflow = AtomicBool::new(false);
            let got = read_capped(Scripted(steps.into()), max, &overflow);
            (got, overflow.load(Ordering::SeqCst))
        };
        let five = || Ok(b"12345".to_vec());
        assert_eq!(
            read(vec![five(), five()], 10),
            (Ok(b"1234512345".to_vec()), false),
            "exactly the cap is kept"
        );
        let (got, overflow) = read(vec![five(), five()], 9);
        assert!(got.is_err() && overflow, "one byte over the cap");
        let interrupted = Err(Error::from(ErrorKind::Interrupted));
        assert_eq!(
            read(vec![interrupted, five()], 10),
            (Ok(b"12345".to_vec()), false)
        );
        let reset = Err(Error::from(ErrorKind::ConnectionReset));
        let (got, overflow) = read(vec![five(), reset], 10);
        assert!(got.is_err() && !overflow, "a read error is reported");
    }

    #[test]
    fn pdf_escapes_and_nested_parentheses() {
        // An octal escape is one to three digits, then ordinary text.
        assert_eq!(scrape_pdf_literals(b"(A\\7B) Tj"), "A\u{7}B\n");
        assert_eq!(scrape_pdf_literals(b"(\\53x) Tj"), "+x\n");
        assert_eq!(scrape_pdf_literals(b"(\\1013) Tj"), "A3\n");
        // Balanced parentheses are part of the literal.
        assert_eq!(scrape_pdf_literals(b"(a(b)c) Tj"), "a(b)c\n");
    }

    #[test]
    fn only_text_showing_operators_are_scraped() {
        assert_eq!(scrape_pdf_literals(b"(ab) Tj"), "ab\n");
        assert_eq!(scrape_pdf_literals(b"(ab) '"), "ab\n");
        assert_eq!(scrape_pdf_literals(b"(ab) TJ"), "ab\n");
        assert_eq!(scrape_pdf_literals(b"(ab) /Title"), "");
        assert_eq!(scrape_pdf_literals(b"(  ) Tj"), "");
    }

    #[test]
    fn headings_have_one_to_six_hashes_and_deep_ones_stay_in_the_body() {
        assert_eq!(heading_of("###### x"), Some((6, "x".into())));
        assert_eq!(heading_of("####### x"), None);
        let found = sections(&lines_with_pages("### Deep\nbody"), 2);
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].heading, None);
        assert_eq!(found[0].lines, ["### Deep", "body"]);
    }

    #[test]
    fn a_forward_severity_leaves_the_other_lines_as_they_are() {
        let page = "High\nReward: $5\n- a bullet\n\n#### Deep\nplain\nReward: $6";
        assert_eq!(
            attach_forward_severity(page),
            "- High: Reward: $5\n- a bullet\n\n#### Deep\n###### plain\n- High: Reward: $6"
        );
    }

    #[test]
    fn a_plain_line_under_a_reward_heading_is_not_a_scope_path() {
        assert_eq!(program_bullet_kind("Impacts in scope", "See below"), None);
        assert_eq!(
            program_bullet_kind("Assets in scope", "See below"),
            Some("scope-path")
        );
    }

    #[test]
    fn only_an_exclusion_carries_a_clause_class() {
        let bullet = "- Attacks requiring access to privileged addresses";
        let class = |heading: &str| {
            let items = extract_program_page(&format!("## {heading}\n{bullet}\n"), "s", "t");
            assert_eq!(items.len(), 1, "{items:?}");
            items[0].clause_class.clone()
        };
        assert_eq!(class("Out of scope").as_deref(), Some("privileged_role"));
        assert_eq!(class("In scope"), None);
    }

    #[test]
    fn short_sections_are_dropped_below_their_exact_length() {
        let body = |n: usize| "x".repeat(n);
        let page = |n| extract_program_page(&format!("# Notes\n{}\n", body(n)), "s", "t").len();
        assert_eq!((page(39), page(40)), (0, 1));
        let known = |n| extract_known_issues(&body(n), "s", "t", false).len();
        assert_eq!((known(19), known(20)), (0, 1));
        let plain_audit = |n| extract_audit(&body(n), "s", "t").len();
        assert_eq!((plain_audit(19), plain_audit(20)), (0, 1));
        let audit = |n| extract_audit(&format!("## Overview\n{}\n", body(n)), "s", "t").len();
        assert_eq!((audit(19), audit(20)), (0, 1));
    }
}
