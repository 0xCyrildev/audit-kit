use realism_gate::engine::{Options, analyze};
use realism_gate::finding::Severity;
use realism_gate::project::Project;

fn check_with(members: &str, step: &str) -> Vec<(String, String)> {
    let src = format!(
        r#"pragma solidity ^0.8.20;
import "forge-std/Test.sol";
import "../src/Vault.sol";
contract PocTest is Test {{
  Vault vault; address attacker = makeAddr("attacker"); address owner = makeAddr("owner");
  {members}
  function setUp() public {{ vm.prank(owner); vault = new Vault(); }}
  function test_drain() public {{
    uint256 b = attacker.balance;
    {step}
    vault.sweep(attacker);
    assertGt(attacker.balance, b);
  }}
}}
"#
    );
    let project = Project::from_sources(&[("test/Poc.t.sol", &src)]);
    let report = analyze(&project, None, &Options::default());
    assert!(report.parse_errors.is_empty(), "{:?}", report.parse_errors);
    report
        .active()
        .map(|f| (f.rule.to_string(), f.message.clone()))
        .collect()
}

fn rules(step: &str) -> Vec<String> {
    let mut r: Vec<String> = check_with("", step).into_iter().map(|(r, _)| r).collect();
    r.sort_unstable();
    r.dedup();
    r
}

const PRANK: &[&str] = &[
    r#"address(vm).call(abi.encodeWithSignature("prank(address)", owner));"#,
    r#"(bool ok,) = address(vm).call(abi.encodeWithSignature("startPrank(address)", owner)); ok;"#,
    r#"address(vm).call(abi.encodeWithSelector(vm.prank.selector, owner));"#,
    r#"address(vm).call(abi.encodeWithSelector(Vm.prank.selector, owner));"#,
    r#"address(vm).call(abi.encodeWithSelector(bytes4(keccak256("prank(address)")), owner));"#,
    r#"address(vm).call(abi.encodeWithSelector(bytes4(keccak256(bytes("prank(address)"))), owner));"#,
    r#"address(vm).call(abi.encodeWithSelector(0xca669fa7, owner));"#,
    r#"address(vm).call(abi.encodeCall(vm.prank, (owner)));"#,
    r#"address(vm).call(abi.encodePacked(vm.prank.selector, abi.encode(owner)));"#,
    r#"payable(address(vm)).call{gas: 1000000}(abi.encodeWithSignature("prank(address)", owner));"#,
    r#"address(vm).staticcall(abi.encodeWithSignature("prank(address)", owner));"#,
    // The literal cheatcode address, and the hash it comes from.
    r#"address(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D).call(abi.encodeWithSignature("prank(address)", owner));"#,
    r#"address(uint160(uint256(keccak256("hevm cheat code")))).call(abi.encodeWithSignature("prank(address)", owner));"#,
    r#"VM_ADDRESS.call(abi.encodeWithSignature("prank(address)", owner));"#,
    // Simple aliases of the address and of the payload.
    r#"address c = address(vm); c.call(abi.encodeWithSignature("prank(address)", owner));"#,
    r#"address a = address(vm); address c = a; bytes memory d = abi.encodeWithSignature("prank(address)", owner); c.call(d);"#,
    r#"Vm z = Vm(address(vm)); z.prank(owner);"#,
    // The address is out of reach, but the payload names the cheatcode.
    r#"config.cheats().call(abi.encodeWithSignature("prank(address)", owner));"#,
];

#[test]
fn a_prank_through_a_low_level_call_is_a_prank() {
    assert_eq!(rules("vm.prank(owner);"), ["RG02"], "the direct form");
    for step in PRANK {
        assert_eq!(rules(step), ["RG02"], "{step}");
    }
}

#[test]
fn a_store_or_deal_through_a_low_level_call_is_the_same_cheatcode() {
    for (direct, low) in [
        (
            "vm.store(address(vault), bytes32(0), bytes32(uint256(1)));",
            r#"address(vm).call(abi.encodeWithSignature("store(address,bytes32,bytes32)", address(vault), bytes32(0), bytes32(uint256(1))));"#,
        ),
        (
            "vm.store(address(vault), bytes32(0), bytes32(uint256(1)));",
            "address(vm).call(abi.encodeCall(vm.store, (address(vault), bytes32(0), bytes32(uint256(1)))));",
        ),
        (
            "vm.deal(address(vault), 1 ether);",
            "address(vm).call(abi.encodeWithSelector(vm.deal.selector, address(vault), 1 ether));",
        ),
        (
            "vm.etch(address(vault), hex\"00\");",
            r#"address(vm).call(abi.encodeWithSignature("etch(address,bytes)", address(vault), hex"00"));"#,
        ),
    ] {
        let want = rules(direct);
        assert!(!want.is_empty(), "{direct}");
        assert_eq!(rules(low), want, "{low}");
    }
}

#[test]
fn the_alias_can_be_a_state_variable_or_a_constant() {
    for member in [
        "address c = address(vm);",
        "address constant c = 0x7109709ECfa91a80626fF3989D68f67F5b1DD12D;",
    ] {
        let found = check_with(
            member,
            r#"c.call(abi.encodeWithSignature("prank(address)", owner));"#,
        );
        assert!(found.iter().any(|(r, _)| r == "RG02"), "{member} {found:?}");
    }
}

#[test]
fn an_unreadable_payload_is_reported() {
    for step in [
        "address(vm).call(data());",
        "address(vm).call(abi.encodeWithSelector(pick(1), owner));",
        "address(vm).call(hex\"ca669fa7\");",
        "address(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D).call(msg.data);",
    ] {
        let found = check_with("", step);
        let hit = found.iter().find(|(r, _)| r == "RG04");
        let (_, message) = hit.unwrap_or_else(|| panic!("{step}: {found:?}"));
        assert!(message.contains("cannot read"), "{message}");
    }
}

#[test]
fn a_low_level_call_to_another_contract_is_left_alone() {
    for step in [
        "vm.prank(attacker); address(vault).call(abi.encodeWithSignature(\"withdraw(uint256)\", 1));",
        "vm.prank(attacker); address(vault).call(payload);",
        "vm.prank(attacker); payable(attacker).call{value: 1}(\"\");",
        // A target may have a function with a cheatcode's name but not its
        // signature.
        "vm.prank(attacker); address(vault).call(abi.encodeWithSignature(\"store(uint256)\", 1));",
    ] {
        let found = rules(step);
        assert!(
            !found.iter().any(|r| r == "RG02" || r == "RG04"),
            "{step}: {found:?}"
        );
    }
}

#[test]
fn an_expectation_through_a_low_level_call_is_an_assertion() {
    let src = r#"contract T { function test_x() public { address(vm).call(abi.encodeWithSignature("expectRevert()")); target.go(); } }"#;
    let project = Project::from_sources(&[("test/T.t.sol", src)]);
    let report = analyze(&project, None, &Options::default());
    let rules: Vec<&str> = report.active().map(|f| f.rule).collect();
    assert_eq!(rules, ["RG18"]);
}

fn rg02(src: &str) -> Vec<(Severity, String)> {
    let project = Project::from_sources(&[("test/Poc.t.sol", src)]);
    let report = analyze(&project, None, &Options::default());
    assert!(report.parse_errors.is_empty(), "{:?}", report.parse_errors);
    report
        .active()
        .filter(|f| f.rule == "RG02")
        .map(|f| (f.gate, f.evidence.clone()))
        .collect()
}

fn exploit(step: &str) -> String {
    format!(
        r#"pragma solidity ^0.8.20;
import "forge-std/Test.sol";
import "../src/Vault.sol";
contract PocTest is Test {{
  Vault vault; address attacker = makeAddr("attacker"); address owner = makeAddr("owner");
  function setUp() public {{ vm.prank(owner); vault = new Vault(); }}
  function test_drain() public {{
    uint256 b = attacker.balance;
    {step}
    vault.sweep(attacker);
    assertGt(attacker.balance, b);
  }}
}}
"#
    )
}

#[test]
fn a_prank_hidden_in_a_low_level_call_is_an_error() {
    for step in PRANK {
        // An alias of the interface is ordinary code: `Vm z = Vm(address(vm))`.
        let want = if step.contains("z.prank(owner)") {
            Severity::Warn
        } else {
            Severity::Error
        };
        let found = rg02(&exploit(step));
        assert_eq!(found.len(), 1, "{step}: {found:?}");
        assert_eq!(found[0].0, want, "{step}");
    }
    for step in [
        "vm.prank(owner);",
        "vm.startPrank(owner);",
        "hoax(owner);",
        "vm.prank(owner); vault.sync(); vm.prank(owner);",
    ] {
        let found = rg02(&exploit(step));
        assert_eq!(found.len(), 1, "{step}: {found:?}");
        assert_eq!(found[0].0, Severity::Warn, "{step}");
    }
}

#[test]
fn a_plain_prank_does_not_cover_for_a_hidden_one() {
    let hidden = r#"address(vm).call(abi.encodeWithSignature("prank(address)", owner));"#;
    for step in [
        format!("vm.prank(owner); vault.sync(); {hidden}"),
        format!("{hidden} vault.sync(); vm.prank(owner);"),
    ] {
        let found = rg02(&exploit(&step));
        assert_eq!(found.len(), 1, "{step}: {found:?}");
        assert_eq!(found[0].0, Severity::Error, "{step}");
        assert!(found[0].1.contains("encodeWithSignature"), "{}", found[0].1);
    }
}

#[test]
fn a_hidden_prank_as_the_attacker_is_not_a_privileged_step() {
    let step = r#"address(vm).call(abi.encodeWithSignature("prank(address)", attacker));"#;
    assert_eq!(rg02(&exploit(step)), []);
}

#[test]
fn a_hidden_prank_in_the_pocs_own_contract_is_an_error() {
    let src = |prank: &str| {
        format!(
            r#"pragma solidity ^0.8.20;
import "forge-std/Test.sol";
import "../src/Vault.sol";
contract Runner is Test {{
  function run(Vault vault, address owner, address to) external {{ {prank} vault.sweep(to); }}
}}
contract PocTest is Test {{
  Vault vault; Runner runner; address attacker = makeAddr("attacker"); address owner = makeAddr("owner");
  function setUp() public {{ vm.prank(owner); vault = new Vault(); runner = new Runner(); }}
  function test_drain() public {{
    uint256 b = attacker.balance;
    runner.run(vault, owner, attacker);
    assertGt(attacker.balance, b);
  }}
}}
"#
        )
    };
    let plain = rg02(&src("vm.prank(owner);"));
    assert_eq!(plain.len(), 1, "{plain:?}");
    assert_eq!(plain[0].0, Severity::Warn);
    let hidden = rg02(&src(
        r#"address(vm).call(abi.encodeWithSignature("prank(address)", owner));"#,
    ));
    assert_eq!(hidden.len(), 1, "{hidden:?}");
    assert_eq!(hidden[0].0, Severity::Error);
    // Both forms as the same address: one finding each, the hidden one an error.
    let both = rg02(&src(
        r#"vm.prank(owner); vault.sync(); address(vm).call(abi.encodeWithSignature("prank(address)", owner));"#,
    ));
    assert!(both.iter().any(|(s, _)| *s == Severity::Error), "{both:?}");
}
