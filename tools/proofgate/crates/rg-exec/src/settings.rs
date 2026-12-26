use crate::{VerifyError, display_path, normalized_key};
use std::collections::BTreeSet;
use std::path::{Component, Path};
use toml::Value;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Use {
    VerifyFix,
    Trace,
}

const NOT_TRACED: [&str; 6] = [
    "eth_rpc_url",
    "fork_block_number",
    "no_storage_caching",
    "rpc_endpoints",
    "fs_permissions",
    "always_use_create_2_factory",
];

enum Setting {
    Flag,
    Number,
    Word,
    Version,
    Path,
    Paths,
    Text,
    Texts,
    Reads,
    Limits,
}

const SETTINGS: [(&str, Setting); 41] = [
    ("src", Setting::Path),
    ("test", Setting::Path),
    ("script", Setting::Path),
    ("libs", Setting::Paths),
    ("remappings", Setting::Texts),
    ("libraries", Setting::Texts),
    ("solc", Setting::Version),
    ("solc_version", Setting::Version),
    ("auto_detect_solc", Setting::Flag),
    ("evm_version", Setting::Word),
    ("optimizer", Setting::Flag),
    ("optimizer_runs", Setting::Number),
    ("via_ir", Setting::Flag),
    ("use_literal_content", Setting::Flag),
    ("bytecode_hash", Setting::Word),
    ("cbor_metadata", Setting::Flag),
    ("isolate", Setting::Flag),
    ("allow_internal_expect_revert", Setting::Flag),
    ("always_use_create_2_factory", Setting::Flag),
    ("sender", Setting::Number),
    ("tx_origin", Setting::Number),
    ("initial_balance", Setting::Number),
    ("chain_id", Setting::Number),
    ("gas_limit", Setting::Number),
    ("gas_price", Setting::Number),
    ("disable_block_gas_limit", Setting::Flag),
    ("code_size_limit", Setting::Number),
    ("memory_limit", Setting::Number),
    ("block_number", Setting::Number),
    ("block_timestamp", Setting::Number),
    ("block_gas_limit", Setting::Number),
    ("block_base_fee_per_gas", Setting::Number),
    ("block_coinbase", Setting::Number),
    ("block_difficulty", Setting::Number),
    ("block_prevrandao", Setting::Number),
    ("eth_rpc_url", Setting::Text),
    ("fork_block_number", Setting::Number),
    ("no_storage_caching", Setting::Flag),
    ("fs_permissions", Setting::Reads),
    ("fuzz", Setting::Limits),
    ("invariant", Setting::Limits),
];

const SILENT: [&str; 8] = [
    "out",
    "cache",
    "cache_path",
    "fmt",
    "doc",
    "lint",
    "etherscan",
    "gas_reports",
];

pub(crate) fn settings(config: Option<&Value>, usage: Use) -> (String, BTreeSet<String>) {
    let mut out = String::new();
    let mut ignored = BTreeSet::new();
    let empty = toml::Table::new();
    let top = config.and_then(Value::as_table).unwrap_or(&empty);
    let profiles = top
        .get("profile")
        .and_then(Value::as_table)
        .unwrap_or(&empty);
    if !profiles.contains_key("default") {
        out.push_str("[profile.default]\n");
    }
    for (name, body) in profiles {
        let (Some(body), true) = (body.as_table(), is_word(name)) else {
            ignored.insert(format!("profile.{name}"));
            continue;
        };
        let prefix = match name.as_str() {
            "default" => String::new(),
            other => format!("profile.{other}."),
        };
        // A profile is kept even when nothing in it is: a `forge-config:`
        // comment may name it.
        out.push_str(&format!("[profile.{name}]\n"));
        table(
            body,
            &format!("profile.{name}"),
            &prefix,
            usage,
            &mut out,
            &mut ignored,
        );
    }
    for (key, value) in top {
        match (key.as_str(), value.as_table()) {
            ("profile", _) => {}
            ("rpc_endpoints", Some(urls)) if usage == Use::VerifyFix => {
                out.push_str("[rpc_endpoints]\n");
                for (name, url) in urls {
                    match (is_word(name), scalar(&Setting::Text, url)) {
                        (true, Some(url)) => out.push_str(&format!("{name} = {url}\n")),
                        _ => {
                            ignored.insert(format!("rpc_endpoints.{name}"));
                        }
                    }
                }
            }
            ("fuzz" | "invariant", Some(body)) => {
                limits(body, key, key, &mut out, &mut ignored);
            }
            _ => ignore(key, "", &mut ignored),
        }
    }
    (out, ignored)
}

pub(crate) fn with_optimizer(written: &str) -> Option<String> {
    const HEADER: &str = "[profile.default]\n";
    let config: Value = toml::from_str(written).ok()?;
    let profile = config.get("profile")?.get("default")?;
    let chosen = profile.get("optimizer").is_some() || profile.get("optimizer_runs").is_some();
    (!chosen).then(|| written.replacen(HEADER, &format!("{HEADER}optimizer = true\n"), 1))
}

fn ignore(key: &str, prefix: &str, ignored: &mut BTreeSet<String>) {
    if !SILENT.contains(&key) {
        ignored.insert(format!("{prefix}{key}"));
    }
}

fn table(
    body: &toml::Table,
    path: &str,
    prefix: &str,
    usage: Use,
    out: &mut String,
    ignored: &mut BTreeSet<String>,
) {
    let mut tables = String::new();
    for (key, value) in body {
        // Foundry accepts several spellings of a key, `viaIR` among them.
        let known = SETTINGS
            .iter()
            .find(|(name, _)| normalized_key(name) == normalized_key(key))
            .filter(|(name, _)| usage == Use::VerifyFix || !NOT_TRACED.contains(name));
        match known {
            Some((name, Setting::Limits)) if value.is_table() => {
                let body = value.as_table().expect("checked above");
                let shown = format!("{prefix}{name}");
                limits(
                    body,
                    &format!("{path}.{name}"),
                    &shown,
                    &mut tables,
                    ignored,
                );
            }
            Some((name, kind)) => match scalar(kind, value) {
                Some(value) => out.push_str(&format!("{name} = {value}\n")),
                None => ignore(key, prefix, ignored),
            },
            // Off is the default, so only another value is worth a line.
            None if key == "ffi" && value.as_bool() == Some(false) => {}
            None => ignore(key, prefix, ignored),
        }
    }
    out.push_str(&tables);
}

fn limits(
    body: &toml::Table,
    path: &str,
    shown: &str,
    out: &mut String,
    ignored: &mut BTreeSet<String>,
) {
    out.push_str(&format!("[{path}]\n"));
    for (key, value) in body {
        let kept = scalar(&Setting::Flag, value).or_else(|| scalar(&Setting::Number, value));
        match kept {
            Some(value) if is_word(key) => out.push_str(&format!("{key} = {value}\n")),
            _ => {
                ignored.insert(format!("{shown}.{key}"));
            }
        }
    }
}

fn scalar(kind: &Setting, value: &Value) -> Option<String> {
    // A JSON string without control characters is also a TOML basic string.
    let quote = |s: &str| serde_json::to_string(s).ok();
    let text = |v: &Value| {
        let s = v.as_str()?;
        (s.len() <= 1000 && !s.chars().any(char::is_control)).then(|| s.to_string())
    };
    let path = |v: &Value| text(v).filter(|s| is_inside(s));
    let list = |each: &dyn Fn(&Value) -> Option<String>| {
        let items: Option<Vec<String>> =
            value.as_array()?.iter().map(|v| quote(&each(v)?)).collect();
        Some(format!("[{}]", items?.join(", ")))
    };
    match kind {
        Setting::Flag => value.as_bool().map(|b| b.to_string()),
        Setting::Number => match value.as_integer() {
            Some(n) => Some(n.to_string()),
            None => value.as_str().filter(|s| is_word(s)).and_then(quote),
        },
        Setting::Word => value.as_str().filter(|s| is_word(s)).and_then(quote),
        Setting::Version => value.as_str().filter(|s| is_version(s)).and_then(quote),
        Setting::Path => quote(&path(value)?),
        Setting::Paths => list(&path),
        Setting::Text => quote(&text(value)?),
        Setting::Texts => list(&text),
        Setting::Reads => {
            let entry = |v: &Value| {
                let path = quote(&text(v.get("path")?)?)?;
                (v.get("access")?.as_str()? == "read")
                    .then(|| format!("{{ access = \"read\", path = {path} }}"))
            };
            let entries: Option<Vec<String>> = value.as_array()?.iter().map(entry).collect();
            Some(format!("[{}]", entries?.join(", ")))
        }
        Setting::Limits => None,
    }
}

fn is_word(text: &str) -> bool {
    let plain = |b: u8| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-');
    !text.is_empty() && text.len() <= 80 && text.bytes().all(plain)
}

fn is_inside(text: &str) -> bool {
    !text.contains(['\\', ':'])
        && Path::new(text)
            .components()
            .all(|c| matches!(c, Component::Normal(_) | Component::CurDir))
}

fn is_version(text: &str) -> bool {
    let parts: Vec<&str> = text.split('.').collect();
    let number = |p: &&str| (1..=3).contains(&p.len()) && p.bytes().all(|b| b.is_ascii_digit());
    parts.len() == 3 && parts.iter().all(number)
}

pub(crate) fn refuse_inline_config(root: &Path, what: &str, usage: Use) -> Result<(), VerifyError> {
    const PREFIX: &str = "forge-config:";
    let fail = |path: &Path, e: std::io::Error| VerifyError(format!("{}: {e}", display_path(path)));
    let mut dirs = vec![root.to_path_buf()];
    while let Some(dir) = dirs.pop() {
        for entry in std::fs::read_dir(&dir).map_err(|e| fail(&dir, e))? {
            let entry = entry.map_err(|e| fail(&dir, e))?;
            let path = entry.path();
            let kind = entry.file_type().map_err(|e| fail(&path, e))?;
            if kind.is_dir() {
                dirs.push(path);
                continue;
            }
            if !kind.is_file() {
                continue;
            }
            let bytes = std::fs::read(&path).map_err(|e| fail(&path, e))?;
            if !bytes.windows(PREFIX.len()).any(|w| w == PREFIX.as_bytes()) {
                continue;
            }
            for (number, line) in String::from_utf8_lossy(&bytes).split('\n').enumerate() {
                if let Some((_, setting)) = line.split_once(PREFIX)
                    && !is_limit(setting, usage)
                {
                    let shown = path.strip_prefix(root).unwrap_or(&path);
                    let accepted = match usage {
                        Use::VerifyFix => {
                            "verify-fix accepts fuzz and invariant limits, isolate, \
                             allow_internal_expect_revert and evm_version there"
                        }
                        Use::Trace => "trace accepts only fuzz and invariant limits there",
                    };
                    return Err(VerifyError(format!(
                        "{what}: {}:{}: a `{PREFIX}` comment changes how the PoC is run. \
                         {accepted}; remove it and run again",
                        shown.to_string_lossy().replace('\\', "/").escape_debug(),
                        number + 1,
                    )));
                }
            }
        }
    }
    Ok(())
}

fn is_limit(text: &str, usage: Use) -> bool {
    let text = text.trim();
    let text = text.strip_suffix("*/").unwrap_or(text).trim();
    let Some((key, value)) = text.split_once('=') else {
        return false;
    };
    let value = value.trim();
    let flag = matches!(value, "true" | "false");
    let number = !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit() || b == b'_');
    let quoted = value.strip_prefix('"').and_then(|v| v.strip_suffix('"'));
    let key = key.trim().replace('-', "_");
    let parts: Vec<&str> = key.split('.').collect();
    match parts.as_slice() {
        [profile, "fuzz" | "invariant", name] => {
            is_word(profile) && is_word(name) && (flag || number)
        }
        _ if usage == Use::Trace => false,
        [profile, "isolate" | "allow_internal_expect_revert"] => is_word(profile) && flag,
        [profile, "evm_version"] => is_word(profile) && quoted.is_some_and(is_word),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn written(config: &str) -> (Value, Vec<String>) {
        let (text, ignored) = settings(Some(&toml::from_str(config).unwrap()), Use::VerifyFix);
        let value = toml::from_str(&text).unwrap_or_else(|e| panic!("{e}: {text}"));
        (value, ignored.into_iter().collect())
    }

    fn empty() -> Value {
        toml::from_str("[profile.default]").unwrap()
    }

    #[test]
    fn a_setting_that_is_not_what_it_should_be_is_left_out() {
        for line in [
            "src = \"../elsewhere\"",
            "src = \"/etc\"",
            "src = \"C:/x\"",
            "libs = [\"lib\", \"../../x\"]",
            "solc = \"latest\"",
            "solc = \"0.8\"",
            "solc = \"solc\"",
            "solc = { path = \"x\" }",
            "optimizer = \"yes\"",
            "evm_version = \"cancun\\nx = true\"",
            "remappings = [\"a=b\\nx = true\"]",
            "fs_permissions = [{ access = \"read-write\", path = \".\" }]",
            "something_new = true",
            "ffi = true",
        ] {
            let (config, ignored) = written(&format!("[profile.default]\n{line}"));
            assert_eq!(config, empty(), "{line}");
            assert_eq!(ignored.len(), 1, "{line}");
        }
        let off = written("[profile.default]\nffi = false");
        assert_eq!(off, (empty(), vec![]));
        assert_eq!(settings(None, Use::VerifyFix).0, "[profile.default]\n");
    }

    #[test]
    fn a_listed_setting_keeps_its_value() {
        let text = r#"
            [profile.default]
            src = "contracts"
            libs = ["lib", "./vendor/deps"]
            remappings = ["@oz/=lib/oz/", "q=a\"b"]
            solc = "0.8.30"
            optimizer_runs = 200
            sender = "0x00000000000000000000000000000000000a11ce"
            gas_limit = "18446744073709551615"
            fs_permissions = [{ access = "read", path = "./x" }]
            [profile.default.invariant]
            depth = 3
            fail_on_revert = true
            [profile.ci]
            [fuzz]
            seed = "0x1"
            [rpc_endpoints]
            main-net = "https://example.invalid"
        "#;
        let (config, ignored) = written(text);
        assert_eq!(config, toml::from_str::<Value>(text).unwrap());
        assert_eq!(ignored, [""; 0]);
    }

    #[test]
    fn the_optimizer_is_only_added_to_a_default_profile_that_leaves_it_open() {
        let added = |config: &str| {
            let config: Value = toml::from_str(config).unwrap();
            let text = with_optimizer(&settings(Some(&config), Use::Trace).0)?;
            Some(toml::from_str::<Value>(&text).unwrap())
        };
        let expected = |text: &str| Some(toml::from_str::<Value>(text).unwrap());
        assert_eq!(
            added("[profile.ci]\noptimizer = false\n[profile.default.fuzz]\nruns = 5"),
            expected(
                "[profile.ci]\noptimizer = false\n[profile.default]\noptimizer = true\n[profile.default.fuzz]\nruns = 5"
            )
        );
        assert_eq!(
            added("[fuzz]\nruns = 5"),
            expected("[profile.default]\noptimizer = true\n[fuzz]\nruns = 5")
        );
        for chosen in ["optimizer = false", "optimizer = true", "optimizerRuns = 1"] {
            assert_eq!(added(&format!("[profile.default]\n{chosen}")), None);
        }
    }

    #[test]
    fn a_name_cannot_write_toml() {
        let (config, ignored) = written(
            "[profile.\"x]\\nffi = true\\n[y\"]\n[profile.default.fuzz]\n\"a = 1\\nb\" = 2\n[rpc_endpoints]\n\"a = 1\\nb\" = \"u\"\n",
        );
        let kept = "[profile.default.fuzz]\n[rpc_endpoints]\n";
        assert_eq!(config, toml::from_str::<Value>(kept).unwrap());
        assert_eq!(ignored.len(), 3);
    }

    #[test]
    fn comments_may_set_limits_only() {
        for ok in [
            " default.fuzz.runs = 500",
            " default.fuzz.runs = 500\r",
            " ci.invariant.fail-on-revert = true */",
            " default.isolate = true",
            " default.evm_version = \"cancun\"",
        ] {
            assert!(is_limit(ok, Use::VerifyFix), "{ok}");
        }
        for bad in [
            " default.ffi = true",
            " default.fuzz.runs = 1\", x = 2",
            " default.fuzz.failure_persist_dir = \"/out\"",
            " default.\"fuzz\".runs = 1",
            " default.fuzz = { runs = 1 }",
            " default.evm_version = \"a\" \"b\"",
            " default.solc = \"0.8.30\"",
            " default.fuzz.runs = 1 forge-config: default.ffi = true",
            "",
        ] {
            assert!(!is_limit(bad, Use::VerifyFix), "{bad}");
            assert!(!is_limit(bad, Use::Trace), "{bad}");
        }
    }
}
