use crate::declaration::Declaration;
use crate::finding::{Finding, Severity, Suppression};
use crate::identity::Env;
use crate::project::Project;
use crate::rules::{self, Lang, Raw, help};
use crate::solana;
use crate::suppress::{self, Directive};
use crate::trace;
use regex::Regex;
// The report types live in `rg-model`, below the renderers that consume them.
// Re-exported here so `realism_gate::engine::{Report, Summary, ...}` keeps the
// path the published 1.4.0 library exposed.
pub use rg_model::report::{ChangedSince, ParseError, Report, SkippedTest, Summary};
use std::collections::{BTreeMap, BTreeSet};

pub const DECLARATION_UNIT: usize = usize::MAX;

#[derive(Debug, Default, Clone)]
pub struct Options {
    pub only: BTreeSet<String>,
    pub skip: BTreeSet<String>,
    pub match_test: Option<Regex>,
    pub match_contract: Option<Regex>,
    pub severity: BTreeMap<String, Severity>,
    pub exclude: Vec<Regex>,
    pub only_files: Option<BTreeSet<String>>,
    pub trust_inline_allows: bool,
    pub citations: Option<crate::cite::Index>,
    pub program_model: Option<rg_program::ProgramModel>,
}

impl Options {
    fn enabled(&self, rule: &str) -> bool {
        (self.only.is_empty() || self.only.contains(rule)) && !self.skip.contains(rule)
    }

    fn excluded(&self, path: &str) -> bool {
        self.exclude.iter().any(|re| re.is_match(path))
    }

    fn in_scope(&self, file: &str, suite_file: &str) -> bool {
        self.only_files
            .as_ref()
            .is_none_or(|set| set.contains(file) || set.contains(suite_file))
    }
}

pub struct LoadedDeclaration<'a> {
    pub decl: &'a Declaration,
    pub path: String,
    pub text: &'a str,
}

pub fn analyze(
    project: &Project,
    declaration: Option<&LoadedDeclaration<'_>>,
    opts: &Options,
) -> Report {
    let directives: Vec<Vec<Directive>> = project
        .units
        .iter()
        .map(|u| suppress::directives(&u.source))
        .collect();

    // (rule, file, line, column) -> finding, so a setUp() line shared by many
    // tests is reported once, listing them all.
    let mut merged: BTreeMap<(String, u32, u32, &'static str), Finding> = BTreeMap::new();
    // Tests the Solana rules did not read, with the gate's reason. Reported as
    // `note`-level lines; they never decide the exit status.
    let mut skipped_tests: Vec<SkippedTest> = Vec::new();
    let mut summary = Summary {
        files: project.units.len(),
        ..Summary::default()
    };

    let mut add = |raw: Raw, suite: &str, suite_file: &str, test: &str, lang: Lang| {
        if !opts.enabled(raw.rule) {
            return;
        }
        let info = rules::rule(raw.rule).expect("every raw finding names a catalog rule");
        let (file, dirs): (String, &[Directive]) = if raw.unit == DECLARATION_UNIT {
            (declaration.map(|d| d.path.clone()).unwrap_or_default(), &[])
        } else {
            (project.units[raw.unit].path.clone(), &directives[raw.unit])
        };
        if opts.excluded(&file) || !opts.in_scope(&file, suite_file) {
            return;
        }
        let k = (file.clone(), raw.pos.line, raw.pos.col, raw.rule);
        if let Some(existing) = merged.get_mut(&k) {
            if !test.is_empty() && !existing.tests.iter().any(|t| t == test) {
                existing.tests.push(test.to_string());
            }
            return;
        }
        let directive = suppress::find(dirs, raw.rule, raw.pos.line);
        let (suppressed, ignored_suppression, ignored_reason) = match directive {
            Some(d) if !opts.trust_inline_allows => (
                None,
                Some(d.line),
                Some("allow comments in the repo under review are not policy".to_string()),
            ),
            Some(d) if !d.reason.is_empty() => (
                Some(Suppression {
                    line: d.line,
                    reason: d.reason.clone(),
                }),
                None,
                None,
            ),
            Some(d) => (
                None,
                Some(d.line),
                Some("the allow comment gives no reason".to_string()),
            ),
            None => (None, None, None),
        };
        // The shipped severity is the lower of what the rule's code raised
        // and the level the severity floor allows this rule in this
        // language, derived at build time from `data/measured.json`
        // (`rules::measured`). `--severity` still wins over both.
        let shipped = rules::measured::shipped(
            info.id,
            rules::measured::lang_key(lang, &file),
            raw.severity,
        );
        merged.insert(
            k,
            Finding {
                rule: info.id,
                slug: info.slug,
                severity: opts.severity.get(info.id).copied().unwrap_or(shipped),
                raised: raw.severity,
                gate: opts.severity.get(info.id).copied().unwrap_or(raw.severity),
                file,
                line: raw.pos.line,
                column: raw.pos.col,
                suite: suite.to_string(),
                tests: if test.is_empty() {
                    vec![]
                } else {
                    vec![test.to_string()]
                },
                message: raw.message,
                evidence: raw.evidence,
                help: help(info, lang),
                suppressed,
                ignored_suppression,
                ignored_reason,
            },
        );
    };

    for suite in project.suites() {
        if let Some(re) = &opts.match_contract
            && !re.is_match(&suite.contract.name)
        {
            continue;
        }
        let suite_file = project.units[suite.unit].path.as_str();
        if opts.excluded(suite_file) {
            continue;
        }
        summary.suites += 1;
        let base = trace::SuiteBase::new(project, &suite);
        let fee_concession = rules::fee_concession(&project.units[suite.unit].source);
        for test in &suite.tests {
            if let Some(re) = &opts.match_test
                && !re.is_match(&test.name)
            {
                continue;
            }
            summary.tests += 1;
            let tr = trace::build_with(project, &suite, test, &base);
            let mut env = Env::new(project, suite.unit, &tr);
            if let Some(d) = declaration {
                env.declared_attackers = d.decl.attackers().collect();
                env.declared_victims = d.decl.victims().collect();
                env.declared_privileged = d.decl.privileged_identities().collect();
                env.deployment_evidence = d.decl.deployment_names().collect();
            }
            for raw in rules::check_test_with(
                project,
                &suite,
                &tr,
                &env,
                fee_concession,
                opts.program_model.as_ref(),
            ) {
                add(
                    raw,
                    &suite.contract.name,
                    suite_file,
                    &test.name,
                    Lang::Solidity,
                );
            }
        }
    }

    let declared = solana::Declared {
        attackers: declaration
            .map(|d| d.decl.attackers().collect())
            .unwrap_or_default(),
        privileged: declaration
            .map(|d| d.decl.privileged_identities().collect())
            .unwrap_or_default(),
        victims: declaration
            .map(|d| d.decl.victims().collect())
            .unwrap_or_default(),
    };
    let scopes = solana::trace::Scopes::new(project);
    for suite in solana::suites(project) {
        if let Some(re) = &opts.match_contract
            && !re.is_match(&suite.name)
        {
            continue;
        }
        let suite_file = project.units[suite.unit].path.as_str();
        if opts.excluded(suite_file) {
            continue;
        }
        let mut counted = false;
        for test in &suite.tests {
            if let Some(re) = &opts.match_test
                && !re.is_match(&test.name)
            {
                continue;
            }
            // A test the rules do not read (no harness, or setup for later
            // tests) is not a PoC of its own. It is reported as a skipped test
            // with the gate's reason so a run that finds nothing on it does not
            // read as "clean". It is not counted as a test, and it never decides
            // the exit status.
            let (gate, raws) = solana::check_test(
                project,
                &scopes,
                &suite,
                test,
                &declared,
                opts.program_model.as_ref(),
            );
            if gate != solana::Gate::Checked {
                let reason = gate.reason().unwrap_or_default().to_string();
                summary.skipped += 1;
                skipped_tests.push(SkippedTest {
                    file: suite_file.to_string(),
                    suite: suite.name.clone(),
                    test: test.name.clone(),
                    reason,
                });
                continue;
            }
            let Some(raws) = raws else { continue };
            if !counted {
                summary.suites += 1;
                counted = true;
            }
            summary.tests += 1;
            for raw in raws {
                let lang = match suite.dialect {
                    solana::ir::Dialect::Rust => Lang::Rust,
                    solana::ir::Dialect::TypeScript => Lang::TypeScript,
                };
                add(raw, &suite.name, suite_file, &test.name, lang);
            }
        }
    }

    for (unit_index, unit) in project.units.iter().enumerate() {
        let Some(file) = &unit.move_file else {
            continue;
        };
        if file.tests.is_empty() {
            continue;
        }
        let suite_name = if file.module.is_empty() {
            unit.path
                .rsplit('/')
                .next()
                .unwrap_or(&unit.path)
                .trim_end_matches(".move")
                .to_string()
        } else {
            file.module.clone()
        };
        if let Some(re) = &opts.match_contract
            && !re.is_match(&suite_name)
        {
            continue;
        }
        if opts.excluded(&unit.path) {
            continue;
        }
        let mut counted = false;
        for test in &file.tests {
            if let Some(re) = &opts.match_test
                && !re.is_match(&test.name)
            {
                continue;
            }
            if !counted {
                summary.suites += 1;
                counted = true;
            }
            summary.tests += 1;
            for raw in crate::move_lang::check_test(unit_index, test) {
                add(raw, &suite_name, &unit.path, &test.name, Lang::Move);
            }
        }
    }

    if let Some(d) = declaration {
        for raw in d.decl.check(DECLARATION_UNIT, d.text) {
            add(raw, "", "", "", Lang::Solidity);
        }
    }

    if let Some(index) = &opts.citations {
        for raw in crate::cite::check(project, index) {
            let lang = Lang::Solidity;
            add(raw, "", "", "", lang);
        }
    }

    let mut findings: Vec<Finding> = merged.into_values().collect();
    findings.sort_by(|a, b| {
        (&a.file, a.line, a.column, a.rule).cmp(&(&b.file, b.line, b.column, b.rule))
    });
    for f in &findings {
        if f.ignored_suppression.is_some() {
            summary.suppressions_ignored += 1;
        }
        if !f.is_active() {
            summary.suppressed += 1;
            continue;
        }
        match f.severity {
            Severity::Error => summary.errors += 1,
            Severity::Warn => summary.warnings += 1,
            Severity::Note => summary.notes += 1,
        }
    }
    let parse_errors = project
        .units
        .iter()
        .flat_map(|u| {
            u.errors.iter().map(|m| ParseError {
                file: u.path.clone(),
                message: m.clone(),
            })
        })
        .collect();
    Report {
        summary,
        declaration: declaration.map(|d| d.path.clone()),
        config: None,
        fragment: false,
        changed_since: None,
        findings,
        skipped_tests,
        parse_errors,
        ignored_policy: Vec::new(),
        claims: None,
        claim_binding: None,
    }
}
