pub mod extract;
pub mod init;

use crate::project::display_path;
use serde::{Deserialize, Serialize};
use std::fmt;
use std::path::Path;

pub const SCHEMA: &str = "realism-gate.claims/v1";
pub const FILE_NAME: &str = "claims.yaml";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Shown,
    NotShown,
    Contradicted,
    NotCheckable,
}

impl Status {
    pub fn label(self) -> &'static str {
        match self {
            Status::Shown => "SHOWN",
            Status::NotShown => "NOT SHOWN",
            Status::Contradicted => "CONTRADICTED",
            Status::NotCheckable => "NOT CHECKABLE",
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Status::Shown => "shown",
            Status::NotShown => "not_shown",
            Status::Contradicted => "contradicted",
            Status::NotCheckable => "not_checkable",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Binding {
    Structured,
    Inferred,
}

impl Binding {
    pub fn as_str(self) -> &'static str {
        match self {
            Binding::Structured => "structured",
            Binding::Inferred => "inferred",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Shown,
    Incomplete,
    Contradicted,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Attacker {
    AnyUser,
    Role(String),
    Address(String),
}

impl Attacker {
    fn parse(text: &str) -> Result<Attacker, String> {
        let t = text.trim();
        if let Some(rest) = t.strip_prefix("role:") {
            let name = rest.trim();
            if name.is_empty() {
                return Err("attacker: `role:` needs a role name".to_string());
            }
            return Ok(Attacker::Role(name.to_string()));
        }
        if let Some(rest) = t.strip_prefix("address:") {
            let name = rest.trim();
            if name.is_empty() {
                return Err("attacker: `address:` needs an address".to_string());
            }
            return Ok(Attacker::Address(name.to_string()));
        }
        match t.to_ascii_lowercase().as_str() {
            "any-user" | "any_user" | "any user" | "unprivileged" | "anyone" => {
                Ok(Attacker::AnyUser)
            }
            _ if t.starts_with("0x") && t.len() >= 10 => Ok(Attacker::Address(t.to_string())),
            other => Err(format!(
                "attacker: `{other}` is not `any-user`, `role:<NAME>` or `address:<0x...>`"
            )),
        }
    }

    pub fn statement(&self) -> String {
        match self {
            Attacker::AnyUser => "any user, no role".to_string(),
            Attacker::Role(name) => format!("role:{name}"),
            Attacker::Address(a) => format!("address:{a}"),
        }
    }

    pub fn role(&self) -> Option<&str> {
        match self {
            Attacker::Role(name) => Some(name),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Impact {
    Drain,
    Freeze,
    Halt,
    Dos,
    MisAccounting,
    Other(String),
}

impl Impact {
    fn parse(text: &str) -> Result<Impact, String> {
        let t = text.trim();
        if let Some(rest) = t.strip_prefix("other:") {
            let free = rest.trim();
            if free.is_empty() {
                return Err("impact: `other:` needs text".to_string());
            }
            return Ok(Impact::Other(free.to_string()));
        }
        match t.to_ascii_lowercase().as_str() {
            "drain" | "theft" | "steal" => Ok(Impact::Drain),
            "freeze" | "locked" => Ok(Impact::Freeze),
            "halt" | "shutdown" => Ok(Impact::Halt),
            "dos" | "denial-of-service" => Ok(Impact::Dos),
            "mis-accounting" | "misaccounting" | "accounting" => Ok(Impact::MisAccounting),
            other => Err(format!(
                "impact: `{other}` is not drain, freeze, halt, dos, mis-accounting or `other:<text>`"
            )),
        }
    }

    pub fn statement(&self) -> String {
        match self {
            Impact::Drain => "drain".to_string(),
            Impact::Freeze => "freeze".to_string(),
            Impact::Halt => "halt".to_string(),
            Impact::Dos => "dos".to_string(),
            Impact::MisAccounting => "mis-accounting".to_string(),
            Impact::Other(text) => format!("other:{text}"),
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Claims {
    pub attacker: Option<Attacker>,
    pub impact: Option<Impact>,
    pub asset: Option<String>,
    pub amount: Option<String>,
    pub preconditions: Vec<String>,
    pub cited: Vec<String>,
    pub severity: Option<String>,
    pub fix: Option<String>,
}

impl Claims {
    pub fn parse(text: &str) -> Result<Claims, String> {
        let raw: Raw = serde_saphyr::from_str(text).map_err(|e| e.to_string())?;
        let raw = raw.flatten()?;
        if let Some(schema) = &raw.schema
            && schema.trim() != SCHEMA
        {
            return Err(format!(
                "schema: expected `{SCHEMA}`, found `{}`",
                schema.trim()
            ));
        }
        let mut out = Claims::default();
        if let Some(a) = &raw.attacker {
            out.attacker = Some(Attacker::parse(a)?);
        }
        if let Some(i) = &raw.impact {
            out.impact = Some(Impact::parse(i)?);
        }
        out.asset = non_empty(raw.asset, "asset")?;
        out.amount = non_empty(raw.amount, "amount")?;
        out.severity = non_empty(raw.severity, "severity")?;
        out.fix = non_empty(raw.fix, "fix")?;
        for p in raw.preconditions {
            out.preconditions.push(required(p, "preconditions")?);
        }
        for c in raw.cited {
            out.cited.push(required(c, "cited")?);
        }
        if out.is_empty() {
            return Err(format!(
                "no claims: name at least one of attacker, impact, asset, amount, preconditions, cited, fix (schema {SCHEMA})"
            ));
        }
        Ok(out)
    }

    pub fn is_empty(&self) -> bool {
        self.attacker.is_none()
            && self.impact.is_none()
            && self.asset.is_none()
            && self.amount.is_none()
            && self.preconditions.is_empty()
            && self.cited.is_empty()
            && self.severity.is_none()
            && self.fix.is_none()
    }

    pub fn rows(&self) -> Vec<RowClaim> {
        let mut out = Vec::new();
        if let Some(a) = &self.attacker {
            out.push(RowClaim {
                field: "attacker",
                claim: a.statement(),
            });
        }
        if let Some(i) = &self.impact {
            out.push(RowClaim {
                field: "impact",
                claim: i.statement(),
            });
        }
        if let Some(a) = &self.asset {
            out.push(RowClaim {
                field: "asset",
                claim: a.clone(),
            });
        }
        if let Some(a) = &self.amount {
            out.push(RowClaim {
                field: "amount",
                claim: a.clone(),
            });
        }
        if !self.preconditions.is_empty() {
            out.push(RowClaim {
                field: "preconditions",
                claim: self.preconditions.join("; "),
            });
        }
        if !self.cited.is_empty() {
            out.push(RowClaim {
                field: "cited",
                claim: self.cited.join(", "),
            });
        }
        if let Some(f) = &self.fix {
            out.push(RowClaim {
                field: "fix",
                claim: f.clone(),
            });
        }
        out
    }
}

#[derive(Debug, Clone)]
pub struct RowClaim {
    pub field: &'static str,
    pub claim: String,
}

fn required(value: String, field: &str) -> Result<String, String> {
    let trimmed = value.trim();
    if trimmed.is_empty() {
        return Err(format!("{field}: an empty entry"));
    }
    Ok(trimmed.to_string())
}

fn non_empty(value: Option<String>, field: &str) -> Result<Option<String>, String> {
    match value {
        None => Ok(None),
        Some(v) if v.trim().is_empty() => Err(format!("{field}: an empty value")),
        Some(v) => Ok(Some(v.trim().to_string())),
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct Row {
    pub field: &'static str,
    pub claim: String,
    pub evidence: String,
    pub status: Status,
}

#[derive(Debug, Clone, Serialize)]
pub struct Table {
    pub schema: &'static str,
    pub binding: Binding,
    pub source: String,
    pub outcome: Outcome,
    pub shown: usize,
    pub not_shown: usize,
    pub contradicted: usize,
    pub not_checkable: usize,
    pub rows: Vec<Row>,
}

impl Table {
    pub fn new(binding: Binding, source: String, rows: Vec<Row>) -> Table {
        let count = |s: Status| rows.iter().filter(|r| r.status == s).count();
        let shown = count(Status::Shown);
        let contradicted = count(Status::Contradicted);
        let not_checkable = count(Status::NotCheckable);
        let not_shown = count(Status::NotShown);
        let open_non_fix = rows
            .iter()
            .any(|r| r.field != "fix" && r.status != Status::Shown);
        let outcome = if contradicted > 0 {
            Outcome::Contradicted
        } else if binding == Binding::Inferred || open_non_fix || not_checkable > 0 {
            Outcome::Incomplete
        } else {
            Outcome::Shown
        };
        Table {
            schema: SCHEMA,
            binding,
            source,
            outcome,
            shown,
            not_shown,
            contradicted,
            not_checkable,
            rows,
        }
    }

    pub fn verdict(&self) -> String {
        match self.outcome {
            Outcome::Contradicted => format!(
                "CONTRADICTED  {} of {} claims are contradicted by the PoC",
                self.contradicted,
                self.rows.len()
            ),
            Outcome::Incomplete if self.binding == Binding::Inferred => {
                "INCOMPLETE  claims inferred".to_string()
            }
            Outcome::Incomplete => format!(
                "INCOMPLETE  {} shown, {} not shown, {} not checkable",
                self.shown, self.not_shown, self.not_checkable
            ),
            Outcome::Shown if self.not_shown > 0 => {
                "COMPLETE  every claim the PoC can show is shown; the fix was not run".to_string()
            }
            Outcome::Shown => "COMPLETE  every claim is shown by the PoC".to_string(),
        }
    }

    pub fn fails(&self) -> bool {
        self.outcome == Outcome::Contradicted || self.binding == Binding::Inferred
    }
}

#[derive(Debug, Clone)]
pub struct Loaded {
    pub claims: Claims,
    pub binding: Binding,
    pub source: String,
    pub text: Option<String>,
}

impl fmt::Display for Loaded {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.source)
    }
}

pub fn resolve(
    report: Option<&Path>,
    claims: Option<&Path>,
    base: &Path,
) -> Result<Option<Loaded>, String> {
    if let Some(path) = claims {
        let text = read(path)?;
        let parsed = Claims::parse(&text).map_err(|e| format!("{}: {e}", path.display()))?;
        // An explicit file still has to agree with a structured front-matter
        // block in the report it accompanies.
        if let Some(report) = report {
            let report_text = read(report)?;
            if let Some(block) = front_matter(&report_text)
                && let Ok(front_claims) = Claims::parse(block)
                && front_claims != parsed
            {
                return Err(format!(
                    "{} and the front matter of {} state different claims; remove one or make them agree",
                    path.display(),
                    report.display()
                ));
            }
        }
        return Ok(Some(Loaded {
            claims: parsed,
            binding: Binding::Structured,
            source: display_path(path, base),
            text: Some(text),
        }));
    }
    let Some(report) = report else {
        return Ok(None);
    };
    let text = read(report)?;
    let front = front_matter(&text);
    let dir = report.parent().unwrap_or(Path::new("."));
    let sibling = dir.join(FILE_NAME);
    if sibling.is_file() {
        let sibling_text = read(&sibling)?;
        let parsed =
            Claims::parse(&sibling_text).map_err(|e| format!("{}: {e}", sibling.display()))?;
        // A front-matter block that parses as claims must agree with the
        // sibling file. Picking one silently would let the same finding state
        // two different claim sets depending on which file a reader opens.
        if let Some(block) = front
            && let Ok(front_claims) = Claims::parse(block)
            && front_claims != parsed
        {
            return Err(format!(
                "{} and the front matter of {} state different claims; remove one or make them agree",
                sibling.display(),
                report.display()
            ));
        }
        return Ok(Some(Loaded {
            claims: parsed,
            binding: Binding::Structured,
            source: display_path(&sibling, base),
            text: Some(sibling_text),
        }));
    }
    if let Some(block) = front {
        let parsed =
            Claims::parse(block).map_err(|e| format!("{} front matter: {e}", report.display()))?;
        return Ok(Some(Loaded {
            claims: parsed,
            binding: Binding::Structured,
            source: format!("front matter of {}", display_path(report, base)),
            text: Some(block.to_string()),
        }));
    }
    Ok(Some(Loaded {
        claims: extract::inferred(&text),
        binding: Binding::Inferred,
        source: format!("{} (inferred)", display_path(report, base)),
        text: None,
    }))
}

fn read(path: &Path) -> Result<String, String> {
    crate::project::read_input(path).map_err(|e| e.to_string())
}

pub fn front_matter(text: &str) -> Option<&str> {
    let text = text.strip_prefix('\u{feff}').unwrap_or(text);
    let first_end = line_end(text)?;
    if text[..first_end].trim() != "---" {
        return None;
    }
    let mut offset = first_end + 1;
    let body_start = offset;
    while offset <= text.len() {
        let rest = &text[offset..];
        let Some(end) = line_end(rest) else { break };
        if rest[..end].trim() == "---" {
            return Some(&text[body_start..offset]);
        }
        offset += end + 1;
    }
    None
}

fn line_end(text: &str) -> Option<usize> {
    if text.is_empty() {
        return None;
    }
    Some(text.find('\n').unwrap_or(text.len()))
}

#[derive(Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Raw {
    #[serde(default)]
    schema: Option<String>,
    #[serde(default)]
    claims: Option<Box<Raw>>,
    #[serde(default)]
    attacker: Option<String>,
    #[serde(default)]
    impact: Option<String>,
    #[serde(default)]
    asset: Option<String>,
    #[serde(default)]
    amount: Option<String>,
    #[serde(default)]
    preconditions: Vec<String>,
    #[serde(default)]
    cited: Vec<String>,
    #[serde(default)]
    severity: Option<String>,
    #[serde(default)]
    fix: Option<String>,
}

impl Raw {
    fn flatten(self) -> Result<Raw, String> {
        let Some(inner) = self.claims else {
            return Ok(self);
        };
        let inner = inner.flatten()?;
        let merge = |field: &str,
                     outer: Option<String>,
                     inner: Option<String>|
         -> Result<Option<String>, String> {
            match (outer, inner) {
                (Some(_), Some(_)) => Err(format!(
                    "{field}: named both inside and outside the claims block"
                )),
                (outer, inner) => Ok(outer.or(inner)),
            }
        };
        let merge_list =
            |field: &str, outer: Vec<String>, inner: Vec<String>| -> Result<Vec<String>, String> {
                match (outer.is_empty(), inner.is_empty()) {
                    (false, false) => Err(format!(
                        "{field}: named both inside and outside the claims block"
                    )),
                    (true, _) => Ok(inner),
                    (false, true) => Ok(outer),
                }
            };
        Ok(Raw {
            schema: merge("schema", self.schema, inner.schema)?,
            claims: None,
            attacker: merge("attacker", self.attacker, inner.attacker)?,
            impact: merge("impact", self.impact, inner.impact)?,
            asset: merge("asset", self.asset, inner.asset)?,
            amount: merge("amount", self.amount, inner.amount)?,
            preconditions: merge_list("preconditions", self.preconditions, inner.preconditions)?,
            cited: merge_list("cited", self.cited, inner.cited)?,
            severity: merge("severity", self.severity, inner.severity)?,
            fix: merge("fix", self.fix, inner.fix)?,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_a_structured_block() {
        let c = Claims::parse(
            "schema: realism-gate.claims/v1\nattacker: any-user\nimpact: freeze\nasset: USDR\namount: capital-neutral\npreconditions:\n  - no privileged role\ncited:\n  - src/VaultEngine.sol:open\nseverity: high\nfix: restrict the vault\n",
        )
        .unwrap();
        assert_eq!(c.attacker, Some(Attacker::AnyUser));
        assert_eq!(c.impact, Some(Impact::Freeze));
        assert_eq!(c.cited, vec!["src/VaultEngine.sol:open"]);
        assert_eq!(c.preconditions, vec!["no privileged role"]);
        let fields: Vec<&str> = c.rows().iter().map(|r| r.field).collect();
        assert_eq!(
            fields,
            vec![
                "attacker",
                "impact",
                "asset",
                "amount",
                "preconditions",
                "cited",
                "fix"
            ]
        );
    }

    #[test]
    fn rejects_typos_and_unknown_values() {
        assert!(Claims::parse("attacer: any-user\n").is_err());
        assert!(Claims::parse("attacker: admin\n").is_err());
        assert!(Claims::parse("impact: destroy\n").is_err());
        assert!(Claims::parse("schema: realism-gate.claims/v2\nimpact: halt\n").is_err());
        assert!(Claims::parse("asset: \"\"\n").is_err());
        assert!(Claims::parse("# nothing here\n").is_err());
    }

    #[test]
    fn accepts_a_nested_claims_key() {
        let c = Claims::parse(
            "claims:\n  attacker: role:ADMIN\n  impact: other:PSM.sellStable reverts\n",
        )
        .unwrap();
        assert_eq!(c.attacker, Some(Attacker::Role("ADMIN".to_string())));
        assert_eq!(
            c.impact,
            Some(Impact::Other("PSM.sellStable reverts".to_string()))
        );
    }

    #[test]
    fn a_field_named_in_both_places_is_an_error() {
        let err =
            Claims::parse("attacker: any-user\nclaims:\n  attacker: role:admin\n").unwrap_err();
        assert!(err.contains("attacker") && err.contains("both"), "{err}");
        let err = Claims::parse(
            "preconditions:\n  - no role\nclaims:\n  preconditions:\n    - no oracle\n",
        )
        .unwrap_err();
        assert!(
            err.contains("preconditions") && err.contains("both"),
            "{err}"
        );
    }

    #[test]
    fn reads_front_matter() {
        let text = "---\nschema: realism-gate.claims/v1\nimpact: drain\n---\n\n# Finding\n";
        assert_eq!(
            front_matter(text).unwrap(),
            "schema: realism-gate.claims/v1\nimpact: drain\n"
        );
        assert!(front_matter("# no front matter\n").is_none());
        // An unclosed block is not front matter.
        assert!(front_matter("---\nimpact: drain\n").is_none());
        // A horizontal rule later in the body is not a block either.
        assert!(front_matter("text\n---\nmore\n").is_none());
    }

    // serde-saphyr (2.0.x, as locked) reads an empty document as the default
    // `Raw`, so an empty block is the same "no claims" error as a block that
    // names nothing. It must stay an error, not a panic and not an empty pass.
    #[test]
    fn an_empty_claims_file_is_refused_without_a_panic() {
        for text in ["", "\n", "# only a comment\n"] {
            let err = Claims::parse(text).unwrap_err();
            assert!(err.starts_with("no claims:"), "{text:?}: {err}");
        }
    }

    #[test]
    fn an_empty_front_matter_block_is_refused_without_a_panic() {
        let text = "---\n---\n\n# Finding\n";
        let block = front_matter(text).expect("an empty block is still a block");
        assert_eq!(block, "");
        let err = Claims::parse(block).unwrap_err();
        assert!(err.starts_with("no claims:"), "{err}");
    }

    #[test]
    fn the_outcome_follows_the_rows() {
        let row = |field, status| Row {
            field,
            claim: "c".to_string(),
            evidence: "e".to_string(),
            status,
        };
        let t = Table::new(
            Binding::Structured,
            "claims.yaml".to_string(),
            vec![row("attacker", Status::Shown), row("fix", Status::NotShown)],
        );
        assert_eq!(t.outcome, Outcome::Shown);
        assert!(!t.fails());
        assert!(t.verdict().contains("the fix was not run"));

        let t = Table::new(
            Binding::Structured,
            "claims.yaml".to_string(),
            vec![row("attacker", Status::Contradicted)],
        );
        assert!(t.fails());

        let t = Table::new(
            Binding::Inferred,
            "finding.md (inferred)".to_string(),
            vec![row("attacker", Status::NotCheckable)],
        );
        assert_eq!(t.verdict(), "INCOMPLETE  claims inferred");
        assert!(t.fails());
    }
}
