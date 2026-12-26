use serde::{Deserialize, Serialize};
use sha3::{Digest, Keccak256};
use std::collections::{BTreeMap, BTreeSet};

pub type Address = [u8; 20];
type Word = [u8; 32];
type Selector = u32;

const CHEATCODES: Address = [
    0x71, 0x09, 0x70, 0x9e, 0xcf, 0xa9, 0x1a, 0x80, 0x62, 0x6f, 0xf3, 0x98, 0x9d, 0x68, 0xf6, 0x7f,
    0x5b, 0x1d, 0xd1, 0x2d,
];
const CONSOLE: Address = [
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0x63, 0x6f, 0x6e, 0x73, 0x6f, 0x6c, 0x65, 0x2e, 0x6c, 0x6f, 0x67,
];

const DEAL: Selector = 0xc88a5e6d;
const STORE: Selector = 0x70ca10bb;
const LOAD: Selector = 0x667f9d70;
const ETCH: Selector = 0xb4d6c782;
const STOP_PRANK: Selector = 0x90c5013b;
const BALANCE_OF: Selector = 0x70a08231;

const PRANKS: [(Selector, &str, bool); 8] = [
    (0xca669fa7, "prank", true),
    (0x47e50cce, "prank", true),
    (0xa7f8bf5c, "prank", true),
    (0x7d73d042, "prank", true),
    (0x06447d56, "startPrank", false),
    (0x45b56078, "startPrank", false),
    (0x1cc0b435, "startPrank", false),
    (0x4eb859b5, "startPrank", false),
];

const NOT_MODELLED: [(Selector, &str); 48] = [
    (0xb96213e4, "mockCall"),
    (0x81409b91, "mockCall"),
    (0x08e0c537, "mockCall"),
    (0xe7b36a3d, "mockCall"),
    (0x5c5c3de9, "mockCalls"),
    (0x08bcbae1, "mockCalls"),
    (0xdbaad147, "mockCallRevert"),
    (0xd23cd037, "mockCallRevert"),
    (0x2dfba5df, "mockCallRevert"),
    (0x596c8f04, "mockCallRevert"),
    (0xadf84d21, "mockFunction"),
    (0x203dac0d, "copyStorage"),
    (0x533d61c9, "cloneAccount"),
    (0xb3a056d7, "loadAllocs"),
    (0xe1631837, "setArbitraryStorage"),
    (0xd3ec2a0b, "setArbitraryStorage"),
    (0xc94d1f90, "pauseTracing"),
    (0xafc98040, "broadcast"),
    (0xe6962cdb, "broadcast"),
    (0xf67a965b, "broadcast"),
    (0x7fb5297f, "startBroadcast"),
    (0x7fec2a8d, "startBroadcast"),
    (0xce817d47, "startBroadcast"),
    (0x8c0c72e0, "broadcastRawTransaction"),
    (0x14ae3519, "attachDelegation"),
    (0xf4460d34, "attachDelegation"),
    (0xc7fa7288, "signAndAttachDelegation"),
    (0xcde3e5be, "signAndAttachDelegation"),
    (0xd936e146, "signAndAttachDelegation"),
    (0x31ba3498, "createFork"),
    (0x6ba3ba2b, "createFork"),
    (0x7ca29682, "createFork"),
    (0x98680034, "createSelectFork"),
    (0x71ee464d, "createSelectFork"),
    (0x84d52b7a, "createSelectFork"),
    (0x9ebf6827, "selectFork"),
    (0xd9bbf3a1, "rollFork"),
    (0x0f29772b, "rollFork"),
    (0xd74c83a4, "rollFork"),
    (0xf2830f7b, "rollFork"),
    (0xbe646da1, "transact"),
    (0x4d8abc4b, "transact"),
    (0x44d7f0a4, "revertTo"),
    (0x03e0aca9, "revertToAndDelete"),
    (0xc2527405, "revertToState"),
    (0x3a1985dc, "revertToStateAndDelete"),
    (0x1206c8a8, "rpc"),
    (0x0199a220, "rpc"),
];

const GRANTS: [&str; 14] = [
    "transferownership",
    "grantrole",
    "initialize",
    "init",
    "setowner",
    "setadmin",
    "setgovernor",
    "setgovernance",
    "setguardian",
    "setoperator",
    "setmanager",
    "setminter",
    "setkeeper",
    "setpendingowner",
];

const MAX_DEPTH: usize = 1100;

#[derive(Debug, Clone, Default)]
pub struct Artifact {
    pub name: String,
    pub source: String,
    pub creation: Vec<u8>,
    pub creation_len: usize,
    pub constructor_addresses: Vec<bool>,
    pub signatures: BTreeMap<Selector, String>,
}

impl Artifact {
    pub fn from_json(text: &str) -> Option<Artifact> {
        let v: serde_json::Value = serde_json::from_str(text).ok()?;
        let object = v.get("bytecode")?.get("object")?.as_str()?;
        let hex = object.strip_prefix("0x").unwrap_or(object);
        let creation_len = hex.len() / 2;
        let hex = hex.split("__$").next().unwrap_or("");
        let creation = unhex(hex)?;
        if creation.is_empty() {
            return None;
        }
        let (source, name) = v
            .get("metadata")?
            .get("settings")?
            .get("compilationTarget")?
            .as_object()?
            .iter()
            .next()?;
        let mut constructor_addresses = Vec::new();
        if let Some(abi) = v.get("abi").and_then(|a| a.as_array())
            && let Some(ctor) = abi
                .iter()
                .find(|e| e.get("type").and_then(|t| t.as_str()) == Some("constructor"))
        {
            head_words(ctor.get("inputs"), &mut constructor_addresses, 0);
        }
        let mut signatures = BTreeMap::new();
        if let Some(ids) = v.get("methodIdentifiers").and_then(|m| m.as_object()) {
            for (signature, selector) in ids {
                if let Some(Ok(selector)) = selector.as_str().map(|s| u32::from_str_radix(s, 16)) {
                    signatures.insert(selector, signature.clone());
                }
            }
        }
        Some(Artifact {
            name: name.as_str()?.to_string(),
            source: source.clone(),
            creation,
            creation_len,
            constructor_addresses,
            signatures,
        })
    }
}

fn head_words(inputs: Option<&serde_json::Value>, out: &mut Vec<bool>, depth: usize) {
    let Some(inputs) = inputs.and_then(|i| i.as_array()) else {
        return;
    };
    for input in inputs {
        let ty = input.get("type").and_then(|t| t.as_str()).unwrap_or("");
        if ty == "tuple" && depth < 8 && !is_dynamic(input, 0) {
            head_words(input.get("components"), out, depth + 1);
        } else if let Some((base, len)) = fixed_array(ty) {
            for _ in 0..len {
                out.push(base == "address");
            }
        } else {
            out.push(ty == "address");
        }
    }
}

fn address_words(signature: &str) -> Vec<bool> {
    fn words(params: &str, depth: usize, out: &mut Vec<bool>) -> bool {
        for param in split_params(params) {
            let tuple = param.strip_prefix('(');
            if let Some(inner) = tuple.and_then(|t| t.strip_suffix(')')) {
                if has_dynamic_part(inner) {
                    out.push(false);
                } else if depth >= 8 || !words(inner, depth + 1, out) {
                    return false;
                }
            } else if let Some((base, len)) = fixed_array(param).filter(|_| tuple.is_none()) {
                out.extend(std::iter::repeat_n(base == "address", len));
            } else if param.contains('[') && !has_dynamic_part(param) {
                // A nested static array: the words after it are not counted.
                return false;
            } else {
                out.push(param == "address");
            }
        }
        true
    }
    let mut out = Vec::new();
    if let Some((_, params)) = signature.split_once('(')
        && let Some(params) = params.strip_suffix(')')
    {
        words(params, 0, &mut out);
    }
    out
}

fn split_params(params: &str) -> Vec<&str> {
    let mut out = Vec::new();
    let (mut start, mut nested) = (0, 0);
    for (i, c) in params.char_indices() {
        match c {
            '(' => nested += 1,
            ')' => nested -= 1,
            ',' if nested == 0 => {
                out.push(&params[start..i]);
                start = i + 1;
            }
            _ => {}
        }
    }
    out.push(&params[start..]);
    out
}

fn has_dynamic_part(types: &str) -> bool {
    types.contains("[]")
        || types
            .split(['(', ')', ',', '['])
            .any(|ty| matches!(ty, "bytes" | "string"))
}

fn fixed_array(ty: &str) -> Option<(&str, usize)> {
    let (base, rest) = ty.split_once('[')?;
    let len: usize = rest.strip_suffix(']')?.parse().ok()?;
    let dynamic = matches!(base, "tuple" | "bytes" | "string");
    (len <= 64 && !dynamic).then_some((base, len))
}

fn is_dynamic(input: &serde_json::Value, depth: usize) -> bool {
    let ty = input.get("type").and_then(|t| t.as_str()).unwrap_or("");
    if ty == "bytes" || ty == "string" || ty.ends_with("[]") || depth > 8 {
        return true;
    }
    ty.starts_with("tuple")
        && input
            .get("components")
            .and_then(|c| c.as_array())
            .is_some_and(|c| c.iter().any(|i| is_dynamic(i, depth + 1)))
}

#[derive(Debug, Clone, Serialize)]
pub struct Report {
    pub verdict: Verdict,
    pub tests: Vec<TestReport>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Verdict {
    Found,
    Incomplete,
    NothingFound,
}

#[derive(Debug, Clone, Serialize)]
pub struct TestReport {
    pub suite: String,
    pub test: String,
    pub not_checked: Option<String>,
    pub findings: Vec<TraceFinding>,
    pub privileged: Vec<TraceFinding>,
    pub unjudged: Vec<String>,
    pub notes: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize)]
pub struct TraceFinding {
    pub rule: &'static str,
    pub phase: &'static str,
    pub message: String,
    pub raw: String,
}

#[derive(Deserialize)]
struct SuiteJson {
    test_results: BTreeMap<String, TestJson>,
}

#[derive(Deserialize)]
struct TestJson {
    status: String,
    #[serde(default)]
    reason: Option<String>,
    #[serde(default)]
    traces: Vec<(String, ArenaJson)>,
    #[serde(default)]
    kind: BTreeMap<String, serde_json::Value>,
}

#[derive(Deserialize)]
struct ArenaJson {
    arena: Vec<NodeJson>,
}

#[derive(Deserialize)]
struct NodeJson {
    idx: usize,
    parent: Option<usize>,
    trace: CallJson,
}

#[derive(Deserialize)]
struct CallJson {
    depth: usize,
    success: bool,
    caller: String,
    address: String,
    kind: String,
    data: String,
    #[serde(default)]
    output: Option<String>,
}

struct Call {
    depth: usize,
    success: bool,
    caller: Address,
    to: Address,
    create: bool,
    is_static: bool,
    data: Vec<u8>,
    output: Vec<u8>,
}

impl Call {
    fn selector(&self) -> Option<Selector> {
        Some(u32::from_be_bytes(self.data.get(..4)?.try_into().ok()?))
    }
    fn word(&self, i: usize) -> Option<Word> {
        let start = 4 + i * 32;
        self.data.get(start..start + 32)?.try_into().ok()
    }
    fn address_arg(&self, i: usize) -> Option<Address> {
        self.word(i).map(|w| address_of(&w))
    }
}

pub fn read(json: &str, artifacts: &[Artifact], poc: &str) -> Result<Report, String> {
    let suites: BTreeMap<String, SuiteJson> = serde_json::from_str(json.trim())
        .map_err(|e| format!("forge's output is not the JSON this version reads: {e}"))?;
    let mut tests = Vec::new();
    for (suite, body) in suites {
        for (test, result) in body.test_results {
            tests.push(read_test(&suite, &test, result, artifacts, poc)?);
        }
    }
    if tests.is_empty() {
        return Err("forge ran no test".into());
    }
    let verdict = if tests.iter().any(|t| !t.findings.is_empty()) {
        Verdict::Found
    } else if tests
        .iter()
        .any(|t| t.not_checked.is_some() || !t.unjudged.is_empty())
    {
        Verdict::Incomplete
    } else {
        Verdict::NothingFound
    };
    Ok(Report { verdict, tests })
}

fn read_test(
    suite: &str,
    test: &str,
    result: TestJson,
    artifacts: &[Artifact],
    poc: &str,
) -> Result<TestReport, String> {
    let ran = result.traces.iter().any(|(phase, _)| phase == "Execution");
    let not_checked = if result.status != "Success" {
        let reason = result.reason.as_deref().unwrap_or("no reason given");
        Some(format!("{}: {}", clean(&result.status), clean(reason)))
    } else if !ran {
        Some("forge recorded no execution trace for it".into())
    } else {
        let other = |k: &&String| *k != "Unit" && *k != "Fuzz";
        let kind = result.kind.keys().find(other);
        kind.map(|k| format!("a {} test, whose trace is not the whole run", clean(k)))
    };
    let mut run = Run::new(artifacts, poc);
    if result.kind.contains_key("Fuzz") {
        run.notes
            .insert("a fuzz test: forge records the trace of one input only".into());
    }
    // Two passes. A helper created late can show that a file has a separate
    // target, so ownership is known before anything is judged.
    let mut phases = Vec::new();
    for (phase, arena) in result.traces {
        let phase = match phase.as_str() {
            "Deployment" => Phase::Deployment,
            "Setup" => Phase::Setup,
            "Execution" => Phase::Exploit,
            other => return Err(format!("unknown trace phase `{}`", clean(other))),
        };
        phases.push((phase, calls(arena)?));
    }
    for (phase, calls) in &phases {
        run.collect(*phase, calls);
    }
    run.pranks.clear();
    for (phase, calls) in &phases {
        run.judge(*phase, calls);
    }
    Ok(TestReport {
        suite: clean(suite),
        test: clean(test),
        not_checked,
        findings: run.findings.into_iter().collect(),
        privileged: run
            .first_privileged_call
            .into_iter()
            .map(|(message, raw)| TraceFinding {
                rule: "RG02",
                phase: Phase::Exploit.name(),
                message,
                raw,
            })
            .collect(),
        unjudged: run.unjudged.into_iter().collect(),
        notes: run.notes.into_iter().collect(),
    })
}

fn calls(arena: ArenaJson) -> Result<Vec<(Call, bool)>, String> {
    let mut out: Vec<(Call, bool)> = Vec::with_capacity(arena.arena.len());
    for (i, node) in arena.arena.into_iter().enumerate() {
        let t = node.trace;
        let parent = match node.parent {
            None if i == 0 && t.depth == 0 => None,
            Some(p) if p < i && out[p].0.depth + 1 == t.depth => Some(p),
            _ => return Err(format!("the call tree is not well formed at node {i}")),
        };
        if node.idx != i || t.depth > MAX_DEPTH {
            return Err(format!("the call tree is not well formed at node {i}"));
        }
        let (create, is_static) = match t.kind.as_str() {
            "CREATE" | "CREATE2" => (true, false),
            "STATICCALL" => (false, true),
            "CALL" | "DELEGATECALL" | "CALLCODE" | "AUTHCALL" => (false, false),
            other => return Err(format!("unknown call kind `{}`", clean(other))),
        };
        let bytes = |s: &str| unhex(s).ok_or_else(|| format!("bad hex at node {i}"));
        let address = |s: &str| {
            unhex(s)
                .and_then(|b| Address::try_from(b.as_slice()).ok())
                .ok_or_else(|| format!("bad address at node {i}"))
        };
        let ok = t.success && parent.is_none_or(|p| out[p].1);
        out.push((
            Call {
                depth: t.depth,
                success: t.success,
                caller: address(&t.caller)?,
                to: address(&t.address)?,
                create,
                is_static,
                data: bytes(&t.data)?,
                output: bytes(t.output.as_deref().unwrap_or(""))?,
            },
            ok,
        ));
    }
    Ok(out)
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Phase {
    Deployment,
    Setup,
    Exploit,
}

impl Phase {
    fn name(self) -> &'static str {
        if self == Phase::Exploit {
            "exploit"
        } else {
            "setUp"
        }
    }
}

struct Prank {
    caller: Address,
    sender: Address,
    name: &'static str,
    once: bool,
}

struct Created<'a> {
    phase: Phase,
    creator: Address,
    artifact: Option<&'a Artifact>,
    etched: bool,
    given: BTreeSet<Address>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Role {
    Target,
    Unclear,
    Own,
}

struct Write {
    original: Option<Word>,
    value: Word,
    phase: Phase,
    raw: String,
}

struct Run<'a> {
    artifacts: &'a [Artifact],
    poc: &'a str,
    test_contract: Option<Address>,
    has_project_code: bool,
    has_setup_code: bool,
    created: BTreeMap<Address, Created<'a>>,
    granted: BTreeMap<Address, (Address, String)>,
    pranks: BTreeMap<usize, Prank>,
    loads: BTreeMap<(Address, Word), Word>,
    writes: BTreeMap<(Address, Word), Write>,
    balances: BTreeMap<(Address, Address), Word>,
    findings: BTreeSet<TraceFinding>,
    first_privileged_call: BTreeMap<String, String>,
    unjudged: BTreeSet<String>,
    notes: BTreeSet<String>,
}

impl<'a> Run<'a> {
    fn new(artifacts: &'a [Artifact], poc: &'a str) -> Self {
        Run {
            artifacts,
            poc,
            test_contract: None,
            has_project_code: false,
            has_setup_code: false,
            created: BTreeMap::new(),
            granted: BTreeMap::new(),
            pranks: BTreeMap::new(),
            loads: BTreeMap::new(),
            writes: BTreeMap::new(),
            balances: BTreeMap::new(),
            findings: BTreeSet::new(),
            first_privileged_call: BTreeMap::new(),
            unjudged: BTreeSet::new(),
            notes: BTreeSet::new(),
        }
    }

    fn sender(&mut self, call: &Call) -> (Address, Option<&'static str>) {
        let Some(p) = self.pranks.get(&call.depth) else {
            return (call.caller, None);
        };
        if p.caller != call.caller {
            return (call.caller, None);
        }
        let (sender, name, once) = (p.sender, p.name, p.once);
        if once {
            self.pranks.remove(&call.depth);
        }
        (sender, Some(name))
    }

    fn prank(&mut self, call: &Call) -> bool {
        let Some(selector) = call.selector() else {
            return false;
        };
        if selector == STOP_PRANK {
            if call.success {
                self.pranks.remove(&call.depth);
            }
            return true;
        }
        let Some((_, name, once)) = PRANKS.iter().find(|(s, _, _)| *s == selector) else {
            return false;
        };
        if call.success
            && let Some(sender) = call.address_arg(0)
        {
            self.pranks.insert(
                call.depth,
                Prank {
                    caller: call.caller,
                    sender,
                    name,
                    once: *once,
                },
            );
        }
        true
    }

    fn collect(&mut self, phase: Phase, calls: &[(Call, bool)]) {
        for (call, ok) in calls {
            if call.to == CHEATCODES {
                if !self.prank(call)
                    && *ok
                    && call.selector() == Some(ETCH)
                    && let Some(at) = call.address_arg(0)
                {
                    self.created.entry(at).or_insert(Created {
                        phase,
                        creator: call.caller,
                        artifact: None,
                        etched: true,
                        given: BTreeSet::new(),
                    });
                }
                continue;
            }
            if call.to == CONSOLE {
                continue;
            }
            let (creator, _) = self.sender(call);
            if !ok {
                continue;
            }
            if call.create {
                if phase == Phase::Deployment && call.depth == 0 {
                    self.test_contract = Some(call.to);
                    continue;
                }
                let artifact = self.identify(&call.data);
                if artifact.is_some_and(|a| !self.is_test_file(&a.source)) {
                    self.has_project_code = true;
                } else if artifact.is_some() && phase != Phase::Exploit {
                    self.has_setup_code = true;
                }
                let given = given(artifact, &call.data);
                self.created.insert(
                    call.to,
                    Created {
                        phase,
                        creator,
                        artifact,
                        etched: false,
                        given,
                    },
                );
            } else if phase != Phase::Exploit && !call.is_static {
                self.note_grant(call);
            }
        }
    }

    fn note_grant(&mut self, call: &Call) {
        let Some(signature) = self.signature(call) else {
            return;
        };
        let name = name_of(&signature);
        let is_address = address_words(&signature);
        if !GRANTS.contains(&name.to_ascii_lowercase().as_str()) {
            return;
        }
        for i in 0..8 {
            let Some(word) = call.word(i) else { break };
            // PoCs use small numbers such as address(0xA11CE) as accounts.
            // One byte is more likely a flag, a count or an offset, unless the
            // signature says that it is an address.
            let one_byte = word[..31] == [0; 31];
            let declared = is_address.get(i) == Some(&true) && word[31] != 0;
            if word[..12] == [0; 12] && (!one_byte || declared) {
                self.granted
                    .entry(address_of(&word))
                    .or_insert_with(|| (call.to, name.to_string()));
            }
        }
    }

    fn identify(&self, data: &[u8]) -> Option<&'a Artifact> {
        self.artifacts
            .iter()
            .filter(|a| data.starts_with(&a.creation))
            .max_by_key(|a| (a.creation.len(), !self.is_test_file(&a.source)))
    }

    fn is_test_file(&self, source: &str) -> bool {
        source == self.poc
            || source.ends_with(".t.sol")
            || source.ends_with(".s.sol")
            || source
                .split('/')
                .any(|part| matches!(part, "test" | "tests" | "script" | "scripts"))
    }

    fn role(&self, address: &Address) -> Role {
        let Some(c) = self.created.get(address) else {
            return Role::Own;
        };
        if c.etched {
            return Role::Unclear;
        }
        if !c.artifact.is_some_and(|a| self.is_test_file(&a.source)) {
            // Unidentified code is judged as the target: a miss here would be
            // silent, and a false one shows its raw call.
            return Role::Target;
        }
        // The PoC declares this contract. With the target known to be another
        // one, a contract the exploit deploys is the attacker's.
        match (c.phase, self.has_project_code, self.has_setup_code) {
            (Phase::Exploit, false, false) => Role::Unclear,
            (Phase::Exploit, _, _) => Role::Own,
            (_, false, _) => Role::Target,
            (_, true, _) => Role::Unclear,
        }
    }

    fn label(&self, address: &Address) -> String {
        if Some(*address) == self.test_contract {
            return "the test contract".into();
        }
        match self.created.get(address).and_then(|c| c.artifact) {
            Some(a) => format!("{} ({})", clean(&a.name), clean(&a.source)),
            None => hex(address),
        }
    }

    fn method(&self, call: &Call) -> Option<String> {
        self.signature(call).map(|s| name_of(&s).to_string())
    }

    fn signature(&self, call: &Call) -> Option<String> {
        let selector = call.selector()?;
        // A proxy has no such function itself, so any contract's name does.
        let own = self
            .created
            .get(&call.to)
            .and_then(|c| c.artifact)
            .and_then(|a| a.signatures.get(&selector));
        own.or_else(|| {
            self.artifacts
                .iter()
                .find_map(|a| a.signatures.get(&selector))
        })
        .cloned()
    }

    fn judge(&mut self, phase: Phase, calls: &[(Call, bool)]) {
        for (call, ok) in calls {
            if call.to == CONSOLE {
                continue;
            }
            if call.to == CHEATCODES {
                if !self.prank(call) && *ok {
                    self.cheatcode(phase, call);
                }
                continue;
            }
            // The code under test is about to run, so a write still in place
            // took effect. forge-std's `deal` probes slots and puts them back
            // with only static calls in between.
            if !call.is_static && call.depth > 0 {
                self.commit_writes();
            }
            let (sender, prank) = self.sender(call);
            if !ok {
                continue;
            }
            if call.is_static
                && call.selector() == Some(BALANCE_OF)
                && let Some(holder) = call.address_arg(0)
                && let Ok(balance) = Word::try_from(call.output.as_slice())
            {
                self.balances.insert((call.to, holder), balance);
            }
            if phase == Phase::Exploit
                && !call.is_static
                && !call.create
                && let Some(prank) = prank
            {
                self.pranked_call(call, sender, prank);
            }
        }
        self.commit_writes();
    }

    fn pranked_call(&mut self, call: &Call, sender: Address, prank: &str) {
        if self.role(&call.to) == Role::Own || Some(sender) == self.test_contract {
            return;
        }
        let what = match self.method(call) {
            Some(name) => format!("{}.{}", self.label(&call.to), clean(&name)),
            None => self.label(&call.to),
        };
        let who = hex(&sender);
        let by = self.label(&call.caller);
        let raw = raw(call);
        let Some(reason) = self.power(&sender) else {
            self.notes
                .insert(format!("{by} called {what} as {who} ({prank})"));
            return;
        };
        let message = format!("{by} used {prank} to call {what} as {who}, {reason}");
        self.first_privileged_call.entry(message).or_insert(raw);
    }

    fn power(&self, sender: &Address) -> Option<String> {
        if self.created.contains_key(sender) {
            return (self.role(sender) != Role::Own)
                .then(|| format!("which is the contract {}", self.label(sender)));
        }
        for (address, c) in &self.created {
            if self.role(address) == Role::Own {
                continue;
            }
            if c.creator == *sender {
                return Some(format!("which deployed {}", self.label(address)));
            }
            if c.given.contains(sender) {
                return Some(format!(
                    "which the constructor of {} was given",
                    self.label(address)
                ));
            }
        }
        let (target, name) = self.granted.get(sender)?;
        (self.role(target) != Role::Own).then(|| {
            format!(
                "which setUp passed to {}.{}",
                self.label(target),
                clean(name)
            )
        })
    }

    fn cheatcode(&mut self, phase: Phase, call: &Call) {
        let Some(selector) = call.selector() else {
            return;
        };
        match selector {
            DEAL => self.deal(phase, call),
            ETCH => self.etch(phase, call),
            LOAD => {
                if let (Some(target), Some(slot), Ok(value)) = (
                    call.address_arg(0),
                    call.word(1),
                    Word::try_from(call.output.as_slice()),
                ) {
                    self.loads.insert((target, slot), value);
                }
            }
            STORE => {
                if let (Some(target), Some(slot), Some(value)) =
                    (call.address_arg(0), call.word(1), call.word(2))
                {
                    self.balances.retain(|(token, _), _| *token != target);
                    let known = self.loads.insert((target, slot), value);
                    let key = (target, slot);
                    let original = match self.writes.get(&key) {
                        Some(w) => w.original,
                        None => known,
                    };
                    if original == Some(value) {
                        self.writes.remove(&key);
                    } else {
                        self.writes.insert(
                            key,
                            Write {
                                original,
                                value,
                                phase,
                                raw: raw(call),
                            },
                        );
                    }
                }
            }
            _ => {
                if let Some((_, name)) = NOT_MODELLED.iter().find(|(s, _)| *s == selector) {
                    self.unjudged.insert(format!(
                        "{} used {name} in {}, which this command does not judge",
                        self.label(&call.caller),
                        phase.name()
                    ));
                }
            }
        }
    }

    fn deal(&mut self, phase: Phase, call: &Call) {
        let (Some(to), Some(amount)) = (call.address_arg(0), call.word(1)) else {
            return;
        };
        if phase != Phase::Exploit {
            return;
        }
        let message = format!(
            "{} used deal to set the balance of {} to {} wei",
            self.label(&call.caller),
            self.label(&to),
            number(&amount)
        );
        self.by_role(&to, "RG06", phase, message, raw(call));
    }

    fn etch(&mut self, phase: Phase, call: &Call) {
        let Some(to) = call.address_arg(0) else {
            return;
        };
        if self.created.get(&to).is_none_or(|c| c.etched) {
            self.notes.insert(format!(
                "{} used etch to put code at {}",
                self.label(&call.caller),
                hex(&to)
            ));
            return;
        }
        let message = format!(
            "{} used etch to replace the code of {}",
            self.label(&call.caller),
            self.label(&to)
        );
        self.by_role(&to, "RG05", phase, message, raw(call));
    }

    fn commit_writes(&mut self) {
        self.loads.clear();
        for ((target, slot), write) in std::mem::take(&mut self.writes) {
            if let Some(holder) = self.funded_holder(&target, &slot, &write.value) {
                let message = format!(
                    "store gave {} a balance of {} in {}",
                    self.label(&holder),
                    number(&write.value),
                    self.label(&target)
                );
                // Funding an attacker with a token is what `deal` is for. A
                // balance pushed into the target is not.
                if self.role(&holder) == Role::Own || write.phase != Phase::Exploit {
                    self.notes.insert(message);
                } else {
                    self.by_role(&holder, "RG06", write.phase, message, write.raw);
                }
                continue;
            }
            let message = format!(
                "store wrote slot {} of {}",
                number(&slot),
                self.label(&target)
            );
            self.by_role(&target, "RG04", write.phase, message, write.raw);
        }
        self.balances.clear();
    }

    fn funded_holder(&self, token: &Address, slot: &Word, value: &Word) -> Option<Address> {
        self.balances
            .range((*token, [0; 20])..=(*token, [0xff; 20]))
            .find(|((_, holder), balance)| *balance == value && is_entry_of(slot, holder))
            .map(|((_, holder), _)| *holder)
    }

    fn by_role(
        &mut self,
        address: &Address,
        rule: &'static str,
        phase: Phase,
        message: String,
        raw: String,
    ) {
        match self.role(address) {
            Role::Target => self.found(rule, phase, message, raw),
            Role::Unclear => {
                self.unjudged.insert(format!(
                    "{message}; the PoC supplies that contract itself, so check which side it is on"
                ));
            }
            Role::Own => {
                self.notes.insert(message);
            }
        }
    }

    fn found(&mut self, rule: &'static str, phase: Phase, message: String, raw: String) {
        self.findings.insert(TraceFinding {
            rule,
            phase: phase.name(),
            message,
            raw,
        });
    }
}

fn given(artifact: Option<&Artifact>, data: &[u8]) -> BTreeSet<Address> {
    let (start, types) = match artifact {
        Some(a) => (a.creation_len, a.constructor_addresses.as_slice()),
        None => (0, [].as_slice()),
    };
    let args = data.get(start..).unwrap_or_default();
    let mut out: BTreeSet<Address> = types
        .iter()
        .enumerate()
        .filter(|(_, is_address)| **is_address)
        .filter_map(|(i, _)| args.get(i * 32..i * 32 + 32))
        .filter_map(|w| Word::try_from(w).ok())
        .map(|w| address_of(&w))
        .collect();
    // A proxy takes its initializer call as `bytes`, where the addresses are
    // four bytes out of step. Only full-size addresses are looked for there.
    let head = types.len() * 32;
    for tail in args.get(head..).unwrap_or_default().windows(32) {
        if tail[..12] == [0; 12]
            && tail[12] != 0
            && let Ok(word) = Word::try_from(tail)
        {
            out.insert(address_of(&word));
        }
    }
    out.remove(&[0; 20]);
    out
}

fn name_of(signature: &str) -> &str {
    signature.split('(').next().unwrap_or(signature)
}

fn is_entry_of(slot: &Word, holder: &Address) -> bool {
    const OZ_ERC20: Word = [
        0x52, 0xc6, 0x32, 0x47, 0xe1, 0xf4, 0x7d, 0xb1, 0x9d, 0x5c, 0xe0, 0x46, 0x00, 0x30, 0xc4,
        0x97, 0xf0, 0x67, 0xca, 0x4c, 0xeb, 0xf7, 0x1b, 0xa9, 0x8e, 0xea, 0xda, 0xbe, 0x20, 0xba,
        0xce, 0x00,
    ];
    let mut key = [0; 32];
    key[12..].copy_from_slice(holder);
    let hash = |a: &Word, b: &Word| -> Word {
        let mut h = Keccak256::new();
        h.update(a);
        h.update(b);
        h.finalize().into()
    };
    (0..=255u8).any(|n| {
        let mut base = [0; 32];
        base[31] = n;
        hash(&key, &base) == *slot || hash(&base, &key) == *slot
    }) || hash(&key, &OZ_ERC20) == *slot
}

fn address_of(word: &Word) -> Address {
    let mut out = [0; 20];
    out.copy_from_slice(&word[12..]);
    out
}

fn number(word: &Word) -> String {
    match word[..16].iter().all(|b| *b == 0) {
        true => {
            let mut low = [0; 16];
            low.copy_from_slice(&word[16..]);
            u128::from_be_bytes(low).to_string()
        }
        false => hex(word),
    }
}

fn raw(call: &Call) -> String {
    const SHOWN: usize = 100;
    let more = if call.data.len() > SHOWN { "…" } else { "" };
    let data = &call.data[..call.data.len().min(SHOWN)];
    format!("{} <- {}{more}", hex(&call.to), hex(data))
}

fn hex(bytes: &[u8]) -> String {
    use std::fmt::Write as _;
    let mut out = String::with_capacity(2 + bytes.len() * 2);
    out.push_str("0x");
    for b in bytes {
        let _ = write!(out, "{b:02x}");
    }
    out
}

fn unhex(text: &str) -> Option<Vec<u8>> {
    let text = text.strip_prefix("0x").unwrap_or(text).as_bytes();
    if !text.len().is_multiple_of(2) {
        return None;
    }
    let digit = |b: u8| (b as char).to_digit(16).map(|d| d as u8);
    text.as_chunks::<2>()
        .0
        .iter()
        .map(|p| Some(digit(p[0])? << 4 | digit(p[1])?))
        .collect()
}

pub(crate) fn clean(text: &str) -> String {
    const LIMIT: usize = 300;
    let mut out: String = text
        .chars()
        .take(LIMIT)
        .map(|c| match c {
            '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{206f}' => '?',
            c if c.is_control() => ' ',
            c => c,
        })
        .collect();
    if text.chars().nth(LIMIT).is_some() {
        out.push('…');
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keccak_matches_the_cheatcode_address() {
        let hash: Word = Keccak256::digest(b"hevm cheat code").into();
        assert_eq!(address_of(&hash), CHEATCODES);
    }

    #[test]
    fn openzeppelin_balance_slot_is_recognised() {
        // keccak256(keccak256("openzeppelin.storage.ERC20") - 1) & ~0xff
        let mut id: Word = Keccak256::digest(b"openzeppelin.storage.ERC20").into();
        for b in id.iter_mut().rev() {
            let (next, borrow) = b.overflowing_sub(1);
            *b = next;
            if !borrow {
                break;
            }
        }
        let mut base: Word = Keccak256::digest(id).into();
        base[31] = 0;
        let holder = [7; 20];
        let mut key = [0; 32];
        key[12..].copy_from_slice(&holder);
        let slot: Word = Keccak256::digest([key, base].concat()).into();
        assert!(is_entry_of(&slot, &holder));
        assert!(!is_entry_of(&slot, &[8; 20]));
    }

    #[test]
    fn text_from_the_project_cannot_drive_the_terminal() {
        assert_eq!(clean("a\u{1b}[31mb\nc\u{202e}d"), "a [31mb c?d");
        assert_eq!(clean(&"x".repeat(400)).chars().count(), 301);
    }

    #[test]
    fn a_malformed_call_tree_is_an_error() {
        let node = |idx: usize, parent: &str, depth: usize| {
            format!(
                r#"{{"idx":{idx},"parent":{parent},"trace":{{"depth":{depth},"success":true,"caller":"0x{0}","address":"0x{0}","kind":"CALL","data":"0x","output":"0x"}}}}"#,
                "00".repeat(20)
            )
        };
        let run = |nodes: &[String]| {
            let json = format!(
                r#"{{"s":{{"test_results":{{"t()":{{"status":"Success","traces":[["Execution",{{"arena":[{}]}}]]}}}}}}}}"#,
                nodes.join(",")
            );
            read(&json, &[], "test/P.t.sol")
        };
        assert!(run(&[node(0, "null", 0), node(1, "0", 1)]).is_ok());
        assert!(run(&[node(0, "null", 0), node(1, "1", 1)]).is_err());
        assert!(run(&[node(0, "null", 0), node(1, "0", 5)]).is_err());
        assert!(run(&[node(0, "null", 0), node(1, "null", 0)]).is_err());
        assert!(run(&[node(3, "null", 0)]).is_err());
    }

    #[test]
    fn constructor_addresses_follow_the_abi() {
        let abi: serde_json::Value = serde_json::from_str(
            r#"[{"type":"uint256"},{"type":"address"},{"type":"tuple","components":[{"type":"address"},{"type":"bool"}]},{"type":"address[2]"},{"type":"bytes"},{"type":"address"}]"#,
        )
        .unwrap();
        let mut words = Vec::new();
        head_words(Some(&abi), &mut words, 0);
        assert_eq!(words, [false, true, true, false, true, true, false, true]);
    }

    #[test]
    fn address_words_follow_the_signature() {
        for (signature, expected) in [
            ("init()", vec![false]),
            ("transferOwnership(address)", vec![true]),
            ("grantRole(bytes32,address)", vec![false, true]),
            ("init(uint8,bytes,address)", vec![false, false, true]),
            (
                "init((address,(bool,address)),address)",
                vec![true, false, true, true],
            ),
            ("init((address,string),address)", vec![false, true]),
            ("init((address,bool)[],address)", vec![false, true]),
            (
                "init(address[2],address[],address)",
                vec![true, true, false, true],
            ),
            ("init(address,(bool,address)[2],address)", vec![true]),
            ("init(address,address[2][2],address)", vec![true]),
            (
                "init(bytes[2],address[2][],address)",
                vec![false, false, true],
            ),
            ("init", vec![]),
        ] {
            assert_eq!(address_words(signature), expected, "{signature}");
        }
    }
}
