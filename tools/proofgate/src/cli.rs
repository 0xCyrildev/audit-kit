use crate::bind;
use crate::changed;
use crate::cite;
use crate::claims;
use crate::config::{self, Config, Level};
use crate::declaration::{self, Declaration};
use crate::engine::{self, ChangedSince, LoadedDeclaration, Options};
use crate::finding::Severity;
use crate::project::{self, Project};
use crate::render::{self, text::TextOptions};
use crate::rules::{self, RULES};
use crate::solana;
use crate::verify_fix;
use clap::{Parser, Subcommand, ValueEnum};
use regex::Regex;
use std::collections::BTreeMap;
use std::io::{IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

#[derive(Parser, Debug)]
#[command(
    name = "realism-gate",
    version,
    about = "Checks Foundry and Solana PoC tests for what makes a passing PoC prove less than it claims.",
    long_about = "Checks Foundry (Solidity) and Solana (Rust and Anchor TypeScript) proof-of-concept tests for what \
                  makes a passing PoC prove less than it claims: privileged pranks and signers, \
                  state written with cheatcodes or set_account, assertions that cannot fail, \
                  measurements without a baseline, unpinned forks and live RPC reads.\n\n\
                  It reads the source; it never runs it and never touches the network.\n\n\
                  With `--report` it also reads the finding's claims and prints a claim table: what \
                  the PoC shows, what it does not, and what contradicts it."
)]
pub struct Cli {
    #[command(subcommand)]
    pub command: Command,
}

// Parsed once per process; boxing the large variant would buy nothing.
#[allow(clippy::large_enum_variant)]
#[derive(Subcommand, Debug)]
pub enum Command {
    #[command(about = "Check test files or directories (default: ./test, else ./tests, else .)")]
    Check(CheckArgs),
    #[command(about = "List the rules")]
    Rules {
        #[arg(long, value_enum, default_value_t = ListFormat::Text)]
        format: ListFormat,
    },
    #[command(about = "Explain one rule: why it exists, how to fix it, how it can be wrong")]
    Explain {
        #[arg(help = "A rule id (RG04) or slug (storage-write)")]
        rule: String,
        #[arg(help = "Print the Markdown page published under docs/rules/")]
        #[arg(long)]
        markdown: bool,
    },
    #[command(about = "Write a commented realism.yaml template to the current directory")]
    Init {
        #[arg(help = "Overwrite an existing realism.yaml")]
        #[arg(long)]
        force: bool,
    },
    #[command(
        about = "Run a PoC before and after a patch. The PoC must pass, then fail",
        long_about = "Run a PoC before and after a patch. The PoC must pass, then fail.\n\nOpt-in. `check` never executes a test and never calls this. Forge runs on this machine. Refuses a project with `ffi = true`, and refuses the host unless `--sandbox` or `--allow-host` is set. See docs/verify-fix.md."
    )]
    VerifyFix(VerifyArgs),
    #[command(
        about = "Run a PoC once in a container and report the cheatcodes that did the attacker's work",
        long_about = "Run a PoC once in a container and report the cheatcodes that did the attacker's work.\n\nOpt-in, and only in a container: it needs Docker or Podman and never runs forge on this machine. Foundry only, without a network, so a fork test cannot be traced. See docs/trace.md."
    )]
    Trace(TraceArgs),
    #[command(about = "Write a commented claims template from a finding's headings and citations")]
    InitClaims(InitClaimsArgs),
    #[command(
        about = "Development-only: write a mutant of one PoC for the recall harness",
        long_about = "Development-only: write a mutant of one PoC for the recall harness.\n\nNot part of the supported interface. It reads the tool's own model and edits one assertion, baseline read or fork, then proves the mutant parses and raises the target rule. See `src/mutate.rs`."
    )]
    #[command(hide = true)]
    Mutate(MutateArgs),
}

#[derive(clap::Args, Debug)]
pub struct MutateArgs {
    #[arg(help = "The PoC file to mutate")]
    pub file: PathBuf,
    #[arg(help = "The rule the mutant must raise (RG08, RG09, RG10 or RG11)")]
    #[arg(long)]
    pub rule: String,
    #[arg(
        help = "A directory to write the mutant files into. Default: print the JSON manifest (with the sources inlined) to stdout"
    )]
    #[arg(long, value_name = "DIR")]
    pub out: Option<PathBuf>,
    #[arg(
        help = "Development only: edit tests the rules do not read (setup for later tests, or no harness) too, and label each such mutant `gated: true` with the gate's reason. Reproduces the ungated recall table; under the default gate those tests are reported as `scope` refusals and never edited"
    )]
    #[arg(long)]
    pub no_gate: bool,
}

#[derive(clap::Args, Debug)]
pub struct InitClaimsArgs {
    #[arg(help = "The finding to read the headings and the cited names from")]
    pub finding: PathBuf,
    #[arg(help = "Where to write it. Default: claims.yaml next to the finding")]
    #[arg(long, value_name = "FILE")]
    pub out: Option<PathBuf>,
    #[arg(help = "Overwrite an existing file")]
    #[arg(long)]
    pub force: bool,
}

#[derive(clap::Args, Debug)]
pub struct VerifyArgs {
    #[arg(help = "The Foundry test file (`test/Poc.t.sol`)")]
    #[arg(long)]
    pub poc: PathBuf,
    #[arg(help = "A unified diff applied to a copy of the project before forge runs")]
    #[arg(long, conflicts_with = "patched", value_name = "FILE")]
    pub patch: Option<PathBuf>,
    #[arg(help = "A directory that already holds the patched sources (`poc-patched/`)")]
    #[arg(long, conflicts_with = "patch", value_name = "DIR")]
    pub patched: Option<PathBuf>,
    #[arg(help = "Passed to `forge test --match-test`")]
    #[arg(long, value_name = "REGEX")]
    pub match_test: Option<String>,
    #[arg(help = "The forge binary. Default: `forge` on PATH")]
    #[arg(long, default_value = "forge")]
    pub forge: PathBuf,
    #[arg(help = "The project to copy when `--patch` is used. Default: the current directory")]
    #[arg(long, value_name = "DIR")]
    pub root: Option<PathBuf>,
    #[arg(
        help = "Attest that this process is confined: a container, no ffi, network limited to a pinned RPC. Required on a host unless `--allow-host`"
    )]
    #[arg(long, conflicts_with = "allow_host")]
    pub sandbox: bool,
    #[arg(help = "Run forge on this host anyway. Still refused when foundry.toml enables ffi")]
    #[arg(long, conflicts_with = "sandbox")]
    pub allow_host: bool,
}

#[derive(clap::Args, Debug)]
pub struct TraceArgs {
    #[arg(help = "The Foundry test file (`test/Poc.t.sol`)")]
    #[arg(long, required_unless_present = "print_dockerfile")]
    pub poc: Option<PathBuf>,
    #[arg(help = "Passed to `forge test --match-test`")]
    #[arg(long, value_name = "REGEX")]
    pub match_test: Option<String>,
    #[arg(help = "The project. Default: the current directory")]
    #[arg(long, value_name = "DIR")]
    pub root: Option<PathBuf>,
    #[arg(
        help = "The container image. It must hold forge 1.5.1 and the compilers the project needs, and is never pulled"
    )]
    #[arg(long, default_value = verify_fix::container::DEFAULT_IMAGE)]
    pub image: String,
    #[arg(help = "The container engine: `docker`, or one with the same arguments")]
    #[arg(long, default_value = "docker")]
    pub engine: PathBuf,
    #[arg(long, value_enum, default_value_t = TraceFormat::Text)]
    pub format: TraceFormat,
    #[arg(help = "Print the Dockerfile of the default image and exit")]
    #[arg(long)]
    pub print_dockerfile: bool,
}

#[derive(clap::ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum TraceFormat {
    Text,
    Json,
}

#[derive(clap::Args, Debug)]
pub struct CheckArgs {
    #[arg(
        help = "The files or directories to check. Directories are searched for .sol and .rs files; lib/, node_modules/, out/, cache/, target/ and hidden directories are skipped"
    )]
    pub paths: Vec<PathBuf>,
    #[arg(
        help = "Read each path as a fragment pasted into an issue: a `.rs` file with no top-level test is wrapped as one `#[test]` body, a `.ts`/`.js` file as one `it()` body. `check --fragment poc.rs` checks the fragment. A file given explicitly with no top-level test is auto-detected"
    )]
    #[arg(long)]
    pub fragment: bool,
    #[arg(help = "The attacker-model declaration. Defaults to ./realism.yaml if present")]
    #[arg(long, value_name = "FILE")]
    pub declaration: Option<PathBuf>,
    #[arg(help = "Ignore ./realism.yaml even if it exists")]
    #[arg(long, conflicts_with = "declaration")]
    pub no_declaration: bool,
    #[arg(long, value_enum, default_value_t = Format::Text)]
    pub format: Format,
    #[arg(help = "Write the report to a file instead of standard output")]
    #[arg(long, short, value_name = "FILE")]
    pub output: Option<PathBuf>,
    #[arg(help = "Exit with status 1 if an active finding is at or above this level")]
    #[arg(long, value_enum, default_value_t = FailOn::Error)]
    pub fail_on: FailOn,
    #[arg(help = "Run only these rules (comma-separated ids or slugs)")]
    #[arg(long, value_delimiter = ',', value_name = "RULES")]
    pub rules: Vec<String>,
    #[arg(help = "Skip these rules (comma-separated ids or slugs)")]
    #[arg(long, value_delimiter = ',', value_name = "RULES")]
    pub skip: Vec<String>,
    #[arg(help = "Only check tests whose name matches this regular expression")]
    #[arg(long, value_name = "REGEX")]
    pub match_test: Option<String>,
    #[arg(
        help = "Only check test suites whose name matches this regular expression: a Solidity test contract, or a Rust file and module (`exploit`, `lib::tests`)"
    )]
    #[arg(long, value_name = "REGEX")]
    pub match_contract: Option<String>,
    #[arg(help = "Also print findings silenced by an allow comment")]
    #[arg(long)]
    pub show_suppressed: bool,
    #[arg(
        help = "Honor `realism-gate: allow` comments in the files under review. Off by default: the repo under review cannot silence the gate. For the author of a PoC, not for an agent gating that PoC"
    )]
    #[arg(long)]
    pub trust_inline_allows: bool,
    #[arg(
        help = "Protocol checkout. With `--target-commit`, RG20 checks that contracts, functions and import paths the PoC cites exist at that commit"
    )]
    #[arg(long, value_name = "DIR", requires = "target_commit")]
    pub target: Option<PathBuf>,
    #[arg(help = "Git commit of `--target` to read. The working tree is not trusted")]
    #[arg(long, value_name = "REV", requires = "target")]
    pub target_commit: Option<String>,
    #[arg(
        help = "Print the entry-point authority model for DIR and exit. Debug output: a deterministic JSON document. No rule runs, and no test is read"
    )]
    #[arg(long, value_name = "DIR")]
    pub dump_program: Option<PathBuf>,
    #[arg(
        help = "The protocol checkout the exploit model reads entry-point authorities from (the RG-A1 program model). Without it, RG02 and RG03 read the test's own grant data and never guess"
    )]
    #[arg(long, value_name = "DIR")]
    pub model_target: Option<PathBuf>,
    #[arg(
        help = "Write the exploit model of every checked Solana test to FILE as deterministic JSON (actors, steps, mutations, assertions, phases) and exit. Debug output: no rule runs"
    )]
    #[arg(long, value_name = "FILE")]
    pub dump_model: Option<PathBuf>,
    #[arg(help = "The configuration file. Defaults to ./realism-gate.toml if present")]
    #[arg(long, value_name = "FILE")]
    pub config: Option<PathBuf>,
    #[arg(help = "Ignore ./realism-gate.toml even if it exists")]
    #[arg(long, conflicts_with = "config")]
    pub no_config: bool,
    #[arg(help = "Set a rule's severity: RULE=error|warn|note|off. Overrides the config")]
    #[arg(long, value_delimiter = ',', value_name = "RULE=LEVEL")]
    pub severity: Vec<String>,
    #[arg(
        help = "Do not check tests in, or report findings in, paths matching this glob. Adds to the config's `exclude`"
    )]
    #[arg(long, value_name = "GLOB")]
    pub exclude: Vec<String>,
    #[arg(
        help = "Only report findings in files changed since this git revision (committed, staged, unstaged or untracked). Everything is still read"
    )]
    #[arg(long, value_name = "REF")]
    pub changed_since: Option<String>,
    #[arg(
        help = "The finding to read claims from. Prints the claim table after the findings: CLAIM / EVIDENCE / STATUS"
    )]
    #[arg(long, value_name = "FILE")]
    pub report: Option<PathBuf>,
    #[arg(
        help = "A claims.yaml (schema realism-gate.claims/v1). Default: claims.yaml next to --report, then a front-matter block in it, then heuristics, which are labelled inferred"
    )]
    #[arg(long, value_name = "FILE")]
    pub claims: Option<PathBuf>,
    #[arg(help = "Write the evidence card (Markdown) to this file")]
    #[arg(long, value_name = "FILE")]
    pub card: Option<PathBuf>,
    #[arg(help = "Write the evidence card (JSON) to this file")]
    #[arg(long, value_name = "FILE")]
    pub card_json: Option<PathBuf>,
    #[arg(
        help = "Do not exit non-zero for a CONTRADICTED claim or an inferred binding. The table still prints, and the JSON still says what it says"
    )]
    #[arg(long)]
    pub no_fail_on_claims: bool,
    #[arg(long, value_enum, default_value_t = ColorChoice::Auto)]
    pub color: ColorChoice,
}

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Format {
    Text,
    Json,
    Sarif,
    #[value(help = "For a CI job summary or a pull-request comment")]
    Markdown,
}

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum ListFormat {
    Text,
    Json,
}

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum FailOn {
    Error,
    Warn,
    Note,
    Never,
}

impl FailOn {
    fn level(self) -> Option<Severity> {
        match self {
            FailOn::Error => Some(Severity::Error),
            FailOn::Warn => Some(Severity::Warn),
            FailOn::Note => Some(Severity::Note),
            FailOn::Never => None,
        }
    }
}

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum ColorChoice {
    Auto,
    Always,
    Never,
}

pub fn main() -> ExitCode {
    let cli = Cli::parse();
    match run(cli) {
        Ok(code) => code,
        Err(message) => {
            eprintln!("realism-gate: {message}");
            ExitCode::from(2)
        }
    }
}

pub fn run(cli: Cli) -> Result<ExitCode, String> {
    match cli.command {
        Command::Check(args) => check(args),
        Command::Rules { format } => {
            print!("{}", list_rules(format));
            Ok(ExitCode::SUCCESS)
        }
        Command::Explain { rule, markdown } => {
            let r = rules::rule(&rule)
                .ok_or_else(|| format!("unknown rule `{rule}`; `realism-gate rules` lists them"))?;
            if markdown {
                print!("{}", rules::catalog::markdown(r));
            } else {
                print!("{}", explain_text(r));
            }
            Ok(ExitCode::SUCCESS)
        }
        Command::VerifyFix(args) => verify_fix_cmd(args),
        Command::Trace(args) => trace_cmd(args),
        Command::InitClaims(args) => init_claims_cmd(args),
        Command::Mutate(args) => mutate_cmd(args),
        Command::Init { force } => {
            let path = Path::new(declaration::FILE_NAME);
            if path.exists() && !force {
                return Err(format!(
                    "{} already exists; pass --force to overwrite it",
                    declaration::FILE_NAME
                ));
            }
            std::fs::write(path, declaration::TEMPLATE)
                .map_err(|e| format!("{}: {e}", declaration::FILE_NAME))?;
            println!("wrote {}", declaration::FILE_NAME);
            Ok(ExitCode::SUCCESS)
        }
    }
}

fn verify_fix_cmd(args: VerifyArgs) -> Result<ExitCode, String> {
    let root = match args.root {
        Some(p) => p,
        None => std::env::current_dir().map_err(|e| format!("current directory: {e}"))?,
    };
    let host = if args.sandbox || sandbox_attested() {
        Some(verify_fix::HostPolicy::Sandbox)
    } else if args.allow_host {
        eprintln!(
            "realism-gate: --allow-host runs an untrusted forge project on this machine. \
             ffi stays off. Prefer a container; see docs/verify-fix.md."
        );
        Some(verify_fix::HostPolicy::AllowHost)
    } else {
        // The library refuses a request without a policy, with the message
        // docs/verify-fix.md quotes. Passing `None` keeps that decision in
        // one place for every caller.
        None
    };
    match verify_fix::verify(&verify_fix::Request {
        poc: args.poc,
        patch: args.patch,
        patched_dir: args.patched,
        match_test: args.match_test,
        forge: args.forge,
        root,
        host,
    }) {
        Ok(verify_fix::Outcome::FixHolds { detail }) => {
            println!("verify-fix: PASS  the PoC passed before the patch and failed after it");
            if !detail.trim().is_empty() {
                println!("{detail}");
            }
            Ok(ExitCode::SUCCESS)
        }
        Ok(verify_fix::Outcome::FixDoesNotHold { detail }) => {
            println!("verify-fix: FAIL  the PoC still passed after the patch");
            if !detail.trim().is_empty() {
                println!("{detail}");
            }
            Ok(ExitCode::from(1))
        }
        Ok(verify_fix::Outcome::BugDoesNotReproduce { detail }) => {
            println!(
                "verify-fix: FAIL  the PoC did not pass before the patch, so this does not show a fix"
            );
            if !detail.trim().is_empty() {
                println!("{detail}");
            }
            Ok(ExitCode::from(1))
        }
        Err(e) => Err(e.0),
    }
}

fn trace_cmd(args: TraceArgs) -> Result<ExitCode, String> {
    use verify_fix::container::{DOCKERFILE, TraceRequest, trace};
    use verify_fix::trace::Verdict;
    if args.print_dockerfile {
        print!("{DOCKERFILE}");
        return Ok(ExitCode::SUCCESS);
    }
    let root = match args.root {
        Some(p) => p,
        None => std::env::current_dir().map_err(|e| format!("current directory: {e}"))?,
    };
    let run = trace(&TraceRequest {
        poc: args.poc.ok_or("--poc is required")?,
        match_test: args.match_test,
        root,
        engine: args.engine,
        image: args.image,
    })
    .map_err(|e| e.0)?;
    match args.format {
        TraceFormat::Text => print!("{}", trace_text(&run)),
        TraceFormat::Json => {
            let json = serde_json::json!({
                "verdict": run.report.verdict,
                "tests": run.report.tests,
                "optimizer_turned_on": run.optimizer_turned_on,
                "ignored_settings": run.ignored_settings,
            });
            println!(
                "{}",
                serde_json::to_string_pretty(&json).map_err(|e| e.to_string())?
            );
        }
    }
    Ok(match run.report.verdict {
        Verdict::NothingFound => ExitCode::SUCCESS,
        Verdict::Found => ExitCode::from(1),
        Verdict::Incomplete => ExitCode::from(2),
    })
}

fn trace_text(run: &verify_fix::container::TraceRun) -> String {
    use std::fmt::Write as _;
    use verify_fix::trace::Verdict;
    let mut out = String::from(match run.report.verdict {
        Verdict::Found => "trace: FOUND  a cheatcode did the attacker's work\n",
        Verdict::Incomplete => {
            "trace: INCOMPLETE  nothing was found, but not everything could be judged\n"
        }
        Verdict::NothingFound => {
            "trace: NOTHING FOUND  in what these tests ran; this is not proof of a fair PoC\n"
        }
    });
    match run.report.tests.iter().map(|t| t.privileged.len()).sum() {
        0 => {}
        1 => out.push_str(
            "1 step ran as an owner, a role or a contract: check that it would happen without the attacker\n",
        ),
        steps @ 2.. => {
            let _ = writeln!(
                out,
                "{steps} steps ran as an owner, a role or a contract: check that they would happen without the attacker"
            );
        }
    }
    for t in &run.report.tests {
        let _ = writeln!(out, "\n{} {}", t.suite, t.test);
        if let Some(why) = &t.not_checked {
            let _ = writeln!(out, "  not checked: {why}");
        }
        for f in &t.findings {
            let _ = writeln!(out, "  {} in {}: {}", f.rule, f.phase, f.message);
            let _ = writeln!(out, "    raw: {}", f.raw);
        }
        for p in &t.privileged {
            let _ = writeln!(out, "  as a privileged account ({}): {}", p.rule, p.message);
            let _ = writeln!(out, "    raw: {}", p.raw);
        }
        for u in &t.unjudged {
            let _ = writeln!(out, "  to judge: {u}");
        }
        for n in &t.notes {
            let _ = writeln!(out, "  seen: {n}");
        }
    }
    if run.optimizer_turned_on {
        out.push_str(
            "\nthe optimizer was turned on: the project does not set it and does not compile without it (stack too deep)\n",
        );
    }
    if !run.ignored_settings.is_empty() {
        let _ = writeln!(
            out,
            "\nfoundry.toml settings that were not used: {}",
            run.ignored_settings.join(", ")
        );
    }
    out
}

fn init_claims_cmd(args: InitClaimsArgs) -> Result<ExitCode, String> {
    let text = project::read_input(&args.finding).map_err(|e| e.to_string())?;
    let out = match &args.out {
        Some(p) => p.clone(),
        None => args
            .finding
            .parent()
            .unwrap_or_else(|| Path::new("."))
            .join(claims::FILE_NAME),
    };
    if out.exists() && !args.force {
        return Err(format!(
            "{} already exists; pass --force to overwrite it",
            out.display()
        ));
    }
    let source = args
        .finding
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_else(|| args.finding.display().to_string());
    std::fs::write(&out, claims::init::template(&text, &source))
        .map_err(|e| format!("{}: {e}", out.display()))?;
    println!("wrote {}", out.display());
    Ok(ExitCode::SUCCESS)
}

fn rerun_command(args: &CheckArgs, paths: &[PathBuf]) -> String {
    fn quote(s: &str) -> String {
        if s.chars()
            .all(|c| c.is_ascii_alphanumeric() || "/._-:,=".contains(c))
        {
            s.to_string()
        } else {
            format!("'{}'", s.replace('\'', "'\\''"))
        }
    }
    let mut parts = vec!["realism-gate".to_string(), "check".to_string()];
    for p in paths {
        parts.push(quote(&p.display().to_string()));
    }
    if let Some(p) = &args.report {
        parts.push("--report".to_string());
        parts.push(quote(&p.display().to_string()));
    }
    // --claims is repeated only when it was given: with --report alone the
    // sibling claims.yaml is discovered, and naming the report as the claims
    // file would make the card's own command fail.
    if let Some(p) = &args.claims {
        parts.push("--claims".to_string());
        parts.push(quote(&p.display().to_string()));
    }
    if let Some(t) = &args.target {
        parts.push("--target".to_string());
        parts.push(quote(&t.display().to_string()));
    }
    if let Some(c) = &args.target_commit {
        parts.push("--target-commit".to_string());
        parts.push(quote(c));
    }
    if args.no_fail_on_claims {
        parts.push("--no-fail-on-claims".to_string());
    }
    if args.fragment {
        parts.push("--fragment".to_string());
    }
    parts.join(" ")
}

fn sandbox_attested() -> bool {
    std::env::var("REALISM_GATE_SANDBOX").ok().as_deref() == Some("1")
        || Path::new("/.dockerenv").is_file()
        || Path::new("/run/.containerenv").is_file()
}

fn resolve_rules(names: &[String]) -> Result<std::collections::BTreeSet<String>, String> {
    names
        .iter()
        .filter(|n| !n.trim().is_empty())
        .map(|n| {
            rules::rule(n)
                .map(|r| r.id.to_string())
                .ok_or_else(|| format!("unknown rule `{n}`; `realism-gate rules` lists them"))
        })
        .collect()
}

fn compile(re: &Option<String>, flag: &str) -> Result<Option<Regex>, String> {
    re.as_deref()
        .map(|r| Regex::new(r).map_err(|e| format!("{flag}: {e}")))
        .transpose()
}

fn load_project(
    files: &[PathBuf],
    cwd: &Path,
    force: bool,
    paths: &[PathBuf],
) -> Result<(Project, bool), String> {
    let explicit: Vec<PathBuf> = paths
        .iter()
        .filter(|p| p.is_file())
        .filter_map(|p| p.canonicalize().ok())
        .collect();
    let mut units = Vec::new();
    let mut fragment = false;
    for f in files {
        let src = project::read_input(f).map_err(|e| e.to_string())?;
        let path = project::display_path(f, cwd);
        let ext = f
            .extension()
            .and_then(|e| e.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let is_explicit = f.canonicalize().ok().is_some_and(|p| explicit.contains(&p));
        let scripty = matches!(
            ext.as_str(),
            "rs" | "ts" | "mts" | "cts" | "tsx" | "js" | "mjs" | "cjs"
        );
        // Auto-detection is for the unit's main file, not for an imported
        // helper that happens to have no test: otherwise a helper such as
        // `helpers.ts` is wrapped as `it("fragment")` and flagged RG08.
        let primary = files.first().is_some_and(|p| p == f);
        let wrap =
            scripty && !has_top_level_test(&src, &ext) && (force || (is_explicit && primary));
        if wrap {
            fragment = true;
            let wrapped = wrap_fragment(&src, &ext);
            let unit = if ext == "rs" {
                Some(crate::solana::parse_rust::parse_source(&path, &wrapped))
            } else {
                crate::solana::parse_ts::parse_fragment(&path, &wrapped)
            };
            if let Some(mut u) = unit {
                // Auto-detected wrapping invents the test boundary: the file
                // has no test the author wrote. `--fragment` is the operator
                // saying it is a test body, so that boundary is theirs and
                // RG08 may judge it. Without the flag the wrapper is the
                // tool's, and RG08 stays silent (D5: setup scripts).
                if !force && let Some(file) = &mut u.solana {
                    for f in file.functions.iter_mut().filter(|f| f.test) {
                        f.synthetic = true;
                    }
                }
                units.push(u);
            }
        } else if let Some(u) = project::parse_any(&path, &src) {
            units.push(u);
        }
    }
    Ok((Project { units }, fragment))
}

fn has_top_level_test(src: &str, ext: &str) -> bool {
    if ext == "rs" {
        src.contains("#[test]") || src.contains("#[tokio::test]") || src.contains("fn main")
    } else {
        ["it(", "it (", "test(", "describe("]
            .iter()
            .any(|m| src.contains(m))
    }
}

fn wrap_fragment(src: &str, ext: &str) -> String {
    if ext == "rs" {
        format!("#[test]\nfn fragment() {{\n{src}\n}}\n")
    } else {
        format!("it(\"fragment\", async () => {{\n{src}\n}});\n")
    }
}

fn check(args: CheckArgs) -> Result<ExitCode, String> {
    if let Some(target) = &args.dump_program {
        // Debug output for the program model. It reads only `target` and
        // returns before any test file, declaration or config is read, so the
        // check path is unchanged when the flag is absent.
        let model = rg_program::ProgramModel::resolve(target)
            .map_err(|error| format!("--dump-program: {error}"))?;
        print!("{}", model.to_json_pretty());
        println!();
        return Ok(ExitCode::SUCCESS);
    }
    let cwd = std::env::current_dir().map_err(|e| format!("current directory: {e}"))?;
    let paths = if args.paths.is_empty() {
        // Foundry keeps tests in test/, Cargo in tests/.
        let dir = ["test", "tests"]
            .into_iter()
            .find(|d| Path::new(d).is_dir())
            .unwrap_or(".");
        vec![PathBuf::from(dir)]
    } else {
        args.paths.clone()
    };
    let files = project::discover(&paths).map_err(|e| e.to_string())?;
    if files.is_empty() {
        return Err(format!(
            "no .sol, .rs, .move or Solana script files found under {}",
            paths
                .iter()
                .map(|p| p.display().to_string())
                .collect::<Vec<_>>()
                .join(", ")
        ));
    }
    let (project, fragment_input) = load_project(&files, &cwd, args.fragment, &paths)?;

    let policy_root = policy_root(&cwd);
    let mut ignored_policy = Vec::new();
    let decl_path = match (&args.declaration, args.no_declaration) {
        (Some(p), _) => {
            ensure_outside(p, &policy_root, "--declaration")?;
            Some(p.clone())
        }
        (None, false) if Path::new(declaration::FILE_NAME).is_file() => {
            let p = PathBuf::from(declaration::FILE_NAME);
            if is_inside(&p, &policy_root) {
                let note = format!(
                    "{} is inside the repo under review and was not applied",
                    declaration::FILE_NAME
                );
                eprintln!(
                    "realism-gate: {note}. Pass --declaration with a file outside that tree."
                );
                ignored_policy.push(note);
                None
            } else {
                Some(p)
            }
        }
        _ => None,
    };
    let decl_text = match &decl_path {
        Some(p) => Some(project::read_input(p).map_err(|e| e.to_string())?),
        None => None,
    };
    let decl = match (&decl_path, &decl_text) {
        (Some(p), Some(t)) => {
            Some(Declaration::parse(t).map_err(|e| format!("{}: {e}", p.display()))?)
        }
        _ => None,
    };
    let loaded = match (&decl, &decl_path, &decl_text) {
        (Some(d), Some(p), Some(t)) => Some(LoadedDeclaration {
            decl: d,
            path: project::display_path(p, &cwd),
            text: t,
        }),
        _ => None,
    };

    // The RG-A1 program model, when the operator supplied a protocol
    // checkout. It is read once and shared by every test's exploit model.
    let program_model = match &args.model_target {
        Some(dir) => Some(
            rg_program::ProgramModel::resolve(dir)
                .map_err(|error| format!("--model-target: {error}"))?,
        ),
        None => None,
    };
    if let Some(path) = &args.dump_model {
        // Debug output for the exploit model: no rule runs, and the JSON is
        // deterministic. It still honors the declaration, which classifies
        // the attacker, and reads the program model when one is supplied.
        let declared = solana::Declared {
            attackers: decl
                .as_ref()
                .map(|d| d.attackers().collect())
                .unwrap_or_default(),
            privileged: decl
                .as_ref()
                .map(|d| d.privileged_identities().collect())
                .unwrap_or_default(),
            victims: decl
                .as_ref()
                .map(|d| d.victims().collect())
                .unwrap_or_default(),
        };
        let model = solana::dump_model(&project, &declared, program_model.as_ref(), &cwd);
        // `--dump-model json` is the item's spelling: write the JSON to
        // standard output. Any other value is a file path.
        if path.as_os_str() == "json" {
            println!("{}", model.to_json_pretty());
        } else {
            std::fs::write(path, format!("{}\n", model.to_json_pretty()))
                .map_err(|e| format!("{}: {e}", path.display()))?;
        }
        return Ok(ExitCode::SUCCESS);
    }

    let config_path = match (&args.config, args.no_config) {
        (Some(p), _) => {
            ensure_outside(p, &policy_root, "--config")?;
            Some(p.clone())
        }
        (None, false) if Path::new(config::FILE_NAME).is_file() => {
            let p = PathBuf::from(config::FILE_NAME);
            if is_inside(&p, &policy_root) {
                let note = format!(
                    "{} is inside the repo under review and was not applied",
                    config::FILE_NAME
                );
                eprintln!("realism-gate: {note}. Pass --config with a file outside that tree.");
                ignored_policy.push(note);
                None
            } else {
                Some(p)
            }
        }
        _ => None,
    };
    let config = match &config_path {
        Some(p) => {
            let text = project::read_input(p).map_err(|e| e.to_string())?;
            Config::parse(&text).map_err(|e| format!("{}: {e}", p.display()))?
        }
        None => Config::default(),
    };

    let only = resolve_rules(&args.rules)?;
    let mut skip = resolve_rules(&args.skip)?;
    // Flags win over the file: a rule named in --rules runs even if the
    // config turns it off, and --severity replaces the config's level.
    let mut levels = config.rules.clone();
    for o in &args.severity {
        if o.trim().is_empty() {
            continue;
        }
        let (rule, level) = config::parse_override(o)?;
        levels.insert(rule, level);
    }
    let mut severity = BTreeMap::new();
    for (rule, level) in levels {
        match level {
            Level::Off if !only.contains(&rule) => {
                skip.insert(rule);
            }
            Level::Off => {}
            Level::Set(s) => {
                severity.insert(rule, s);
            }
        }
    }
    let exclude = config
        .exclude
        .iter()
        .chain(&args.exclude)
        .map(|g| config::glob(g))
        .collect::<Result<Vec<_>, _>>()?;
    let changed = match &args.changed_since {
        Some(r) => Some(changed::files(r, &cwd)?),
        None => None,
    };

    let citations = match (&args.target, &args.target_commit) {
        (Some(dir), Some(rev)) => Some(cite::load(dir, rev).map_err(|e| {
            format!(
                "could not read the target at {rev}: {e}. RG20 fails closed when the pinned tree cannot be read."
            )
        })?),
        _ => None,
    };
    let opts = Options {
        only,
        skip,
        match_test: compile(&args.match_test, "--match-test")?,
        match_contract: compile(&args.match_contract, "--match-contract")?,
        severity,
        exclude,
        only_files: changed.clone(),
        trust_inline_allows: args.trust_inline_allows,
        citations: citations.clone(),
        program_model,
    };
    let mut report = engine::analyze(&project, loaded.as_ref(), &opts);
    report.fragment = fragment_input;
    report.ignored_policy = ignored_policy;
    report.config = config_path.map(|p| project::display_path(&p, &cwd));
    report.changed_since = match (&args.changed_since, &changed) {
        (Some(r), Some(files)) => Some(ChangedSince {
            git_ref: r.clone(),
            files: files.len(),
        }),
        _ => None,
    };

    // The report's prose, read once: the claim table comes from it and the
    // evidence card hashes it.
    let report_text = match &args.report {
        Some(path) => Some(project::read_input(path).map_err(|e| e.to_string())?),
        None => None,
    };
    let loaded_claims = claims::resolve(args.report.as_deref(), args.claims.as_deref(), &cwd)?;
    if let Some(loaded) = &loaded_claims {
        let table = bind::bind(
            &project,
            &report,
            loaded,
            citations.as_ref(),
            decl.as_ref(),
            &opts,
        );
        report.claim_binding = Some(loaded.binding);
        report.claims = Some(table);
    }
    if (args.card.is_some() || args.card_json.is_some()) && loaded_claims.is_none() {
        return Err("--card needs --report or --claims: there is no claim table to publish".into());
    }

    let to_terminal = args.output.is_none() && std::io::stdout().is_terminal();
    let color = match args.color {
        ColorChoice::Always => true,
        ColorChoice::Never => false,
        ColorChoice::Auto => to_terminal && std::env::var_os("NO_COLOR").is_none(),
    };
    let rendered = match args.format {
        Format::Text => render::text::render(
            &report,
            TextOptions {
                color,
                show_suppressed: args.show_suppressed,
                fail_on: args.fail_on.level(),
                no_fail_on_claims: args.no_fail_on_claims,
            },
        ),
        Format::Json => render::json::render(&report),
        Format::Sarif => render::sarif::render(&report),
        Format::Markdown => render::markdown::render(&report, args.fail_on.level()),
    };
    match &args.output {
        Some(path) => {
            std::fs::write(path, rendered).map_err(|e| format!("{}: {e}", path.display()))?
        }
        None => {
            let mut stdout = std::io::stdout().lock();
            // A closed pipe (`| head`) is not an error worth reporting.
            let _ = stdout.write_all(rendered.as_bytes());
        }
    }

    if let (Some(path), Some(loaded), Some(table)) = (&args.card, &loaded_claims, &report.claims) {
        let text = render::card::markdown(&render::card::Input {
            project: &project,
            table,
            claims: loaded,
            report_text: report_text.as_deref(),
            report_path: args
                .report
                .as_ref()
                .map(|p| project::display_path(p, &cwd))
                .as_deref(),
            target_commit: citations.as_ref().map(|i| i.commit.as_str()),
            rerun: rerun_command(&args, &paths),
        });
        std::fs::write(path, text).map_err(|e| format!("{}: {e}", path.display()))?;
    }
    if let (Some(path), Some(loaded), Some(table)) =
        (&args.card_json, &loaded_claims, &report.claims)
    {
        let text = render::card::json(&render::card::Input {
            project: &project,
            table,
            claims: loaded,
            report_text: report_text.as_deref(),
            report_path: args
                .report
                .as_ref()
                .map(|p| project::display_path(p, &cwd))
                .as_deref(),
            target_commit: citations.as_ref().map(|i| i.commit.as_str()),
            rerun: rerun_command(&args, &paths),
        });
        std::fs::write(path, text).map_err(|e| format!("{}: {e}", path.display()))?;
    }

    // Nothing checked is not the same as nothing found.
    if report.summary.suites == 0 {
        return Err(if report.parse_errors.is_empty() {
            "no test suite found: no concrete contract with a public test* function, \
             no Rust or TypeScript test that drives a Solana harness, \
             and no Move #[test] function, matched"
                .to_string()
        } else {
            format!(
                "no test suite found ({} parse error(s); see the report)",
                report.parse_errors.len()
            )
        });
    }
    let rule_failed = args.fail_on.level().is_some_and(|l| report.fails(l));
    // A contradicted claim is a defect in the report, not a rule severity:
    // --fail-on does not suppress it. An inferred binding is not a pass
    // either. --no-fail-on-claims is the documented escape hatch, for a
    // corpus run that scores the statuses instead of the exit code.
    let claims_failed =
        !args.no_fail_on_claims && report.claims.as_ref().is_some_and(|t| t.fails());
    Ok(if rule_failed || claims_failed {
        ExitCode::from(1)
    } else {
        ExitCode::SUCCESS
    })
}

fn mutate_cmd(args: MutateArgs) -> Result<ExitCode, String> {
    let rule: &'static str = match args.rule.as_str() {
        "RG08" => "RG08",
        "RG09" => "RG09",
        "RG10" => "RG10",
        "RG11" => "RG11",
        other => {
            return Err(format!(
                "--rule {other}: no mutate operator; the harness covers RG08-RG11"
            ));
        }
    };
    let source =
        std::fs::read_to_string(&args.file).map_err(|e| format!("{}: {e}", args.file.display()))?;
    let path = args.file.to_string_lossy().replace('\\', "/");
    let found = crate::mutate::mutants(&path, &source, rule, args.no_gate)?;
    let mut manifest = Vec::new();
    for (i, mutant) in found.iter().enumerate() {
        let mut entry = serde_json::json!({
            "rule": mutant.rule,
            "operator": mutant.operator,
            "test": mutant.test,
            "line": mutant.line,
            "valid": mutant.valid,
            "tool_fires": mutant.tool_fires,
            "reason": mutant.reason,
        });
        if mutant.gated {
            entry["gated"] = serde_json::Value::Bool(true);
            entry["gate_reason"] =
                serde_json::Value::String(mutant.gate_reason.clone().unwrap_or_default());
        }
        if mutant.source.is_empty() {
            manifest.push(entry);
            continue;
        }
        if let Some(dir) = &args.out {
            std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
            let stem = args
                .file
                .file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or("mutant");
            let ext = args
                .file
                .extension()
                .and_then(|s| s.to_str())
                .unwrap_or("txt");
            let name = format!("{stem}-{rule}-{i}.{ext}");
            let written = dir.join(&name);
            std::fs::write(&written, &mutant.source)
                .map_err(|e| format!("{}: {e}", written.display()))?;
            entry["mutant"] = serde_json::Value::String(name);
        } else {
            entry["source"] = serde_json::Value::String(mutant.source.clone());
        }
        manifest.push(entry);
    }
    println!(
        "{}",
        serde_json::to_string_pretty(&serde_json::json!({
            "file": path,
            "rule": rule,
            "mutants": manifest,
        }))
        .expect("manifest serializes")
    );
    Ok(ExitCode::SUCCESS)
}

fn policy_root(cwd: &Path) -> PathBuf {
    let out = crate::git::command(cwd)
        .args(["rev-parse", "--show-toplevel"])
        .output();
    if let Ok(out) = out
        && out.status.success()
    {
        let text = String::from_utf8_lossy(&out.stdout);
        let text = text.trim();
        if !text.is_empty() {
            return PathBuf::from(text);
        }
    }
    cwd.to_path_buf()
}

fn is_inside(path: &Path, root: &Path) -> bool {
    let path = resolve_path(path);
    let root = resolve_path(root);
    starts_with_path(&path, &root)
}

fn resolve_path(path: &Path) -> PathBuf {
    if let Ok(canonical) = std::fs::canonicalize(path) {
        return canonical;
    }
    let mut existing = path.to_path_buf();
    let mut tail: Vec<std::ffi::OsString> = Vec::new();
    while let (Some(name), Some(parent)) = (existing.file_name(), existing.parent()) {
        tail.push(name.to_os_string());
        existing = parent.to_path_buf();
        if let Ok(mut canonical) = std::fs::canonicalize(&existing) {
            for part in tail.iter().rev() {
                canonical.push(part);
            }
            return lexical_clean(&canonical);
        }
    }
    std::path::absolute(path)
        .map(|absolute| lexical_clean(&absolute))
        .unwrap_or_else(|_| path.to_path_buf())
}

fn lexical_clean(path: &Path) -> PathBuf {
    use std::path::Component;
    let mut out = PathBuf::new();
    for component in path.components() {
        match component {
            Component::CurDir => {}
            Component::ParentDir => {
                if !out.pop() {
                    out.push("..");
                }
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

fn starts_with_path(path: &Path, root: &Path) -> bool {
    if !fs_is_case_insensitive(root) {
        return path.starts_with(root);
    }
    let path: Vec<_> = path.components().collect();
    let root: Vec<_> = root.components().collect();
    path.len() >= root.len()
        && path.iter().zip(&root).all(|(a, b)| {
            a.as_os_str().to_string_lossy().to_lowercase()
                == b.as_os_str().to_string_lossy().to_lowercase()
        })
}

fn fs_is_case_insensitive(root: &Path) -> bool {
    for ancestor in root.ancestors() {
        // A component that does not exist proves nothing about the file
        // system; the caller may be asking about a path that is about to be
        // read (and whose read will fail). Probe only an entry that is there.
        if std::fs::symlink_metadata(ancestor).is_err() {
            continue;
        }
        let Some(name) = ancestor.file_name().and_then(|name| name.to_str()) else {
            continue;
        };
        let Some(flipped) = flip_ascii_case(name) else {
            continue;
        };
        return match std::fs::symlink_metadata(ancestor.with_file_name(flipped)) {
            Ok(_) => true,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => false,
            Err(_) => true,
        };
    }
    true
}

fn flip_ascii_case(name: &str) -> Option<String> {
    let mut flipped = false;
    let out: String = name
        .chars()
        .map(|c| {
            if !flipped && c.is_ascii_alphabetic() {
                flipped = true;
                if c.is_ascii_lowercase() {
                    c.to_ascii_uppercase()
                } else {
                    c.to_ascii_lowercase()
                }
            } else {
                c
            }
        })
        .collect();
    flipped.then_some(out)
}

fn ensure_outside(path: &Path, root: &Path, flag: &str) -> Result<(), String> {
    if is_inside(path, root) {
        Err(format!(
            "{flag} {} is inside the repo under review ({}). Policy has to live outside that tree: the repo being checked cannot turn rules off, silence a finding, or supply realism.yaml.",
            path.display(),
            root.display()
        ))
    } else {
        Ok(())
    }
}

fn rule_languages(r: &rules::RuleInfo) -> Vec<&'static str> {
    rules::measured::languages(r)
}

fn measured_json(r: &rules::RuleInfo) -> serde_json::Value {
    let mut map = serde_json::Map::new();
    for lang in rule_languages(r) {
        let value = match rules::measured::cell(r.id, lang) {
            Some(cell) => serde_json::to_value(cell).expect("measured cell serializes"),
            None => serde_json::json!({
                "status": "unmeasured",
                "reason": "no measurement",
            }),
        };
        map.insert(lang.to_string(), value);
    }
    serde_json::Value::Object(map)
}

fn list_rules(format: ListFormat) -> String {
    match format {
        ListFormat::Text => {
            let mut out = String::new();
            for r in RULES {
                out.push_str(&format!(
                    "{}  {:<5}  {:<32} {}\n",
                    r.id,
                    r.severity.as_str(),
                    r.slug,
                    r.title
                ));
                out.push_str(&format!(
                    "      measured: {}\n",
                    rules::measured::line(r, false)
                ));
            }
            out.push_str(
                "\nmeasured = TP/(TP+FP) with a Wilson 95% interval. Rust and Anchor \
                 TypeScript are held-out labels on public Solana PoCs (n<5: count only); \
                 Solidity uses the fresh corpus. `unmeasured` is not 100%. See \
                 docs/precision.md.\n",
            );
            out
        }
        ListFormat::Json => {
            let rows: Vec<serde_json::Value> = RULES
                .iter()
                .map(|r| {
                    serde_json::json!({
                        "id": r.id,
                        "slug": r.slug,
                        "title": r.title,
                        "severity": r.severity.as_str(),
                        "severity_note": r.severity_note,
                        "summary": r.summary,
                        "languages": rule_languages(r),
                        "measured": measured_json(r),
                        "url": render::rule_url(r.id),
                    })
                })
                .collect();
            let mut out = serde_json::to_string_pretty(&rows).expect("rules serialize");
            out.push('\n');
            out
        }
    }
}

fn explain_text(r: &rules::RuleInfo) -> String {
    let mut out = format!(
        "{} {}: {}\nseverity: {} ({})\n\n{}\n\nWhy it matters\n  {}\n\nHow to fix it\n  {}\n",
        r.id,
        r.slug,
        r.title,
        r.severity.as_str(),
        r.severity_note,
        r.summary,
        r.why,
        r.fix
    );
    if r.solana_severity() != r.severity {
        out.push_str(&format!(
            "\nOn Solana (Rust and Anchor TypeScript tests): {} (severity floor, docs/precision.md)\n",
            r.solana_severity().as_str()
        ));
    }
    out.push_str(&format!(
        "\nMeasured precision\n  {}\n  Population: Rust and Anchor TypeScript = public test \
         suites, not PoCs; Solidity = fresh corpus; `unmeasured` is not 100%.\n",
        rules::measured::line(r, true)
    ));
    if !r.bad.is_empty() {
        out.push_str("\nFires on\n");
        for line in r.bad.lines() {
            out.push_str(&format!("  {line}\n"));
        }
    }
    if !r.good.is_empty() {
        out.push_str("\nDoes not fire on\n");
        for line in r.good.lines() {
            out.push_str(&format!("  {line}\n"));
        }
    }
    if !r.false_positives.is_empty() {
        out.push_str("\nHow it can be wrong\n");
        out.push_str("Known false-positive modes\n");
        for fp in r.false_positives {
            out.push_str(&format!("  - {fp}\n"));
        }
    }
    out.push_str("\nIn Solana tests (Rust and Anchor TypeScript)\n");
    match r.solana {
        rules::SolanaNotes::Checked {
            summary,
            fix,
            rust_bad,
            rust_good,
            ts_bad,
            ts_good,
            false_positives,
        } => {
            out.push_str(&format!("  {summary}\n  Fix: {fix}\n"));
            for (what, lang, example) in [
                ("Fires on", "Rust", rust_bad),
                ("Fires on", "TypeScript", ts_bad),
                ("Does not fire on", "Rust", rust_good),
                ("Does not fire on", "TypeScript", ts_good),
            ] {
                out.push_str(&format!("\n  {what} ({lang})\n"));
                for line in example.lines() {
                    out.push_str(&format!("    {line}\n"));
                }
            }
            out.push_str("\n  Known false-positive modes\n");
            for fp in false_positives {
                out.push_str(&format!("    - {fp}\n"));
            }
        }
        rules::SolanaNotes::NotChecked(why) => out.push_str(&format!("  Not checked. {why}\n")),
        rules::SolanaNotes::Declaration => {
            out.push_str("  The same: the rule reads realism.yaml.\n")
        }
    }
    out.push_str("\nIn Move tests (Sui and Aptos)\n");
    match r.move_lang {
        rules::MoveNotes::Checked { summary, fix, .. } => {
            out.push_str(&format!("  {summary}\n  Fix: {fix}\n"))
        }
        rules::MoveNotes::NotChecked(why) => out.push_str(&format!("  Not checked. {why}\n")),
    }
    out.push_str(&format!("\n{}\n", render::rule_url(r.id)));
    out
}

#[cfg(test)]
mod load_tests {
    use super::*;

    #[test]
    fn a_helper_with_no_test_is_not_wrapped_as_a_fragment() {
        let dir = std::env::temp_dir().join(format!("rg-load-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let main = dir.join("exploit.ts");
        let helper = dir.join("helpers.ts");
        std::fs::write(
            &main,
            "import * as anchor from \"@coral-xyz/anchor\";\nit(\"drains\", async () => { assert.ok(true); });\n",
        )
        .unwrap();
        std::fs::write(
            &helper,
            "import * as anchor from \"@coral-xyz/anchor\";\nexport const x = 1;\n",
        )
        .unwrap();
        let files = vec![main, helper];
        let (project, _fragment) = load_project(&files, &dir, false, &files).unwrap();
        let helper_unit = project
            .units
            .iter()
            .find(|u| u.path.ends_with("helpers.ts"))
            .expect("the helper is parsed");
        assert!(
            helper_unit
                .solana
                .as_ref()
                .unwrap()
                .functions
                .iter()
                .all(|f| !f.test),
            "the helper was wrapped as a test"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }
}

#[cfg(test)]
mod policy_path_tests {
    use super::{flip_ascii_case, fs_is_case_insensitive, is_inside};
    use std::path::{Path, PathBuf};

    fn repo_tree() -> (tempfile::TempDir, PathBuf) {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("Repo");
        std::fs::create_dir_all(root.join("tests")).unwrap();
        std::fs::write(root.join("policy.yaml"), "version: 1\n").unwrap();
        (dir, root)
    }

    #[test]
    fn a_repo_path_is_inside_whatever_the_casing() {
        #[cfg(windows)]
        {
            assert!(is_inside(
                Path::new(r"C:\work\Example\Repo\tests\policy.yaml"),
                Path::new(r"C:\work\Example\Repo")
            ));
            // The spelling that bypassed the check: `git rev-parse` reports
            // the on-disk casing, the process cwd another.
            assert!(is_inside(
                Path::new(r"C:\work\Example\repo\tests\policy.yaml"),
                Path::new("C:/work/Example/Repo")
            ));
        }
        #[cfg(not(windows))]
        assert!(is_inside(
            Path::new("/srv/example/repo/tests/policy.yaml"),
            Path::new("/srv/example/repo")
        ));
    }

    #[test]
    fn a_sibling_with_the_same_prefix_is_outside() {
        #[cfg(windows)]
        assert!(!is_inside(
            Path::new(r"C:\work\Example\RepoX\policy.yaml"),
            Path::new(r"C:\work\Example\Repo")
        ));
        #[cfg(not(windows))]
        assert!(!is_inside(
            Path::new("/srv/example/repo-x/policy.yaml"),
            Path::new("/srv/example/repo")
        ));
    }

    #[test]
    fn dotdot_segments_are_resolved_before_the_comparison() {
        let (_dir, root) = repo_tree();
        assert!(is_inside(
            &root.join("tests").join("..").join("policy.yaml"),
            &root
        ));
        assert!(!is_inside(&root.join("..").join("policy.yaml"), &root));
    }

    #[test]
    fn a_sibling_directory_that_shares_a_prefix_is_outside() {
        let (dir, root) = repo_tree();
        let sibling = dir.path().join("RepoX");
        std::fs::create_dir_all(&sibling).unwrap();
        std::fs::write(sibling.join("policy.yaml"), "version: 1\n").unwrap();
        assert!(!is_inside(&sibling.join("policy.yaml"), &root));
    }

    #[test]
    fn casing_is_ignored_exactly_when_the_file_system_ignores_it() {
        let (dir, root) = repo_tree();
        // Flip the case of the directory that holds the policy file, not of
        // the file: a differently-cased file name under the same directory is
        // still inside on a case-sensitive file system (the read will fail),
        // so only the directory spelling tests the comparison.
        let name = root.file_name().unwrap().to_str().unwrap();
        let flipped_root = root.with_file_name(flip_ascii_case(name).unwrap());
        let flipped = flipped_root.join("policy.yaml");
        let insensitive = fs_is_case_insensitive(&root);
        assert_eq!(
            is_inside(&flipped, &root),
            insensitive,
            "the comparison must follow the file system, not cfg"
        );
        let _ = dir;
    }

    #[cfg(unix)]
    #[test]
    fn a_symlink_from_outside_into_the_repo_is_inside() {
        let (dir, root) = repo_tree();
        let outside = dir.path().join("outside");
        std::fs::create_dir_all(&outside).unwrap();
        let link = outside.join("policy.yaml");
        std::os::unix::fs::symlink(root.join("policy.yaml"), &link).unwrap();
        assert!(is_inside(&link, &root));
        let link_dir = outside.join("checkout");
        std::os::unix::fs::symlink(&root, &link_dir).unwrap();
        assert!(is_inside(&link_dir.join("policy.yaml"), &root));
    }

    #[cfg(windows)]
    #[test]
    fn a_symlink_from_outside_into_the_repo_is_inside() {
        let (dir, root) = repo_tree();
        let outside = dir.path().join("outside");
        std::fs::create_dir_all(&outside).unwrap();
        let link = outside.join("policy.yaml");
        // File symlinks need Developer Mode or elevation on Windows; when the
        // host refuses, the junction test below still covers the shape.
        if std::os::windows::fs::symlink_file(root.join("policy.yaml"), &link).is_err() {
            return;
        }
        assert!(is_inside(&link, &root));
    }

    #[cfg(windows)]
    #[test]
    fn a_junction_from_outside_into_the_repo_is_inside() {
        let (dir, root) = repo_tree();
        let outside = dir.path().join("outside");
        std::fs::create_dir_all(&outside).unwrap();
        let junction = outside.join("checkout");
        let made = std::process::Command::new("cmd")
            .arg("/C")
            .arg("mklink")
            .arg("/J")
            .arg(&junction)
            .arg(&root)
            .output()
            .is_ok_and(|out| out.status.success());
        if !made {
            return;
        }
        assert!(is_inside(&junction.join("policy.yaml"), &root));
    }
}
