use crate::project_copy::copy_project;
use crate::settings::{self, Use};
use crate::trace::{Artifact, Report, clean, read};
use crate::{
    FORGE_STDERR_CAP, FORGE_STDOUT_CAP, TempDirs, VerifyError, display_path, forge_command,
    forge_program, new_temp_dir, read_config, refuse_dotenv, spawn_with_retry, wait_forge,
};
use std::ffi::OsString;
use std::path::{Component, Path, PathBuf};
use std::process::Stdio;
use std::time::Duration;

pub const FORGE_VERSION: &str = "1.5.1";
pub const DEFAULT_IMAGE: &str = "realism-gate-trace:1.5.1";
pub const DOCKERFILE: &str = include_str!("../trace.Dockerfile");

const RUN_SECONDS: u64 = 600;
const GRACE_SECONDS: u64 = 60;

const MAX_ARTIFACT_BYTES: u64 = 16 * 1024 * 1024;
const MAX_ARTIFACTS_BYTES: u64 = 512 * 1024 * 1024;
const MAX_ARTIFACTS: usize = 20_000;

#[derive(Debug, Clone)]
pub struct TraceRequest {
    pub poc: PathBuf,
    pub match_test: Option<String>,
    pub root: PathBuf,
    pub engine: PathBuf,
    pub image: String,
}

#[derive(Debug, Clone)]
pub struct TraceRun {
    pub report: Report,
    pub optimizer_turned_on: bool,
    pub ignored_settings: Vec<String>,
}

pub fn trace(req: &TraceRequest) -> Result<TraceRun, VerifyError> {
    // The copy and config helpers are shared with verify-fix and name it.
    trace_inner(req).map_err(|e| VerifyError(e.0.replace("verify-fix", "trace")))
}

fn trace_inner(req: &TraceRequest) -> Result<TraceRun, VerifyError> {
    let poc = poc_path(&req.poc, &req.root)?;
    let engine = forge_program(&req.engine)?;
    if req.image.is_empty() || req.image.starts_with('-') {
        return Err(VerifyError(format!("`{}` is not an image name", req.image)));
    }
    let config = read_config(&req.root.join("foundry.toml"))?;
    let (config, ignored) = settings::settings(config.as_ref(), Use::Trace);

    let mut temps = TempDirs::default();
    let project = temps.push(new_temp_dir()?);
    copy_project(&req.root, &project)?;
    refuse_dotenv(&project, "the copied project")?;
    settings::refuse_inline_config(&project, "the copied project", Use::Trace)?;
    let config_path = project.join("foundry.toml");
    let write_config = |config: &str| {
        std::fs::write(&config_path, config)
            .map_err(|e| VerifyError(format!("{}: {e}", display_path(&config_path))))
    };
    write_config(&config)?;
    check_version(&engine, &req.image)?;

    let out = temps.push(new_temp_dir()?);
    let first = run_poc(&engine, req, &project, &out, &poc)?;
    // Forge turned the optimizer on by default before 1.0, and code written
    // then may not compile without it.
    let retry = settings::with_optimizer(&config).filter(|_| is_stack_too_deep(&first));
    let optimizer_turned_on = retry.is_some();
    let (out, output) = match retry {
        None => (out, first),
        Some(config) => {
            write_config(&config)?;
            let out = temps.push(new_temp_dir()?);
            let second = run_poc(&engine, req, &project, &out, &poc)?;
            (out, second)
        }
    };
    let stdout = String::from_utf8_lossy(&output.stdout);
    let artifacts = artifacts(&out)?;
    let report = read(&stdout, &artifacts, &poc).map_err(|reason| {
        VerifyError(format!(
            "there is no trace to read ({reason}). forge said:\n{}{}",
            said(&stdout, &output.stderr),
            hint(&stdout, &output.stderr)
        ))
    })?;
    Ok(TraceRun {
        report,
        optimizer_turned_on,
        ignored_settings: ignored.iter().map(|key| clean(key)).collect(),
    })
}

fn is_stack_too_deep(output: &crate::ForgeOutput) -> bool {
    let text = [&output.stdout[..], &output.stderr[..]].concat();
    let text = String::from_utf8_lossy(&text).to_ascii_lowercase();
    !output.status.success()
        && text.contains("compiler run failed")
        && text.contains("stack too deep")
}

fn run_poc(
    engine: &Path,
    req: &TraceRequest,
    project: &Path,
    out: &Path,
    poc: &str,
) -> Result<crate::ForgeOutput, VerifyError> {
    let name = format!(
        "{}-run",
        out.file_name().unwrap_or_default().to_string_lossy()
    );
    let mut cmd = forge_command(engine);
    cmd.args(run_args(&name, project, out, &req.image, user_of(out))?);
    cmd.args(forge_args(poc, req.match_test.as_deref()));
    let output = run(&mut cmd, engine, RUN_SECONDS + GRACE_SECONDS).inspect_err(|_| {
        // Killing the client does not stop the container.
        let _ = forge_command(engine)
            .args(["rm", "-f", &name])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    })?;
    if output.status.code() == Some(124) {
        return Err(VerifyError(format!(
            "forge did not finish within {RUN_SECONDS} seconds; it was stopped and there is no result"
        )));
    }
    Ok(output)
}

fn run_args(
    name: &str,
    project: &Path,
    out: &Path,
    image: &str,
    user: Option<String>,
) -> Result<Vec<OsString>, VerifyError> {
    let mount = |source: &Path, target: &str| -> Result<OsString, VerifyError> {
        let source = source.to_str().filter(|s| !s.contains([',', '"', '\n']));
        let source = source.ok_or_else(|| {
            VerifyError(
                "the temp directory's path cannot be mounted; set TMPDIR to a plain one".into(),
            )
        })?;
        Ok(format!("type=bind,source={source},target={target}").into())
    };
    let mut project = mount(project, "/project")?;
    project.push(",readonly");
    let mut args: Vec<OsString> = [
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=512",
        "--memory=4g",
        "--memory-swap=4g",
        "--cpus=2",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=1g",
        "--env=HOME=/tmp",
        "--env=FOUNDRY_PROFILE=default",
        "--workdir=/project",
        "--entrypoint=timeout",
    ]
    .map(OsString::from)
    .to_vec();
    args.push(format!("--name={name}").into());
    if let Some(user) = user {
        args.push(format!("--user={user}").into());
    }
    args.push("--mount".into());
    args.push(project);
    args.push("--mount".into());
    args.push(mount(out, "/out")?);
    args.push(image.into());
    Ok(args)
}

fn forge_args(poc: &str, match_test: Option<&str>) -> Vec<String> {
    let mut args: Vec<String> = [
        "--kill-after=10",
        &RUN_SECONDS.to_string(),
        "forge",
        "test",
        "--json",
        "-vvvv",
        "--offline",
        "--out=/out",
        "--cache-path=/tmp/cache",
    ]
    .map(String::from)
    .to_vec();
    args.push(format!("--match-path={poc}"));
    if let Some(name) = match_test {
        args.push(format!("--match-test={name}"));
    }
    args
}

#[cfg(unix)]
fn user_of(dir: &Path) -> Option<String> {
    use std::os::unix::fs::MetadataExt;
    let meta = std::fs::metadata(dir).ok()?;
    Some(format!("{}:{}", meta.uid(), meta.gid()))
}

#[cfg(not(unix))]
fn user_of(_: &Path) -> Option<String> {
    None
}

fn run(
    cmd: &mut std::process::Command,
    engine: &Path,
    seconds: u64,
) -> Result<crate::ForgeOutput, VerifyError> {
    cmd.stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = spawn_with_retry(cmd).map_err(|e| {
        VerifyError(format!(
            "could not run {}: {e}. trace runs a PoC only in a container, so it needs Docker, or --engine podman.",
            engine.display()
        ))
    })?;
    wait_forge(
        &mut child,
        Duration::from_secs(seconds),
        FORGE_STDOUT_CAP,
        FORGE_STDERR_CAP,
    )
}

fn check_version(engine: &Path, image: &str) -> Result<(), VerifyError> {
    let mut cmd = forge_command(engine);
    cmd.args([
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--entrypoint=forge",
        image,
        "--version",
    ]);
    let output = run(&mut cmd, engine, GRACE_SECONDS)?;
    let stdout = String::from_utf8_lossy(&output.stdout);
    if !output.status.success() {
        return Err(VerifyError(format!(
            "could not start the image `{image}`:\n{}\nBuild it with:\n  \
             realism-gate trace --print-dockerfile | docker build -t {DEFAULT_IMAGE} -",
            said("", &output.stderr)
        )));
    }
    let version = stdout
        .lines()
        .find_map(|l| l.split_once("Version: "))
        .map(|(_, v)| v.trim());
    let supported = version.is_some_and(|v| {
        v.strip_prefix(FORGE_VERSION)
            .is_some_and(|rest| rest.is_empty() || rest.starts_with(['-', '+', ' ']))
    });
    if supported {
        return Ok(());
    }
    Err(VerifyError(format!(
        "the image `{image}` has forge {}; trace reads forge {FORGE_VERSION} only, because the \
         trace format and the cheatcode list change between versions",
        clean(version.unwrap_or("of an unknown version"))
    )))
}

fn said(stdout: &str, stderr: &[u8]) -> String {
    format!("{}\n{stdout}", String::from_utf8_lossy(stderr))
        .lines()
        .filter(|l| !l.trim().is_empty())
        .take(12)
        .map(|l| format!("  {}", clean(l)))
        .collect::<Vec<_>>()
        .join("\n")
}

fn hint(stdout: &str, stderr: &[u8]) -> &'static str {
    let stderr = String::from_utf8_lossy(stderr);
    let says = |text: &str| stdout.contains(text) || stderr.contains(text);
    if says("No solc version installed") || says("can't install missing solc") {
        "\nThe image may lack this project's compiler. Rebuild it with --build-arg SOLC=\"<version>\"; \
         see docs/trace.md."
    } else {
        ""
    }
}

fn poc_path(poc: &Path, root: &Path) -> Result<String, VerifyError> {
    let bad = |why: &str| VerifyError(format!("{}: {why}", display_path(poc)));
    let relative = if poc.is_absolute() {
        let root = std::path::absolute(root).map_err(|e| bad(&e.to_string()))?;
        poc.strip_prefix(root)
            .map_err(|_| bad("not inside the project in --root"))?
            .to_path_buf()
    } else {
        poc.to_path_buf()
    };
    if !root.join(&relative).is_file() {
        return Err(bad("no such file in the project"));
    }
    let mut parts = Vec::new();
    for part in relative.components() {
        match part {
            Component::CurDir => {}
            Component::Normal(p) => {
                parts.push(p.to_str().ok_or_else(|| bad("not a UTF-8 path"))?);
            }
            _ => return Err(bad("not inside the project in --root")),
        }
    }
    let path = parts.join("/");
    if path.contains(['*', '?', '[', ']', '{', '}', '!', '\\']) {
        return Err(bad("forge reads this name as a pattern; rename the file"));
    }
    Ok(path)
}

fn artifacts(out: &Path) -> Result<Vec<Artifact>, VerifyError> {
    let fail = |path: &Path, e: std::io::Error| VerifyError(format!("{}: {e}", display_path(path)));
    let mut found = Vec::new();
    let (mut files, mut bytes) = (0, 0);
    let mut dirs = vec![(out.to_path_buf(), 0)];
    while let Some((dir, depth)) = dirs.pop() {
        for entry in std::fs::read_dir(&dir).map_err(|e| fail(&dir, e))? {
            let entry = entry.map_err(|e| fail(&dir, e))?;
            let path = entry.path();
            let meta = std::fs::symlink_metadata(&path).map_err(|e| fail(&path, e))?;
            if meta.is_dir() && depth < 8 && entry.file_name() != "build-info" {
                dirs.push((path, depth + 1));
            } else if meta.is_file() && path.extension().is_some_and(|e| e == "json") {
                files += 1;
                bytes += meta.len();
                if files > MAX_ARTIFACTS
                    || bytes > MAX_ARTIFACTS_BYTES
                    || meta.len() > MAX_ARTIFACT_BYTES
                {
                    return Err(VerifyError(
                        "the compiler output is larger than trace reads; there is no result".into(),
                    ));
                }
                let text = std::fs::read(&path).map_err(|e| fail(&path, e))?;
                found.extend(Artifact::from_json(&String::from_utf8_lossy(&text)));
            }
        }
    }
    Ok(found)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn trace_leaves_out_what_its_container_cannot_use_or_would_misread() {
        let config = r#"
            [profile.default]
            src = "contracts"
            viaIR = true
            eth_rpc_url = "https://example.invalid"
            fork_block_number = 1
            fs_permissions = [{ access = "read", path = "." }]
            alwaysUseCreate2Factory = true
            [profile.ci]
            [rpc_endpoints]
            mainnet = "https://example.invalid"
        "#;
        let config: toml::Value = toml::from_str(config).unwrap();
        let (written, ignored) = settings::settings(Some(&config), Use::Trace);
        // `ci` stays: forge refuses a comment that names an unknown profile.
        let expected = "[profile.default]\nsrc = \"contracts\"\nvia_ir = true\n[profile.ci]\n";
        assert_eq!(
            toml::from_str::<toml::Value>(&written).unwrap(),
            toml::from_str::<toml::Value>(expected).unwrap()
        );
        let ignored: Vec<&str> = ignored.iter().map(String::as_str).collect();
        assert_eq!(
            ignored,
            [
                "alwaysUseCreate2Factory",
                "eth_rpc_url",
                "fork_block_number",
                "fs_permissions",
                "rpc_endpoints"
            ]
        );
    }

    #[test]
    fn only_a_missing_compiler_is_called_a_missing_compiler() {
        for (output, missing) in [
            (
                "Error: Encountered invalid solc version in test/A.t.sol: No solc version \
                 installed that matches the version requirement: =0.8.2",
                true,
            ),
            (
                "Error: can't install missing solc 0.8.2 in offline mode",
                true,
            ),
            (
                "ERROR foundry_compilers_artifacts_solc::sources: \
                 error=\"/project/lib/installer/Offline.sol\": No such file or directory",
                false,
            ),
            (
                "Error (6275): Source \"@openzeppelin/contracts/install/Solc.sol\" not found",
                false,
            ),
        ] {
            assert_eq!(!hint("", output.as_bytes()).is_empty(), missing, "{output}");
            assert_eq!(!hint(output, b"").is_empty(), missing, "{output}");
        }
    }

    #[test]
    fn a_traced_comment_may_set_limits_only() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::create_dir(dir.path().join("test")).unwrap();
        let file = dir.path().join("test/A.t.sol");
        let check = |comment: &str| {
            std::fs::write(&file, format!("\n/// forge-config: {comment}\n")).unwrap();
            settings::refuse_inline_config(dir.path(), "the copied project", Use::Trace)
        };
        check("default.fuzz.runs = 5").unwrap();
        check("ci.fuzz.max-test-rejects=1_000").unwrap();
        for bad in ["default.isolate = true", "default.evm_version = \"cancun\""] {
            let e = check(bad).unwrap_err().0;
            assert!(e.contains("test/A.t.sol:2: "), "{e}");
            assert!(e.contains("trace accepts only"), "{e}");
        }
    }

    #[test]
    fn the_container_is_locked_down() {
        let args = run_args(
            "n",
            Path::new("/tmp/p"),
            Path::new("/tmp/o"),
            "image",
            Some("1000:1000".into()),
        )
        .unwrap();
        let args: Vec<&str> = args.iter().map(|a| a.to_str().unwrap()).collect();
        for wanted in [
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=1000:1000",
            "type=bind,source=/tmp/p,target=/project,readonly",
            "type=bind,source=/tmp/o,target=/out",
        ] {
            assert!(args.contains(&wanted), "{wanted} is missing: {args:?}");
        }
        assert_eq!(args.iter().filter(|a| **a == "--mount").count(), 2);
        assert_eq!(args.last(), Some(&"image"));
        assert!(run_args("n", Path::new("/a,b"), Path::new("/o"), "i", None).is_err());
    }

    #[test]
    fn the_poc_has_to_be_one_file_in_the_project() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::create_dir(dir.path().join("test")).unwrap();
        for name in ["A.t.sol", "[b].t.sol"] {
            std::fs::write(dir.path().join("test").join(name), "").unwrap();
        }
        let path = |p: &str| poc_path(Path::new(p), dir.path());
        assert_eq!(path("./test/A.t.sol").unwrap(), "test/A.t.sol");
        let absolute = dir.path().join("test").join("A.t.sol");
        assert_eq!(poc_path(&absolute, dir.path()).unwrap(), "test/A.t.sol");
        for bad in [
            "test/B.t.sol",
            "test/[b].t.sol",
            "test",
            "test/../test/A.t.sol",
        ] {
            assert!(path(bad).is_err(), "{bad}");
        }
    }
}
