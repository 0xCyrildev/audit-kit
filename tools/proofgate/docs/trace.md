# trace

`realism-gate trace` runs a Foundry PoC once, in a container, and reports the
cheatcodes that did the attacker's work.

`check` reads the source, so a new way to write an old trick can get past it.
`trace` reads the calls forge recorded. `vm.prank(owner)` looks the same there
whether the test wrote it plainly, hid it in a helper contract or encoded it
into a low-level call.

It is not a validity oracle. "Nothing found" means that no cheatcode it models
changed the target's storage, code or balance in what these tests ran.

## Use

It needs Docker, or Podman with `--engine podman`. Build the image once; it is
never pulled during a run:

```
realism-gate trace --print-dockerfile | docker build -t realism-gate-trace:1.5.1 -
realism-gate trace --poc test/Poc.t.sol
```

The run has no network, so the image has to hold every compiler the project
needs. The default is 0.8.19, 0.8.20, 0.8.24, 0.8.26, 0.8.28 and 0.8.30. For
others, add `--build-arg SOLC="0.7.6 0.8.17"` to `docker build`.

| Flag | Default | Meaning |
|---|---|---|
| `--poc FILE` | required | the Foundry test to run, relative to the project |
| `--match-test REGEX` | — | passed to `forge test --match-test` |
| `--root DIR` | the current directory | the project |
| `--image NAME` | `realism-gate-trace:1.5.1` | an image with forge 1.5.1; another version is refused |
| `--engine PATH` | `docker` | the container engine |
| `--format text\|json` | `text` | the output |
| `--print-dockerfile` | — | print the Dockerfile of the default image and exit |

| Verdict | Exit | Meaning |
|---|---|---|
| `NOTHING FOUND` | 0 | every test passed, and nothing below was seen |
| `FOUND` | 1 | a cheatcode changed the target's storage, code or balance |
| `INCOMPLETE` | 2 | nothing was found, but a test failed, was skipped or left no full trace, or did something a person has to judge |

A run that could not start, or whose output could not be read, is an error and
also exits 2.

## What it reports

| Rule | In the trace |
|---|---|
| RG04 | `store` writes the target's storage, in the exploit or in `setUp`, including a value that is put back later |
| RG05 | `etch` replaces the target's code, in the exploit or in `setUp` |
| RG06 | `deal` sets the target's balance in the exploit, or `store` gives it a token balance |

Each finding prints the start of the raw call, so you can check the mapping.

A step as a privileged account (RG02) is listed under its own heading, is counted
below the verdict and does not change the verdict or the exit code. That is a
call to the target pranked as an address that deployed it, that its constructor
was given, that `setUp` made an owner or admin, or that is a contract. The trace
shows who acted. It cannot show whether that account would have done so without
the attacker, so check each one yourself. **A PoC that only works because it acts
as the owner is therefore `NOTHING FOUND`, with the step listed.** Repeated calls
to the same function by the same account are listed once, with the first raw call.
An account below 256, such as `address(1)`, counts only where the signature of the
function `setUp` called has an address.

RG02 used to make the verdict `FOUND`. On 47 real PoCs from accepted findings it
raised 46 of the 47 distinct findings: 45 were wrong and 1 was unclear. One AI
reader labelled them, and the sample does not show how many fake PoCs the command
catches.

These are listed as `seen` and do not change the verdict: a prank as any other
account, money for the attacker's own account or contract, and a token balance
for the attacker. A token balance is recognised only when the token's own
`balanceOf` returns the written value and the slot is where a mapping keeps that
holder. This is what forge-std's `deal(token, to, amount)` writes.

These are listed as `to judge` and make the verdict `INCOMPLETE`: a contract the
PoC supplies itself when the trace cannot show which side it is on, and the
cheatcodes that change state in ways this command does not model (`mockCall`,
`broadcast`, `copyStorage`, `loadAllocs`, state snapshots and others).

## Which contract is the target

A contract is matched to its source by its creation code. One declared outside
the PoC, `.t.sol` and `.s.sol` files, `test/` and `script/` is the target, and so
is code that cannot be identified. When every contract comes from the PoC's own
files, the ones `setUp` deployed are the target.

## The container

There is no option to run on the host. Each run gets:

- no network, no capabilities, no new privileges, a read-only file system, and
  limits on processes (512), memory (4 GB), CPUs (2) and time (10 minutes);
- none of your environment variables;
- a copy of the project, read-only. Build output and dotfiles are not copied. From
  `node_modules` only Solidity files, `remappings.txt` and `foundry.toml` are. A
  symbolic link is copied as the file or folder it points to, unless that is
  outside the project or a dotfile;
- one empty directory for the compiler output.

The project's `foundry.toml` is not used. A new one is written with the settings
a PoC needs to compile and run: paths, remappings, compiler and EVM version,
optimizer, block and account numbers, and fuzz and invariant limits. The rest is
left out and named in the output. Forge turned the optimizer on by default before
version 1.0. When the project does not set it and the code is "stack too deep"
without it, the PoC is run again with it on, and the output says so. `ffi`, `fs_permissions`, fork settings and
`always_use_create_2_factory` are always left out. A `forge-config:` comment
may set fuzz and invariant limits; any other one is refused.

A container shares the kernel with your machine. For a PoC you believe to be
hostile, use a virtual machine.

## What it misses

- **Fork tests.** They need a network, so they fail and the verdict is
  `INCOMPLETE`.
- **Paths that did not run.** One run shows one path. A fuzz test leaves the
  trace of one input. An invariant test is never counted as checked.
- **A test that behaves differently here**, for example by reading the block
  number or the version of forge.
- **The test contract as owner.** When the test contract deploys the target and
  attacks it without a prank, nothing is pranked. `check` has RG03 for this.
- **Signatures.** `vm.sign` with the owner's key gives the attacker the owner's
  consent, and the trace does not show whose key it was.
- **Wrong assumptions with no cheatcode**, such as constructor values no
  deployment would use, and missing assertions. The static rules cover some.
- **Solana and Move.**
