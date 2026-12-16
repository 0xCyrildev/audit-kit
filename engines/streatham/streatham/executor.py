"""Dispatch a Streatham brief to an independent agent process.

The harness writes briefs; this module is the executor that hands one to a fresh agent
context and brings structured claims back. It is deliberately narrow:

* only registered agent CLIs are launched, never an arbitrary command;
* a real launch requires ``--run``: the default prints the exact command;
* the child runs with ``STR_AGENT=1`` and a prompt that forbids dispatching again, and a
  nested dispatch refuses - the executor cannot fork-bomb itself;
* the child's cwd is the engagement state directory, not the target, so a read-only target
  stays read-only;
* stdout is kept verbatim, the last JSON array of claim objects is extracted, and nothing is
  submitted unless ``--submit`` is given - and then every claim still goes through the ordinary
  store gates (reserved fields, self-doubt, mandate, corpus citations, target evidence refs).

A dispatched claim is not trusted because an agent produced it. It enters the same
challenge and triage pipeline as any other.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import uuid
from pathlib import Path

from .errors import StreathamError
from .store import CHALLENGE_ATTACKS
from .util import append_jsonl, ensure_dir, utc_now, write_json

# Verified against each CLI's own --help on this machine:
#   claude -p PROMPT · codex exec PROMPT · opencode run PROMPT · qoder -p PROMPT
AGENTS = {
    "claude": ["claude", "-p", "{prompt}"],
    # Read-only: no Bash, no edits, no subagents. The precise mode for a review.
    "claude-readonly": ["claude", "-p", "{prompt}",
                        "--allowedTools", "Read,Grep,Glob"],
    "codex": ["codex", "exec", "{prompt}"],
    "opencode": ["opencode", "run", "{prompt}"],
    "qoder": ["qoder", "-p", "{prompt}"],
}

FORBIDDEN = (
    "/home/zeroxcyril/hunt",
    "/home/zeroxcyril/rouge-kali-state",
    "/home/zeroxcyril/Downloads",
)


class ExecutorError(StreathamError):
    """The dispatch could not be built or refused to run."""


def build_command(agent: str, prompt: str, agents: dict | None = None) -> list:
    spec = (agents or AGENTS).get(agent)
    if not spec:
        raise ExecutorError(
            f"unknown agent {agent!r}; registered: {', '.join(sorted(agents or AGENTS))}"
        )
    return [part.format(prompt=prompt) for part in spec]


def build_prompt(brief_path: Path, target_root: Path | None, role_id: str,
                 claim: dict | None = None, forbidden=FORBIDDEN) -> str:
    target = str(target_root) if target_root else "(no target tree configured)"
    blocked = "\n".join(f"- {path}" for path in forbidden)
    if claim is not None:
        return f"""You are an independent adversarial reviewer filling the role {role_id}.

Read your brief first: {brief_path}
Target source tree (read-only): {target}

Your task is to ATTACK the claim below, not to restate it. Read its cited evidence
in the target and find the strongest concrete reason it is wrong: a false
precondition, a mitigation it missed, evidence that does not support the
hypothesis, or a reachability gap.

Claim under challenge:
{json.dumps(claim, indent=2, sort_keys=True)}

Rules:
- STATIC review only. Do not run, build, install or modify the target.
- Never look outside the target tree and your brief. Do not read:
{blocked}
- Do not dispatch another agent. Nested dispatch is refused.
- Name what you actually reviewed in the basis.

Return ONLY a JSON array with one challenge object (no prose):
{{"attack_type": "<one of: {', '.join(sorted(CHALLENGE_ATTACKS))}>",
  "argument": "the strongest specific reason the claim is wrong",
  "basis": "the files and lines you reviewed"}}
"""
    return f"""You are an independent security specialist filling the role {role_id}.

Read your brief first: {brief_path}
Target source tree (read-only): {target}

Rules:
- STATIC review only. Do not run, build, install or modify the target.
- Never look outside the target tree and your brief. Do not read:
{blocked}
- Do not dispatch another agent. Nested dispatch is refused.
- One hypothesis per claim. Every claim needs specific evidence with file:line refs
  that resolve in the target, and a self_doubt naming the observation that would
  falsify it.
- Stay inside the role mandate in the brief.

Return ONLY a JSON array of claim objects (no prose), each:
{{"target_component": "...", "asset_id": "...", "claim_type": "vulnerability|control_observation|recon_observation",
  "attack_class": "...", "origin": "specialist", "technique": "...",
  "hypothesis": "one specific sentence", 
  "evidence": [{{"kind": "code", "ref": "path/to/file.ts:123", "note": "what the code shows"}}],
  "self_doubt": "the concrete observation that would falsify this",
  "produced_by": "{role_id}"}}
"""


def build_response_prompt(brief_path: Path, target_root: Path | None, role_id: str,
                          claim: dict, challenge: dict, forbidden=FORBIDDEN) -> str:
    """Ask the claim's author to answer the open challenge, in a checkable shape."""
    target = str(target_root) if target_root else "(no target tree configured)"
    blocked = "\n".join(f"- {path}" for path in forbidden)
    return f"""You are {role_id}, the author of claim {claim['id']}. A challenger has attacked it.

Read your brief first: {brief_path}
Target source tree (read-only): {target}

The challenge ({challenge['id']}, {challenge.get('attack_type')}):
{challenge.get('argument')}

The challenger's basis:
{challenge.get('basis')}

Answer it from the code, not from the claim's summary. Re-read every cited line before you
choose. You may:
- `rebut` only if you can name the observation that defeats the challenge, with evidence that
  resolves in the target; or
- `concede` if the challenge is right. A concession rejects the claim; that is the honest
  outcome, not a failure.

Rules:
- STATIC review only. Do not run, build, install or modify the target.
- Never look outside the target tree and your brief. Do not read:
{blocked}
- Do not dispatch another agent. Nested dispatch is refused.
- Your argument is stored verbatim. It must be specific to this challenge.

Return ONLY this JSON object, no prose and no markdown fence:
{{"outcome": "rebut|concede",
  "argument": "what you re-read and why the challenge holds or fails",
  "evidence": [{{"kind": "code", "ref": "path/to/file.ts:123", "note": "what the line shows"}}]}}
"""


def build_batch_prompt(dispatch: dict, brief_path: Path, target_root: Path | None,
                       statement: str, forbidden=FORBIDDEN,
                       guide_path: Path | None = None) -> str:
    """The prompt for a labeled coverage batch.

    The readback contract is the point of this prompt. An auditor that reports what it covered
    in a shape the harness can check makes the tick traceable; free prose cannot be checked, so
    it cannot tick.
    """
    target = str(target_root) if target_root else "(no target tree configured)"
    blocked = "\n".join(f"- {path}" for path in forbidden)
    items = "\n".join(
        f"{row['label']}: [{row['list']}] {row['item']} — {row['text']}"
        + (f"  (path: {row['path']})" if row.get("path") else "")
        + (f"  (symbol: {row['symbol']})" if row.get("symbol") else "")
        for row in dispatch.get("items") or []
    )
    return f"""You are an independent security specialist filling the role {dispatch['role']}.

Read your brief first: {brief_path}
False-positive discipline (read before calling a finding real): {guide_path or "(not installed)"}

The engagement's security property - the boundary every finding must sit inside:
{statement or "(no property paragraph was written; treat the brief's scope as the boundary)"}

Your batch. You are the auditor, not the coordinator. Audit each labeled item and report what
you actually covered; the harness ticks the ledger from your readback, never from your prose.

{items}

Why this batch, now: {dispatch.get('why') or '(no justification recorded)'}

Target source tree (read-only): {target}

Rules:
- STATIC review only. Do not run, build, install or modify the target.
- Read the code. A keyword match is a hypothesis; only reading the path to a consequence
  makes it evidence. Do not report an item as audited because a pattern was found.
- One hypothesis per finding. Every finding needs specific evidence with file:line refs that
  resolve in the target, a self_doubt naming the observation that would falsify it, and a
  `property` field naming the P-#### item it violates.
- For each labeled item choose exactly one verdict: `audited` (you read it and can argue the
  result), `deferred` (you could not cover it honestly - say what narrower scope you need),
  or `skipped` (on reading, it is out of scope or already covered - say why).
- Honest deferral is expected and costs one dispatch. A false `audited` is worse than an open
  item because it bakes in assurance nobody earned.
- Never look outside the target tree and your brief. Do not read:
{blocked}
- Do not dispatch another agent. Nested dispatch is refused.

Return ONLY this JSON object, no prose and no markdown fence:
{{"readback": [
  {{"label": "A", "desc": "<the item text, echoed>", "verdict": "audited",
    "note": "what you read and what it shows, with file:line", "evidence": ["path:line"]}},
  {{"label": "B", "desc": "<the item text, echoed>", "verdict": "deferred",
    "reason": "what narrower scope or material this needs"}}
 ],
 "findings": [ <claim objects, each with a property anchor> ],
 "proposed_items": [{{"list": "failure_mode|property|code_location|spec_statement",
                     "text": "...", "path": "...", "symbol": "..."}}],
 "missing": ["material you needed that is not in the target"],
 "out_of_batch": ["anything you noticed that the batch did not ask about"]}}
"""


def dispatch_batch(orch, role: str, agent: str, batch_rows: list, why: str,
                   run: bool = False, timeout: int = 900, agents: dict | None = None,
                   runner=None, submit: bool = True, readback_file=None) -> dict:
    """Launch one labeled batch and fold its readback into the coverage ledger.

    Dry-run by default: the command and prompt are printed, nothing is launched. A real run
    still goes through the ordinary claim gates for every finding, and a batch with no
    parseable readback ticks nothing.
    """
    from .coverage import (apply_readback, complete_dispatch, create_dispatch,
                           parse_readback, summary)
    from . import properties as P

    if role not in orch.agents:
        raise ExecutorError(f"{role} is not in this engagement's dispatched agents")
    dispatch = create_dispatch(orch.root, role, agent, batch_rows, why)
    brief = orch.brief(role, 1)
    brief_path = orch.root / "briefs" / f"{role.replace('.', '_')}-p1.json"
    statement = P.read_statement(orch.root)
    guide = Path(orch.home) / "knowledge" / "fp-guide.md"
    prompt = build_batch_prompt(dispatch, brief_path, orch.target_root, statement,
                                guide_path=guide if guide.is_file() else None)
    command = build_command(agent, prompt, agents=agents)
    from .coverage import annotate_dispatch
    annotate_dispatch(orch.root, dispatch["id"], command=command, brief=str(brief_path),
                      prompt_sha256=hashlib.sha256(prompt.encode("utf-8")).hexdigest())
    record = {"dispatch": dispatch, "prompt": prompt, "command": command,
              "ran": False, "note": "dry run: nothing was launched; pass --run to execute"}
    if not run:
        return record
    if os.environ.get("STR_AGENT") == "1":
        raise ExecutorError("a dispatched agent may not dispatch another agent")
    env = dict(os.environ, STR_AGENT="1")
    lease = orch.budget.begin(role) if getattr(orch, "budget", None) is not None else None
    try:
        completed = (runner or subprocess.run)(
            command, capture_output=True, text=True, timeout=timeout, env=env,
            cwd=str(orch.root),
        )
    except subprocess.TimeoutExpired as exc:
        if lease is not None:
            orch.budget.end(lease)
        complete_dispatch(orch.root, dispatch["id"], status="timeout",
                          error=f"timed out after {timeout}s")
        record.update({"ran": True, "error": f"timed out after {timeout}s",
                       "stdout": (exc.stdout or "")[:4000] if isinstance(exc.stdout, str) else ""})
        return record
    except OSError as exc:
        if lease is not None:
            orch.budget.end(lease)
        complete_dispatch(orch.root, dispatch["id"], status="failed",
                          error=f"could not launch {agent}: {exc}")
        record.update({"ran": False, "error": f"could not launch {agent}: {exc}"})
        return record
    if lease is not None:
        orch.budget.end(lease)

    out_dir = ensure_dir(orch.root / "dispatch")
    stdout_path = out_dir / f"{dispatch['id']}.stdout.txt"
    stdout_path.write_text(completed.stdout or "", encoding="utf-8")
    if completed.stderr:
        (out_dir / f"{dispatch['id']}.stderr.txt").write_text(completed.stderr, encoding="utf-8")
    readback = None
    if readback_file:
        import json as _json
        readback = _json.loads(Path(readback_file).read_text(encoding="utf-8"))
    if readback is None:
        readback = parse_readback(completed.stdout or "")
    record.update({"ran": True, "returncode": completed.returncode,
                   "stdout": str(stdout_path), "readback": readback})

    findings = list((readback or {}).get("findings") or [])
    if not readback:
        # Findings may still be present as a bare array; no readback means no tick.
        findings = findings or extract_records(completed.stdout or "")
        complete_dispatch(orch.root, dispatch["id"], status="no-readback",
                          returncode=completed.returncode, stdout=str(stdout_path))
        record["error"] = ("the agent returned no readback object; nothing was ticked. "
                           "Its findings, if any, are still submitted below.")
    else:
        record["readback_result"] = apply_readback(
            orch.root, dispatch["id"], readback, target_root=orch.target_root)
        complete_dispatch(orch.root, dispatch["id"], returncode=completed.returncode,
                          stdout=str(stdout_path))

    role_obj = orch.roles.get(role)
    record["submitted"], record["refused_findings"] = [], []
    if not submit:
        if findings:
            record["not_submitted"] = len(findings)
    else:
        for claim in findings:
            if not isinstance(claim, dict):
                continue
            anchor = claim.get("property")
            if anchor:
                problem = P.anchor_problem(orch.root, anchor)
                if problem:
                    claim = dict(claim)
                    claim.pop("property", None)
                    record["refused_findings"].append({"anchor": anchor, "problem": problem})
            try:
                stored = orch.store.submit(claim, role=role_obj)
                record["submitted"].append({"id": stored["id"], "status": stored["status"]})
            except Exception as exc:  # noqa: BLE001 - one bad finding does not stop the batch
                record["refused_findings"].append(
                    {"claim": claim.get("hypothesis", "")[:120], "problem": str(exc)})

    proposed = (readback or {}).get("proposed_items") or []
    if proposed:
        result = P.append_many(orch.root, proposed, target_root=orch.target_root)
        record["proposed_items"] = {
            "stored": [row["id"] for row in result["stored"]],
            "duplicates": result["duplicates"],
            "refused": result["refused"],
        }
    missing = (readback or {}).get("missing") or []
    if missing:
        path = orch.root / "missing.md"
        with open(path, "a", encoding="utf-8") as fh:
            for item in missing:
                fh.write(f"- [{dispatch['id']}] {item}\n")
        record["missing"] = missing
    record["coverage"] = summary(orch.root)
    return record


def extract_records(stdout: str) -> list:
    """The last JSON array of objects in the output, or [] when there is none."""
    decoder = json.JSONDecoder()
    text = stdout or ""
    best: list = []
    index = 0
    while True:
        start = text.find("[", index)
        if start < 0:
            return best
        try:
            value, end = decoder.raw_decode(text[start:])
        except ValueError:
            index = start + 1
            continue
        if isinstance(value, list) and all(isinstance(row, dict) for row in value):
            best = value
        index = start + max(end, 1)


def extract_object(stdout: str) -> dict | None:
    """The last JSON object in the output, or None when there is none."""
    decoder = json.JSONDecoder()
    text = stdout or ""
    best = None
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return best
        try:
            value, end = decoder.raw_decode(text[start:])
        except ValueError:
            index = start + 1
            continue
        if isinstance(value, dict):
            best = value
        index = start + max(end, 1)


def dispatch(orch, role: str, pass_no: int, agent: str, run: bool = False,
             submit: bool = False, timeout: int = 900, agents: dict | None = None,
             runner=None, task: str = "analyze", claim_id: str | None = None,
             challenge_id: str | None = None) -> dict:
    """Brief the role, optionally launch the agent, and return a dispatch record.

    ``task="analyze"`` asks for claim objects; ``task="challenge"`` asks the agent to
    attack ``claim_id`` and returns challenge objects; ``task="respond"`` asks the claim's
    author to answer ``challenge_id``.
    """
    role_obj = orch.roles.get(role)
    if role not in orch.agents:
        raise ExecutorError(f"{role} is not in this engagement's dispatched agents")
    if task not in {"analyze", "challenge", "respond"}:
        raise ExecutorError(f"unknown task {task!r}")
    claim = None
    challenge = None
    if task == "challenge":
        if not claim_id:
            raise ExecutorError("a challenge dispatch needs --claim")
        claim = orch.store.verified_claim(claim_id)
    elif task == "respond":
        if not challenge_id:
            raise ExecutorError("a response dispatch needs --challenge")
        challenge = orch.store.challenge(challenge_id)
        claim = orch.store.verified_claim(challenge["claim_id"])
        if claim.get("produced_by") != role:
            raise ExecutorError(
                f"only {claim.get('produced_by')} may answer {challenge_id}; {role} is not the author"
            )
        if claim.get("status") != "challenged":
            raise ExecutorError(f"{claim['id']} is {claim.get('status')}; there is no open challenge")
    brief = orch.brief(role, pass_no)
    brief_path = orch.root / "briefs" / f"{role.replace('.', '_')}-p{pass_no}.json"
    if task == "respond":
        prompt = build_response_prompt(brief_path, orch.target_root, role, claim, challenge)
    else:
        prompt = build_prompt(brief_path, orch.target_root, role, claim=claim)
    command = build_command(agent, prompt, agents=agents)
    context = os.environ.get("STREATHAM_CONTEXT")
    if run and not context:
        context = f"dispatch-{uuid.uuid4()}"
    record = {
        "event": "dispatch", "role": role, "pass": pass_no, "agent": agent, "context": context,
        "task": task, "claim": claim_id, "challenge": challenge_id, "brief": str(brief_path),
        "command": command, "ran": False, "claims": 0, "submitted": [], "filed": [],
        "responded": None, "errors": [],
        "at": utc_now(),
    }
    if not run:
        record["note"] = "dry run: nothing was launched; pass --run to execute"
        if task == "respond":
            record["prompt"] = prompt
        return record
    if os.environ.get("STR_AGENT") == "1":
        raise ExecutorError("a dispatched agent may not dispatch another agent")
    if not brief.get("role"):
        raise ExecutorError("the brief was not written")

    env = dict(os.environ, STR_AGENT="1")
    if context:
        env["STREATHAM_CONTEXT"] = context
    cwd = str(orch.root)
    # Metered like a pass: the orchestrator measures wall time around the subprocess.
    lease = orch.budget.begin(role) if getattr(orch, "budget", None) is not None else None
    try:
        completed = (runner or subprocess.run)(
            command, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd,
        )
    except subprocess.TimeoutExpired as exc:
        if lease is not None:
            orch.budget.end(lease)
        record.update({"ran": True, "error": f"timed out after {timeout}s",
                       "stdout": (exc.stdout or "")[:4000] if isinstance(exc.stdout, str) else ""})
        append_jsonl(orch.root / "dispatch.jsonl", record)
        return record
    except OSError as exc:
        if lease is not None:
            orch.budget.end(lease)
        record.update({"ran": False, "error": f"could not launch {agent}: {exc}"})
        append_jsonl(orch.root / "dispatch.jsonl", record)
        return record
    if lease is not None:
        # API calls inside the child are not measurable from here; only wall time is charged.
        orch.budget.end(lease)

    out_dir = ensure_dir(orch.root / "dispatch")
    stem = f"{role.replace('.', '_')}-p{pass_no}-{agent}"
    if task == "respond":
        stem += f"-{challenge_id}"
    stdout_path = out_dir / f"{stem}.stdout.txt"
    stdout_path.write_text(completed.stdout or "", encoding="utf-8")
    if task == "respond":
        response = extract_object(completed.stdout or "")
        claims = []
        write_json(out_dir / f"{stem}.response.json", response or {})
        record["response_object"] = response
    else:
        claims = extract_records(completed.stdout or "")
        write_json(out_dir / f"{stem}.claims.json", claims)
    record.update({
        "ran": True, "returncode": completed.returncode,
        "stdout": str(stdout_path),
        "claims": len(claims),
    })
    if task != "respond":
        record["claims_file"] = str(out_dir / f"{stem}.claims.json")
    if completed.stderr:
        (out_dir / f"{stem}.stderr.txt").write_text(completed.stderr, encoding="utf-8")
    if submit and task == "analyze":
        for claim in claims:
            try:
                stored = orch.store.submit(claim, role=role_obj)
                record["submitted"].append({"id": stored["id"], "status": stored["status"]})
            except Exception as exc:  # noqa: BLE001 - one bad claim does not stop the batch
                record["errors"].append(f"{type(exc).__name__}: {exc}")
    elif submit and task == "challenge":
        for row in claims:
            try:
                filed = orch.store.add_challenge(
                    claim_id, challenger=role,
                    attack_type=row.get("attack_type"),
                    argument=row.get("argument") or "",
                    basis=row.get("basis") or "",
                    actor="dispatch",
                )
                record["filed"].append(filed["id"])
            except Exception as exc:  # noqa: BLE001
                record["errors"].append(f"{type(exc).__name__}: {exc}")
    elif submit and task == "respond":
        response = record.get("response_object") or {}
        try:
            stored = orch.store.respond(
                challenge_id, responder=role,
                outcome=str(response.get("outcome") or "").strip().lower(),
                argument=str(response.get("argument") or ""),
                evidence_added=response.get("evidence") or [],
            )
            record["responded"] = {
                "challenge": challenge_id, "outcome": stored["outcome"],
                "response": stored["id"], "claim_status": orch.store.get(claim["id"])["status"],
            }
        except Exception as exc:  # noqa: BLE001 - a malformed answer leaves the challenge open
            record["errors"].append(f"{type(exc).__name__}: {exc}")
    append_jsonl(orch.root / "dispatch.jsonl", record)
    return record
