use priorart::dossier::{import, load};
use priorart::model::Dossier;
use priorart::{check, ledger, matching, render};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::LazyLock;

const FINDING_FALLBACK: &str = "# Finding\n\nLoanBook.close lets any user close a loan.\n";

static DEMO: LazyLock<Dossier> = LazyLock::new(|| {
    serde_json::from_str(include_str!(
        "../../examples/dossier-demo/dossier-demo.dossier"
    ))
    .expect("the committed demo dossier parses")
});

struct Scratch(PathBuf);

impl Scratch {
    fn new() -> Self {
        static N: AtomicUsize = AtomicUsize::new(0);
        let n = N.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!("priorart-fuzz-{}-{n}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("create scratch dir");
        Scratch(dir)
    }

    fn write(&self, rel: &str, bytes: &[u8]) -> PathBuf {
        let path = self.0.join(rel);
        if let Some(parent) = path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let _ = std::fs::write(&path, bytes);
        path
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

pub fn markdown_import(data: &[u8]) {
    let s = Scratch::new();
    s.write("scope.md", data);
    s.write("audits/review.md", data);
    let _ = import::read_program_dir(&s.0, None);
}

pub fn pdf_scrape(data: &[u8]) {
    let _ = import::scrape_pdf_literals(data);
}

pub fn program_yaml(data: &[u8]) {
    let s = Scratch::new();
    s.write("scope.md", b"## In scope\n\n- src/LoanBook.sol\n");
    s.write("program.yaml", data);
    let _ = import::read_program_dir(&s.0, None);
}

pub fn known_issues_yaml(data: &[u8]) {
    let s = Scratch::new();
    s.write("scope.md", b"## In scope\n\n- src/LoanBook.sol\n");
    s.write("known-issues.yaml", data);
    let _ = import::read_program_dir(&s.0, None);
}

pub fn ledger_yaml(data: &[u8]) {
    let s = Scratch::new();
    let path = s.write("ledger.yaml", data);
    let _ = ledger::validate(&[path], true, false);
}

pub fn dossier_json(data: &[u8]) {
    let s = Scratch::new();
    let path = s.write("x.dossier", data);
    if let Ok(dossier) = load::load(&path) {
        let report = check::build(
            Path::new("finding.md"),
            FINDING_FALLBACK,
            "0",
            &path,
            &dossier,
            matching::DEFAULT_TOP_K,
        );
        let _ = render::json::pretty(&report);
        let _ = render::text::check(&report, &dossier, FINDING_FALLBACK);
    }
}

pub fn finding_profile(data: &[u8]) {
    let raw = String::from_utf8_lossy(data);
    let text = import::strip_bom(&raw).replace("\r\n", "\n");
    let _ = matching::Profile::from_text(&text).all_identifiers();
    let _ = matching::claimed_severity(&text);
    let _ = matching::mechanism_of(&text);
    let _ = priorart::gates::preconditions(&text).summary();
    let report = check::build(
        Path::new("finding.md"),
        &text,
        "0",
        Path::new("demo.dossier"),
        &DEMO,
        matching::DEFAULT_TOP_K,
    );
    let _ = render::text::check(&report, &DEMO, &text);
}

pub fn html_normalize(data: &[u8]) {
    let text = String::from_utf8_lossy(data);
    let _ = priorart::dossier::html::to_text(&text);
}

pub fn taxonomy(data: &[u8]) {
    let text = String::from_utf8_lossy(data);
    let _ = priorart::taxonomy::classify(&text);
}

pub fn candidates_json(data: &[u8]) {
    let s = Scratch::new();
    let path = s.write("corpus.json", data);
    let _ = priorart::candidates::load_corpus(&path);
}
