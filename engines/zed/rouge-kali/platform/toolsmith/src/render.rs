use crate::catalog::CatalogEntry;
use crate::probe::ProbeResult;
use serde_json::{json, Value};

pub fn tool_doc(entry: &CatalogEntry, probe: &ProbeResult) -> String {
    let mut s = String::new();
    s.push_str(&format!("# {} — {}\n\n", entry.name, entry.category));
    if probe.installed {
        s.push_str(&format!(
            "Installed: yes ({}) — version: {}\n\n",
            probe.path.as_deref().unwrap_or("?"),
            probe.version.as_deref().unwrap_or("unknown")
        ));
    } else {
        s.push_str(&format!("Installed: no (binary `{}` not found on PATH)\n\n", entry.binary));
    }
    if !entry.note.is_empty() {
        s.push_str(&format!("{}\n\n", entry.note));
    }
    if let Some(d) = &probe.description {
        s.push_str(&format!("man: {}\n\n", d));
    }
    if entry.gui {
        s.push_str(&format!(
            "> ⚠ GUI tool — drive it headless: `{}`\n\n",
            entry.headless.unwrap_or("(no headless mode documented)")
        ));
    }
    s.push_str("## Synopsis\n\n");
    match &probe.synopsis {
        Some(syn) => s.push_str(&format!("`{}`\n\n", syn)),
        None => s.push_str(&format!("`{} [options]`\n\n", entry.binary)),
    }
    s.push_str("## Key options\n\n");
    if !probe.installed {
        s.push_str("(install the tool to populate)\n\n");
    } else if probe.options.is_empty() {
        s.push_str("(no options could be scraped from the tool's help output)\n\n");
    } else {
        for o in &probe.options {
            s.push_str(&format!("- `{}`\n", o));
        }
        s.push('\n');
    }
    s.push_str("## Engagement phase\n\n");
    s.push_str(&format!("**{}** — {}\n\n", entry.phase, phase_hint(entry.phase)));
    s.push_str("## Example\n\n");
    let example = if !entry.example.is_empty() {
        Some(entry.example.to_string())
    } else if let Some(h) = entry.headless {
        Some(h.to_string())
    } else {
        probe.synopsis.clone()
    };
    match example {
        Some(x) => s.push_str(&format!("```\n{}\n```\n\n", x)),
        None => s.push_str("(none available)\n\n"),
    }
    s.push_str("## Pipeline\n\n");
    s.push_str("consumes: (none declared) → produces: (none declared) on the whiteboard; parser: none yet\n");
    s
}

pub fn phase_hint(phase: &str) -> &'static str {
    match phase {
        "recon" => "reach for it first, to map hosts, ports and services.",
        "web-fuzz" => "reach for it once a web service is found, to discover paths, params and vhosts.",
        "web-vuln" => "reach for it to check a known web target for vulnerabilities.",
        "web-exploit" => "reach for it when a specific injectable endpoint has been identified.",
        "web-proxy" => "reach for it to intercept and replay web traffic.",
        "credential" => "reach for it when credentials or hashes need guessing or cracking.",
        "exploit" => "reach for it once a vulnerable service or version is identified.",
        "post" => "reach for it after initial access, to enumerate and move laterally.",
        "reverse-engineering" => "reach for it to analyze a binary, firmware or app without source.",
        "forensics" => "reach for it to analyze captures, images and memory dumps.",
        _ => "use as the situation requires.",
    }
}

fn invocation_from_synopsis(entry: &CatalogEntry, probe: &ProbeResult) -> String {
    if let Some(syn) = &probe.synopsis {
        let first = syn.split_whitespace().next().unwrap_or("");
        let base = first.rsplit('/').next().unwrap_or("");
        if base == entry.binary {
            return syn.clone();
        }
    }
    format!("{} {{target}}", entry.binary)
}

pub fn registry_entry(entry: &CatalogEntry, probe: &ProbeResult) -> Value {
    let invocation = if entry.gui {
        entry.headless.map(str::to_string).unwrap_or_else(|| format!("{} {{target}}", entry.binary))
    } else if !entry.example.is_empty() {
        entry.example.to_string()
    } else {
        invocation_from_synopsis(entry, probe)
    };
    json!({
        "name": entry.name,
        "category": entry.category,
        "binary": entry.binary,
        "invocation": invocation,
        "output_format": "text",
        "parser": null,
        "produces": [],
        "consumes": [],
        "safe": entry.safe,
        "gui": entry.gui,
        "source": "toolsmith",
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::catalog;

    fn installed() -> ProbeResult {
        ProbeResult {
            installed: true,
            path: Some("/usr/bin/x".into()),
            version: Some("1.0".into()),
            help_text: String::new(),
            synopsis: Some("nmap [opts] {target}".into()),
            options: vec!["-sV probe".into(), "-p <ports>".into()],
            description: None,
        }
    }

    #[test]
    fn gui_doc_has_headless_callout() {
        let g = catalog::find("ghidra").unwrap();
        let d = tool_doc(g, &ProbeResult::default());
        assert!(d.contains("> ⚠ GUI tool — drive it headless:"));
        assert!(d.contains("analyzeHeadless"));
        assert!(d.contains("(install the tool to populate)"));
    }

    #[test]
    fn cli_doc_has_key_options() {
        let n = catalog::find("nmap").unwrap();
        let d = tool_doc(n, &installed());
        assert!(d.contains("## Key options"));
        assert!(d.contains("- `-sV probe`"));
        assert!(!d.contains("GUI tool"));
        assert!(d.contains("parser: none yet"));
    }

    #[test]
    fn registry_entry_serializes() {
        let v = registry_entry(catalog::find("burpsuite").unwrap(), &ProbeResult::default());
        let s = serde_json::to_string(&v).unwrap();
        let back: Value = serde_json::from_str(&s).unwrap();
        assert_eq!(back["name"], "burpsuite");
        assert_eq!(back["gui"], true);
        assert_eq!(back["source"], "toolsmith");
        assert!(back["parser"].is_null());
        assert!(back["invocation"].as_str().unwrap().contains("1337"));
        assert_eq!(back["produces"].as_array().unwrap().len(), 0);
    }
}
