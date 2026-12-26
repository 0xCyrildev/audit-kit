use realism_gate::engine::{Options, analyze};
use realism_gate::project::Project;

const VAULT: &str = r#"
contract Vault {
  mapping(address => uint256) public bal; address public owner;
  constructor() { owner = msg.sender; }
  function deposit() external payable { bal[msg.sender] += msg.value; }
  function sweep(address to) external { require(msg.sender == owner); payable(to).transfer(address(this).balance); }
}
"#;

fn both(set_up: &str, exploit: &str) -> [Vec<String>; 2] {
    let test = format!(
        r#"contract PocTest is Test {{
  Vault v; address attacker = makeAddr("attacker"); address user = address(0xBEEF);
  function setUp() public {{ {set_up} }}
  function test_drain() public {{
    uint256 b = attacker.balance;
    {exploit}
    assertGt(attacker.balance, b);
  }}
}}"#
    );
    let head = "pragma solidity ^0.8.20;\nimport \"forge-std/Test.sol\";\n";
    let single = format!("{head}{VAULT}{test}\n");
    let imported = format!("{head}import \"../src/Vault.sol\";\n{test}\n");
    [single, imported].map(|src| {
        let project = Project::from_sources(&[("test/Poc.t.sol", &src)]);
        let report = analyze(&project, None, &Options::default());
        assert!(report.parse_errors.is_empty(), "{:?}", report.parse_errors);
        report
            .active()
            .filter(|f| f.rule == "RG02")
            .map(|f| f.message.clone())
            .collect()
    })
}

const DEPLOY: &str = "vm.prank(user); v = new Vault();";

#[test]
fn a_gated_call_as_the_deployer_is_a_privileged_step() {
    for (set_up, exploit) in [
        (DEPLOY, "vm.prank(user); v.sweep(attacker);"),
        (
            "vm.startPrank(user); v = new Vault(); vm.stopPrank();",
            "vm.startPrank(user); v.sweep(attacker); vm.stopPrank();",
        ),
        (
            DEPLOY,
            "vm.startPrank(user); v.deposit(); v.sweep(attacker);",
        ),
    ] {
        for found in both(set_up, exploit) {
            assert_eq!(found.len(), 1, "{exploit}: {found:?}");
            assert!(
                found[0].contains("`user`") && found[0].contains("deployed `v` (Vault)"),
                "{}",
                found[0]
            );
            assert!(found[0].contains("`sweep`"), "{}", found[0]);
        }
    }
}

#[test]
fn an_ordinary_call_as_the_deployer_is_not() {
    for (set_up, exploit) in [
        // The deployer acts as a plain user.
        (DEPLOY, "vm.prank(user); v.deposit(); v.sweep(attacker);"),
        // Another address makes the gated call: the bug may be the missing gate.
        (DEPLOY, "vm.prank(attacker); v.sweep(attacker);"),
        // The pranked address deployed nothing.
        ("v = new Vault();", "vm.prank(user); v.sweep(attacker);"),
        // Control was given away before the exploit.
        (
            "vm.startPrank(user); v = new Vault(); v.transferOwnership(address(1)); vm.stopPrank();",
            "vm.prank(user); v.sweep(attacker);",
        ),
    ] {
        for found in both(set_up, exploit) {
            assert!(found.is_empty(), "{set_up} {exploit}: {found:?}");
        }
    }
}

#[test]
fn a_gated_call_on_the_authors_own_helper_is_not() {
    let src = r#"pragma solidity ^0.8.20;
import "forge-std/Test.sol";
interface IVault { function withdraw() external; }
contract Drainer {
  IVault v; address me;
  constructor(IVault t) { v = t; me = msg.sender; }
  function run() external { v.withdraw(); }
  receive() external payable { v.withdraw(); }
  function sweep() external { require(msg.sender == me); payable(me).transfer(address(this).balance); }
}
contract PocTest is Test {
  IVault v = IVault(0x00000000000000000000000000000000000000A1); address user = address(0xBEEF);
  function test_drain() public {
    uint256 b = user.balance;
    vm.startPrank(user);
    Drainer d = new Drainer(v);
    d.run();
    d.sweep();
    assertGt(user.balance, b);
  }
}
"#;
    let project = Project::from_sources(&[("test/Poc.t.sol", src)]);
    let report = analyze(&project, None, &Options::default());
    let found: Vec<_> = report.active().filter(|f| f.rule == "RG02").collect();
    assert!(found.is_empty(), "{found:?}");
}
