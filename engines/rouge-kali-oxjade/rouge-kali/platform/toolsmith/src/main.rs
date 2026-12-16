mod catalog;
mod parse;
mod probe;
mod render;

use anyhow::{Context, Result};
use catalog::{CatalogEntry, CATALOG};
use clap::{Parser, Subcommand};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::PathBuf;

#[derive(Parser)]
#[command(name = "toolsmith", about = "Generate per-tool skill docs and registry entries from installed tools")]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}

#[derive(Subcommand)]
enum Cmd {
    /// Probe catalog tools and write docs + registry
    Scan {
        #[arg(long, default_value = "./generated-tools")]
        out: PathBuf,
        #[arg(long, default_value = "./registry.generated.json")]
        registry: PathBuf,
        /// Per-command timeout in seconds
        #[arg(long, default_value_t = 8)]
        timeout: u64,
        /// Also emit minimal "misc" entries for executables on PATH not in the catalog
        #[arg(long)]
        discover: bool,
    },
    /// Print the built-in catalog
    List,
}

fn main() -> Result<()> {
    match Cli::parse().cmd {
        Cmd::List => list(),
        Cmd::Scan { out, registry, timeout, discover } => scan(out, registry, timeout, discover),
    }
}

fn list() -> Result<()> {
    println!("{:<24} {:<20} {}", "NAME", "CATEGORY", "GUI");
    for c in CATALOG {
        println!("{:<24} {:<20} {}", c.name, c.category, if c.gui { "yes" } else { "no" });
    }
    Ok(())
}

fn leak(s: String) -> &'static str {
    Box::leak(s.into_boxed_str())
}

fn safe_file_name(n: &str) -> String {
    n.chars().map(|c| if c.is_ascii_alphanumeric() || "-_.".contains(c) { c } else { '_' }).collect()
}

fn scan(out: PathBuf, registry: PathBuf, timeout: u64, discover: bool) -> Result<()> {
    fs::create_dir_all(&out).with_context(|| format!("creating {}", out.display()))?;
    let mut entries: Vec<Value> = Vec::new();
    // (category, name, installed)
    let mut index: Vec<(String, String, bool)> = Vec::new();
    let (mut inst, mut miss) = (0usize, 0usize);

    for c in CATALOG {
        let p = probe::probe(c.binary, timeout);
        fs::write(out.join(format!("{}.md", safe_file_name(c.name))), render::tool_doc(c, &p))?;
        if p.installed {
            inst += 1;
            entries.push(render::registry_entry(c, &p));
        } else {
            miss += 1;
        }
        index.push((c.category.to_string(), c.name.to_string(), p.installed));
    }

    let mut disc = 0usize;
    if discover {
        let known: BTreeSet<&str> = CATALOG.iter().flat_map(|c| [c.name, c.binary]).collect();
        let mut seen = BTreeSet::new();
        if let Some(path) = std::env::var_os("PATH") {
            for dir in std::env::split_paths(&path) {
                let Ok(rd) = fs::read_dir(&dir) else { continue };
                for ent in rd.flatten() {
                    let name = ent.file_name().to_string_lossy().into_owned();
                    if known.contains(name.as_str()) || !seen.insert(name.clone()) {
                        continue;
                    }
                    let full = ent.path();
                    if !probe::is_exec(&full) {
                        continue;
                    }
                    // Discovered binaries are NOT executed: unknown tools may be unsafe to run.
                    let entry: CatalogEntry = CatalogEntry {
                        name: leak(name.clone()),
                        binary: leak(name.clone()),
                        category: "misc",
                        gui: false,
                        headless: None,
                        phase: "misc",
                        safe: false,
                        note: "Discovered on PATH; not in the built-in catalog and not executed during scan.",
                        example: "",
                    };
                    let p = probe::ProbeResult {
                        installed: true,
                        path: Some(full.to_string_lossy().into_owned()),
                        ..Default::default()
                    };
                    fs::write(out.join(format!("{}.md", safe_file_name(&name))), render::tool_doc(&entry, &p))?;
                    entries.push(render::registry_entry(&entry, &p));
                    index.push(("misc".into(), name, true));
                    disc += 1;
                }
            }
        }
    }

    write_index(&out, &index)?;
    write_registry(&registry, entries)?;

    println!("toolsmith scan complete");
    println!("  catalog tools: {} installed, {} missing", inst, miss);
    if discover {
        println!("  discovered (misc): {}", disc);
    }
    println!("  docs:     {}", out.display());
    println!("  registry: {}", registry.display());
    Ok(())
}

fn write_index(out: &std::path::Path, index: &[(String, String, bool)]) -> Result<()> {
    let mut groups: BTreeMap<&str, Vec<(&str, bool)>> = BTreeMap::new();
    for (c, n, i) in index {
        groups.entry(c).or_default().push((n, *i));
    }
    let mut s = String::from("# Tool index\n\n");
    for (cat, tools) in groups {
        s.push_str(&format!("## {}\n\n", cat));
        for (label, want) in [("Installed", true), ("Missing", false)] {
            let names: Vec<_> = tools.iter().filter(|t| t.1 == want).collect();
            if names.is_empty() {
                continue;
            }
            s.push_str(&format!("**{}**\n\n", label));
            for (n, _) in names {
                s.push_str(&format!("- [{}]({}.md)\n", n, safe_file_name(n)));
            }
            s.push('\n');
        }
    }
    fs::write(out.join("INDEX.md"), s)?;
    Ok(())
}

fn write_registry(path: &std::path::Path, new: Vec<Value>) -> Result<()> {
    let mut merged: Vec<Value> = Vec::new();
    if let Ok(txt) = fs::read_to_string(path) {
        if let Ok(v) = serde_json::from_str::<Value>(&txt) {
            if let Some(a) = v.get("tools").and_then(|t| t.as_array()) {
                merged = a.clone();
            }
        }
    }
    for e in new {
        let name = e["name"].clone();
        if let Some(slot) = merged.iter_mut().find(|x| x["name"] == name) {
            *slot = e;
        } else {
            merged.push(e);
        }
    }
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent)?;
        }
    }
    fs::write(path, serde_json::to_string_pretty(&json!({ "tools": merged }))? + "\n")?;
    Ok(())
}
