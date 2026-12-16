//! Static built-in catalog of well-known Kali tools.

#[derive(Debug, Clone, Copy)]
pub struct CatalogEntry {
    pub name: &'static str,
    pub binary: &'static str,
    pub category: &'static str,
    pub gui: bool,
    /// Real headless/CLI/API invocation (mainly for GUI tools).
    pub headless: Option<&'static str>,
    /// Engagement phase this tool belongs to.
    pub phase: &'static str,
    pub safe: bool,
    pub note: &'static str,
    /// Curated example invocation ("" when none).
    pub example: &'static str,
}

#[allow(clippy::too_many_arguments)]
const fn e(
    name: &'static str,
    binary: &'static str,
    category: &'static str,
    gui: bool,
    headless: Option<&'static str>,
    phase: &'static str,
    safe: bool,
    note: &'static str,
    example: &'static str,
) -> CatalogEntry {
    CatalogEntry { name, binary, category, gui, headless, phase, safe, note, example }
}

pub const CATALOG: &[CatalogEntry] = &[
    // recon
    e("nmap", "nmap", "recon", false, None, "recon", true, "Network/port scanner with service and version detection.", "nmap -sV -oX {outfile} {target}"),
    e("masscan", "masscan", "recon", false, None, "recon", false, "Very fast asynchronous port scanner; rate-limit it.", "masscan -p1-65535 --rate 1000 -oX {outfile} {target}"),
    e("httpx", "httpx", "recon", false, None, "recon", true, "HTTP probing toolkit (status, title, tech).", "httpx -l {hosts} -json -o {outfile}"),
    // web
    e("nuclei", "nuclei", "vuln", false, None, "web-vuln", true, "Template-driven vulnerability scanner.", "nuclei -u {target} -jsonl -o {outfile}"),
    e("ffuf", "ffuf", "web", false, None, "web-fuzz", true, "Fast web fuzzer for paths, params and vhosts.", "ffuf -u {target}/FUZZ -w {wordlist} -of json -o {outfile}"),
    e("gobuster", "gobuster", "web", false, None, "web-fuzz", true, "Directory, DNS and vhost brute-forcer.", "gobuster dir -u {target} -w {wordlist} -o {outfile}"),
    e("sqlmap", "sqlmap", "web", false, None, "web-exploit", false, "Automatic SQL injection detection and exploitation.", "sqlmap -u {target} --batch"),
    e("commix", "commix", "web", false, None, "web-exploit", false, "Automated OS command injection exploitation.", "commix -u {target} --batch"),
    e("burpsuite", "burpsuite", "web", true, Some("burpsuite --config-file=... (Professional REST API on http://127.0.0.1:1337)"), "web-proxy", true, "Intercepting proxy and web scanner; drive via its REST API or project/config files.", ""),
    e("zaproxy", "zaproxy", "web", true, Some("zap.sh -cmd -quickurl <url> -quickout report.html"), "web-vuln", true, "OWASP ZAP; daemon/cmd mode runs without the GUI.", ""),
    e("nikto", "nikto", "web", false, None, "web-vuln", true, "Web server misconfiguration scanner.", "nikto -h {target}"),
    e("wpscan", "wpscan", "web", false, None, "web-vuln", true, "WordPress vulnerability scanner.", "wpscan --url {target} -f json"),
    // password
    e("hydra", "hydra", "password", false, None, "credential", false, "Online network login brute-forcer.", "hydra -L {users} -P {passwords} {target} ssh"),
    e("john", "john", "password", false, None, "credential", true, "John the Ripper offline hash cracker.", "john --wordlist={wordlist} {hashfile}"),
    e("hashcat", "hashcat", "password", false, None, "credential", true, "GPU/CPU offline hash cracker.", "hashcat -m <mode> -a 0 {hashfile} {wordlist}"),
    // exploit
    e("searchsploit", "searchsploit", "exploit", false, None, "exploit", true, "Offline Exploit-DB search.", "searchsploit --json <term>"),
    e("metasploit", "msfconsole", "exploit", false, None, "exploit", false, "Metasploit Framework console; script with -q -x.", "msfconsole -q -x 'use <module>; set RHOSTS {target}; run; exit'"),
    e("netexec", "netexec", "exploit", false, None, "post", false, "Network service enumeration/exploitation (SMB, WinRM, SSH, ...).", "netexec smb {target} -u <user> -p <pass>"),
    e("crackmapexec", "crackmapexec", "exploit", false, None, "post", false, "Legacy name of netexec.", "crackmapexec smb {target} -u <user> -p <pass>"),
    e("impacket-secretsdump", "impacket-secretsdump", "post", false, None, "post", false, "Impacket: dump secrets/hashes from a remote host.", "impacket-secretsdump <domain>/<user>:<pass>@{target}"),
    e("impacket-psexec", "impacket-psexec", "post", false, None, "post", false, "Impacket: remote command execution over SMB.", "impacket-psexec <domain>/<user>:<pass>@{target}"),
    e("impacket-GetUserSPNs", "impacket-GetUserSPNs", "post", false, None, "post", false, "Impacket: Kerberoasting.", "impacket-GetUserSPNs <domain>/<user>:<pass> -dc-ip <ip> -request"),
    // reverse engineering
    e("ghidra", "ghidra", "reverse-engineering", true, Some("analyzeHeadless <proj_dir> <proj> -import <binary> -postScript <script>"), "reverse-engineering", true, "NSA reverse-engineering suite; analyzeHeadless runs without the GUI.", ""),
    e("radare2", "r2", "reverse-engineering", false, Some("r2 -A -q -c <cmds> <binary>"), "reverse-engineering", true, "Reverse-engineering framework; binary is r2.", "r2 -A -q -c 'aaa; afl; pdf @ main' <binary>"),
    e("gdb", "gdb", "reverse-engineering", false, Some("gdb --batch -ex 'disassemble main' <binary>"), "reverse-engineering", true, "GNU debugger; use --batch for scripted runs.", "gdb --batch -ex 'disassemble main' <binary>"),
    e("gef", "gdb", "reverse-engineering", false, None, "reverse-engineering", true, "GDB extension (loaded via ~/.gdbinit); not a separate binary.", ""),
    e("pwndbg", "gdb", "reverse-engineering", false, None, "reverse-engineering", true, "GDB extension (loaded via ~/.gdbinit); not a separate binary.", ""),
    e("objdump", "objdump", "reverse-engineering", false, None, "reverse-engineering", true, "Disassemble and inspect object files.", "objdump -d -M intel <binary>"),
    e("readelf", "readelf", "reverse-engineering", false, None, "reverse-engineering", true, "Display ELF headers, sections and symbols.", "readelf -a <binary>"),
    e("strings", "strings", "reverse-engineering", false, None, "reverse-engineering", true, "Print printable strings in a file.", "strings -n 8 <binary>"),
    e("nm", "nm", "reverse-engineering", false, None, "reverse-engineering", true, "List symbols from object files.", "nm -D <binary>"),
    e("ltrace", "ltrace", "reverse-engineering", false, None, "reverse-engineering", false, "Trace library calls of a process.", "ltrace -f <binary>"),
    e("strace", "strace", "reverse-engineering", false, None, "reverse-engineering", false, "Trace system calls of a process.", "strace -f -o trace.txt <binary>"),
    e("frida", "frida", "reverse-engineering", false, None, "reverse-engineering", false, "Dynamic instrumentation toolkit.", "frida -f <binary> -l <script.js>"),
    e("apktool", "apktool", "reverse-engineering", false, None, "reverse-engineering", true, "Decode/rebuild Android APK resources and smali.", "apktool d <app.apk> -o <outdir>"),
    e("jadx", "jadx", "reverse-engineering", false, None, "reverse-engineering", true, "Dex to Java decompiler (jadx-gui is the GUI).", "jadx -d <outdir> <app.apk>"),
    e("dex2jar", "d2j-dex2jar", "reverse-engineering", false, None, "reverse-engineering", true, "Convert Android dex to jar; binary is d2j-dex2jar.", "d2j-dex2jar <app.apk>"),
    // forensics
    e("binwalk", "binwalk", "forensics", false, None, "forensics", true, "Firmware analysis and embedded file extraction.", "binwalk -e <file>"),
    e("volatility3", "vol", "forensics", false, None, "forensics", true, "Memory forensics framework; binary is vol (also vol3 / volatility3).", "vol -f <memdump> windows.pslist"),
    e("foremost", "foremost", "forensics", false, None, "forensics", true, "File carving from disk images.", "foremost -i <image> -o <outdir>"),
    e("wireshark", "wireshark", "forensics", true, Some("tshark -r <pcap> -Y <filter> -T fields -e ..."), "forensics", true, "Packet analyzer; use tshark for headless analysis.", ""),
    e("tshark", "tshark", "forensics", false, None, "forensics", true, "CLI packet analyzer shipped with Wireshark.", "tshark -r <pcap> -Y <filter> -T fields -e ip.src -e ip.dst"),
];

#[cfg(test)]
pub fn find(name: &str) -> Option<&'static CatalogEntry> {
    CATALOG.iter().find(|c| c.name == name)
}
