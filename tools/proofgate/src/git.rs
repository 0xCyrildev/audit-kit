use std::path::Path;
use std::process::{Command, Stdio};

pub(crate) fn command(dir: &Path) -> Command {
    let mut cmd = Command::new("git");
    cmd.arg("-C")
        .arg(dir)
        .args(["-c", "core.fsmonitor=false"])
        .stdin(Stdio::null());
    cmd
}
