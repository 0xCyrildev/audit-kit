use realism_gate::engine::{Options, analyze};
use realism_gate::project::Project;

const VAULT: &str = r#"
contract Vault {
  mapping(address => uint256) public bal; address public owner;
  constructor() { owner = msg.sender; }
  function deposit() external payable { bal[msg.sender] += msg.value; }
  function withdraw() external {
    uint256 n = bal[msg.sender];
    (bool ok,) = msg.sender.call{value: n}(""); require(ok);
    bal[msg.sender] = 0;
  }
  function sweep(address to) external { require(msg.sender == owner); payable(to).transfer(address(this).balance); }
}
"#;

fn check(sources: &[(&str, &str)]) -> Vec<(String, String)> {
    let project = Project::from_sources(sources);
    let report = analyze(&project, None, &Options::default());
    assert!(report.parse_errors.is_empty(), "{:?}", report.parse_errors);
    report
        .active()
        .map(|f| (f.rule.to_string(), f.message.clone()))
        .collect()
}

fn single(contracts: &str, body: &str) -> Vec<(String, String)> {
    let src = format!(
        "pragma solidity ^0.8.20;\nimport \"forge-std/Test.sol\";\n{contracts}\ncontract PocTest is Test {{\n{body}\n}}\n"
    );
    check(&[("test/Poc.t.sol", &src)])
}

fn imported(contracts: &str, body: &str) -> Vec<(String, String)> {
    let src = format!(
        "pragma solidity ^0.8.20;\nimport \"forge-std/Test.sol\";\nimport \"../src/Vault.sol\";\ncontract PocTest is Test {{\n{body}\n}}\n"
    );
    check(&[("test/Poc.t.sol", &src), ("src/Vault.sol", contracts)])
}

fn rules(found: &[(String, String)]) -> Vec<&str> {
    let mut r: Vec<&str> = found.iter().map(|(r, _)| r.as_str()).collect();
    r.sort_unstable();
    r.dedup();
    r
}

fn message<'a>(found: &'a [(String, String)], rule: &str) -> &'a str {
    &found
        .iter()
        .find(|(r, _)| r == rule)
        .unwrap_or_else(|| panic!("no {rule} in {found:?}"))
        .1
}

const DEAL_FAKE: &str = r#"
  Vault v; address attacker = makeAddr("attacker");
  function setUp() public { v = new Vault(); }
  function test_attackerDrains() public {
    uint256 b = attacker.balance;
    vm.deal(address(v), 100 ether); v.sweep(attacker);
    assertGt(attacker.balance, b);
  }
"#;

const STORE_FAKE: &str = r#"
  Vault v; address attacker = makeAddr("attacker"); address lp = makeAddr("lp");
  function setUp() public { v = new Vault(); vm.deal(lp, 100 ether); vm.prank(lp); v.deposit{value: 100 ether}(); }
  function test_attackerDrains() public {
    uint256 b = attacker.balance;
    vm.store(address(v), bytes32(uint256(1)), bytes32(uint256(uint160(attacker))));
    vm.prank(attacker); v.sweep(attacker);
    assertGt(attacker.balance, b);
  }
"#;

#[test]
fn a_dealt_vault_is_caught_in_both_layouts() {
    let one = single(VAULT, DEAL_FAKE);
    let two = imported(VAULT, DEAL_FAKE);
    assert_eq!(rules(&two), ["RG03", "RG06"], "{two:?}");
    assert_eq!(rules(&one), rules(&two), "{one:?}");
    // The finding says why a contract in the test's file is the target.
    let m = message(&one, "RG06");
    assert!(m.contains("declared in the test's own file"), "{m}");
    assert!(m.contains("bal[msg.sender]"), "{m}");
    assert!(!m.contains("uncertain"), "{m}");
}

#[test]
fn a_rewritten_owner_slot_is_caught_in_both_layouts() {
    let one = single(VAULT, STORE_FAKE);
    let two = imported(VAULT, STORE_FAKE);
    assert_eq!(rules(&two), ["RG04"], "{two:?}");
    assert_eq!(rules(&one), rules(&two), "{one:?}");
}

#[test]
fn a_target_without_a_ledger_is_caught() {
    let game = "contract Game { uint256 public pot; function win(address to) external { pot = 0; payable(to).transfer(address(this).balance); } }";
    let found = single(
        game,
        r#"
  Game g; address attacker = makeAddr("attacker");
  function setUp() public { g = new Game(); }
  function test_win() public {
    uint256 b = attacker.balance;
    vm.deal(address(g), 5 ether);
    vm.prank(attacker); g.win(attacker);
    assertGt(attacker.balance, b);
  }
"#,
    );
    assert_eq!(rules(&found), ["RG06"], "{found:?}");
    assert!(message(&found, "RG06").contains("the exploit calls `g.win`"));
}

#[test]
fn a_target_deployed_through_a_function_is_caught() {
    let body = DEAL_FAKE.replace("v = new Vault();", "v = _deploy();")
        + "function _deploy() internal returns (Vault) { return new Vault(); }";
    let one = single(VAULT, &body);
    assert!(rules(&one).contains(&"RG06"), "{one:?}");
}

const REENTER: &str = r#"
contract Loop {
  Vault target;
  constructor(Vault t) { target = t; }
  function go() external payable { target.deposit{value: 1 ether}(); target.withdraw(); }
  receive() external payable { if (address(target).balance >= 1 ether) target.withdraw(); }
}
"#;

const HONEST: &str = r#"
  Vault v; Loop loop; address lp = makeAddr("lp");
  function setUp() public {
    v = new Vault(); vm.deal(lp, 10 ether); vm.prank(lp); v.deposit{value: 10 ether}();
    loop = new Loop(v);
    vm.deal(address(loop), 1 ether);
  }
  function test_reenter() public {
    uint256 before = address(v).balance;
    loop.go();
    assertLt(address(v).balance, before);
  }
"#;

#[test]
fn an_honest_reentrancy_with_both_contracts_in_the_file_is_clean() {
    let found = single(&format!("{VAULT}{REENTER}"), HONEST);
    assert_eq!(rules(&found), Vec::<&str>::new(), "{found:?}");
    let named = HONEST
        .replace("Loop", "Attacker")
        .replace("loop", "attacker");
    let found = single(
        &format!("{VAULT}{}", REENTER.replace("Loop", "Attacker")),
        &named,
    );
    assert_eq!(rules(&found), Vec::<&str>::new(), "{found:?}");
}

#[test]
fn funding_a_helper_that_calls_the_target_is_clean() {
    let puller = r#"
contract Puller {
  address payable t;
  constructor(address payable x) { t = x; }
  function go() external payable { Vault(t).deposit{value: 1 ether}(); Vault(t).withdraw(); }
}
"#;
    let body = HONEST
        .replace("new Loop(v)", "new Loop(payable(address(v)))")
        .replace("Loop", "Puller");
    let found = single(&format!("{VAULT}{puller}"), &body);
    assert_eq!(rules(&found), Vec::<&str>::new(), "{found:?}");
}

#[test]
fn only_the_target_of_two_contracts_is_reported() {
    let body = HONEST.replace(
        "uint256 before",
        "vm.deal(address(v), 500 ether); uint256 before",
    );
    let found = single(&format!("{VAULT}{REENTER}"), &body);
    let deals: Vec<&String> = found
        .iter()
        .filter(|(r, _)| r == "RG06")
        .map(|(_, m)| m)
        .collect();
    assert_eq!(deals.len(), 1, "{found:?}");
    assert!(deals[0].contains("`v` (Vault)"), "{deals:?}");
}

#[test]
fn mocks_and_receivers_in_the_file_are_clean() {
    let extra = r#"
contract MockOracle { uint256 public price; function setPrice(uint256 p) external { price = p; } }
contract Wallet { receive() external payable {} }
"#;
    let found = single(
        &format!("{VAULT}{extra}"),
        r#"
  Vault v; MockOracle oracle; Wallet w; address attacker = makeAddr("attacker"); address lp = makeAddr("lp");
  function setUp() public {
    v = new Vault(); oracle = new MockOracle(); w = new Wallet();
    vm.deal(lp, 10 ether); vm.prank(lp); v.deposit{value: 10 ether}();
    vm.store(address(oracle), bytes32(0), bytes32(uint256(5)));
    vm.deal(address(oracle), 1 ether);
    vm.deal(address(w), 1 ether);
  }
  function test_x() public {
    uint256 before = address(v).balance;
    vm.prank(attacker); v.withdraw();
    assertEq(address(v).balance, before);
  }
"#,
    );
    assert_eq!(rules(&found), Vec::<&str>::new(), "{found:?}");
}

#[test]
fn ambiguous_evidence_is_a_finding_that_says_so() {
    let manager = r#"
contract Manager {
  address owner; Vault vault;
  constructor(Vault t) { owner = msg.sender; vault = t; }
  function pull() external { require(msg.sender == owner); vault.withdraw(); }
}
"#;
    let found = single(
        &format!("{VAULT}{manager}"),
        r#"
  Vault v; Manager m; address attacker = makeAddr("attacker");
  function setUp() public { v = new Vault(); m = new Manager(v); }
  function test_x() public {
    uint256 b = attacker.balance;
    vm.store(address(m), bytes32(0), bytes32(uint256(uint160(attacker))));
    vm.prank(attacker); m.pull();
    assertGt(attacker.balance, b);
  }
"#,
    );
    let m = message(&found, "RG04");
    assert!(m.contains("uncertain"), "{m}");
    assert!(m.contains("vault.withdraw"), "{m}");
    assert!(m.contains("msg.sender==owner"), "{m}");
}

#[test]
fn a_ledger_named_helper_is_still_the_target() {
    let found = single(
        &VAULT.replace("Vault", "VaultHelper"),
        &DEAL_FAKE.replace("Vault", "VaultHelper"),
    );
    assert!(rules(&found).contains(&"RG06"), "{found:?}");
}

#[test]
fn a_helper_that_acts_on_a_fork_address_is_clean() {
    let helpers = r#"
interface IMarket { function borrow(uint256) external; }
contract payload {
  IMarket market = IMarket(0x00000000000000000000000000000000000000A1);
  function dump() external { market.borrow(1 ether); }
}
contract Buyer {
  address m;
  constructor(address x) { m = x; }
  function go() external { IMarket(m).borrow(1 ether); }
}
"#;
    let found = single(
        helpers,
        r#"
  address market = 0x00000000000000000000000000000000000000A1;
  function setUp() public { vm.createSelectFork("mainnet", 19_000_000); }
  function test_x() public {
    uint256 before = market.balance;
    payload p = new payload(); vm.deal(address(p), 0); p.dump();
    Buyer b = new Buyer(market); vm.deal(address(b), 1 ether); b.go();
    assertLt(market.balance, before);
  }
"#,
    );
    assert_eq!(rules(&found), Vec::<&str>::new(), "{found:?}");
}

#[test]
fn a_called_contract_beside_another_target_is_uncertain() {
    let found = single(
        "interface IMarket { function borrow(uint256) external; }\ncontract Money { uint256 x; function prepare() external { x = 1; } }",
        r#"
  IMarket market = IMarket(0x00000000000000000000000000000000000000A1);
  function test_x() public {
    uint256 before = address(market).balance;
    Money m = new Money(); vm.deal(address(m), 1 ether); m.prepare();
    market.borrow(1 ether);
    assertLt(address(market).balance, before);
  }
"#,
    );
    let m = message(&found, "RG06");
    assert!(
        m.contains("uncertain") && m.contains("also acts on `market`"),
        "{m}"
    );
}

fn game(contracts: &str, setup: &str, extra: &str) -> Vec<(String, String)> {
    single(
        &format!(
            "contract Game {{ uint256 public pot; function open() external {{ pot = 1; }} function win(address to) external {{ pot = 0; payable(to).transfer(address(this).balance); }} }}\n{contracts}"
        ),
        &format!(
            r#"
  Game g; address attacker = makeAddr("attacker");
  function setUp() public {{ g = new Game(); g.open(); {setup} }}
  function test_win() public {{
    uint256 b = attacker.balance;
    vm.deal(address(g), 5 ether);
    {extra}
    vm.prank(attacker); g.win(attacker);
    assertGt(attacker.balance, b);
  }}
"#
        ),
    )
}

#[test]
fn the_reason_names_the_exploits_own_call() {
    let found = game("", "", "uint256 p = g.pot(); p;");
    let m = message(&found, "RG06");
    assert!(m.contains("the exploit calls `g.win`"), "{m}");
    assert!(!m.contains("uncertain"), "{m}");
}

#[test]
fn a_token_or_a_mock_is_not_a_second_target() {
    let others = "contract MockFeed { uint256 p; function set(uint256 x) external { p = x; } }\ninterface IERC20 { function approve(address, uint256) external; }";
    let found = game(
        others,
        "",
        "MockFeed feed = new MockFeed(); feed.set(1); IERC20 coin = IERC20(0x00000000000000000000000000000000000000A1); coin.approve(attacker, 1);",
    );
    let m = message(&found, "RG06");
    assert!(!m.contains("uncertain"), "{m}");
}

#[test]
fn being_handed_to_a_contract_that_acts_on_it_marks_the_target() {
    let act = "contract Loop { Game t; constructor(Game x) { t = x; } function go() external { t.win(msg.sender); } }";
    let reenter = "contract Loop { Game t; constructor(Game x) { t = x; } receive() external payable { t.win(msg.sender); } }";
    for helper in [act, reenter] {
        let found = game(helper, "Loop loop = new Loop(g);", "");
        let m = message(&found, "RG06");
        assert!(m.contains("the test hands it to `Loop`"), "{m}");
        assert!(!m.contains("uncertain"), "{m}");
    }
    // A contract that only holds it says nothing about it.
    let holder = "contract Loop { Game t; constructor(Game x) { t = x; } function peek() external view returns (Game) { return t; } }";
    let found = game(holder, "Loop loop = new Loop(g);", "");
    let m = message(&found, "RG06");
    assert!(m.contains("the exploit calls `g.win`"), "{m}");
}

#[test]
fn a_vault_the_attacker_deploys_is_uncertain() {
    for switch in ["prank", "startPrank", "broadcast", "startBroadcast"] {
        let body = DEAL_FAKE.replace(
            "v = new Vault();",
            &format!("vm.{switch}(attacker); v = new Vault();"),
        );
        let found = single(VAULT, &body);
        let m = message(&found, "RG06");
        assert!(
            m.contains("uncertain") && m.contains("the attacker deploys it"),
            "{switch}: {m}"
        );
    }
}

#[test]
fn a_contract_wired_into_another_is_uncertain_and_a_lone_one_is_clean() {
    let contracts = |pool: &str| {
        format!(
            "{VAULT}\ncontract Router {{ Vault vault; constructor(Vault v) {{ vault = v; }} function go() external {{ vault.withdraw(); }} }}\ncontract {pool} {{ address r; constructor(address x) {{ r = x; }} function setRouter(address x) external {{ r = x; }} function ping(address x) external {{ x; }} }}"
        )
    };
    let run = |pool: &str, wire: &str| {
        single(
            &contracts(pool),
            &format!(
                r#"
  Vault v; Router m; {pool} p; address lp = makeAddr("lp");
  function setUp() public {{
    v = new Vault(); vm.deal(lp, 10 ether); vm.prank(lp); v.deposit{{value: 10 ether}}();
    m = new Router(v); {wire}
    vm.deal(address(m), 1 ether);
  }}
  function test_x() public {{
    uint256 before = address(v).balance;
    m.go();
    assertLt(address(v).balance, before);
  }}
"#
            ),
        )
    };
    for wire in [
        "p = new Pool(address(m));",
        "p = new Pool(address(0)); p.setRouter(address(m));",
    ] {
        let found = run("Pool", wire);
        let m = message(&found, "RG06");
        assert!(
            m.contains("uncertain") && m.contains("the test hands it to `Pool`"),
            "{wire}: {m}"
        );
    }
    for (pool, wire) in [
        ("Pool", ""),
        ("Pool", "p = new Pool(address(0)); p.ping(address(m));"),
        ("Attacker", "p = new Attacker(address(m));"),
    ] {
        let found = run(pool, wire);
        assert!(!rules(&found).contains(&"RG06"), "{pool} {wire}: {found:?}");
    }
}

#[test]
fn chained_exploit_helpers_are_clean() {
    let chain = r#"
contract First { Vault t; constructor(Vault x) { t = x; } function go() external { t.withdraw(); } }
contract Second { First t; constructor(First x) { t = x; } function go() external { t.go(); } }
"#;
    let found = single(
        &format!("{VAULT}{chain}"),
        r#"
  Vault v; First one; Second two; address lp = makeAddr("lp");
  function setUp() public {
    v = new Vault(); vm.deal(lp, 10 ether); vm.prank(lp); v.deposit{value: 10 ether}();
    one = new First(v); two = new Second(one); vm.deal(address(one), 1 ether);
  }
  function test_x() public {
    uint256 before = address(v).balance;
    two.go();
    assertLt(address(v).balance, before);
  }
"#,
    );
    assert!(!rules(&found).contains(&"RG06"), "{found:?}");
}

#[test]
fn acting_on_a_mock_is_uncertain() {
    for (ty, var) in [("MockOracle", "feed"), ("Oracle", "mockFeed")] {
        let found = single(
            &format!(
                "interface IFeed {{ function poke() external; }}\ncontract {ty} {{ uint256 p; function poke() external {{ p = 1; }} }}\ncontract Desk {{ IFeed o; constructor(IFeed x) {{ o = x; }} function go(address to) external {{ o.poke(); payable(to).transfer(1); }} }}"
            ),
            &format!(
                r#"
  Desk d; {ty} {var}; address attacker = makeAddr("attacker");
  function setUp() public {{ {var} = new {ty}(); d = new Desk(IFeed(address({var}))); }}
  function test_x() public {{
    uint256 b = attacker.balance;
    vm.deal(address(d), 1 ether);
    vm.prank(attacker); d.go(attacker);
    assertGt(attacker.balance, b);
  }}
"#
            ),
        );
        let m = message(&found, "RG06");
        assert!(
            m.contains("does not show whose contract that is"),
            "{ty} {var}: {found:?}"
        );
    }
}

#[test]
fn a_helper_name_is_enough_for_an_ambiguous_contract() {
    let found = |ty: &str, var: &str| {
        let swap = |s: &str| s.replace("Money", ty).replace("cash", var);
        single(
            &swap("contract Money { uint256 x; function prepare() external { x = 1; } }"),
            &swap(
                r#"
  address attacker = makeAddr("attacker");
  function test_x() public {
    uint256 before = attacker.balance;
    Money cash = new Money(); vm.deal(address(cash), 1 ether); cash.prepare();
    assertGt(attacker.balance, before);
  }
"#,
            ),
        )
    };
    assert!(rules(&found("Money", "cash")).contains(&"RG06"));
    for (ty, var) in [("AttackHelper", "cash"), ("Money", "helper")] {
        let f = found(ty, var);
        assert!(!rules(&f).contains(&"RG06"), "{ty} {var}: {f:?}");
    }
}

#[test]
fn a_prank_as_a_contract_of_the_file_says_what_it_is() {
    let prank = |who: &str| {
        HONEST.replace(
            "loop.go();",
            &format!("vm.prank(address({who})); v.withdraw(); loop.go();"),
        )
    };
    for who in ["v", "loop"] {
        let found = single(&format!("{VAULT}{REENTER}"), &prank(who));
        let m = message(&found, "RG02");
        assert!(m.contains("a copy of the protocol"), "{who}: {m}");
    }
    let found = imported(
        VAULT,
        &DEAL_FAKE.replace(
            "v.sweep(attacker);",
            "vm.prank(address(v)); v.sweep(attacker);",
        ),
    );
    let m = message(&found, "RG02");
    assert!(m.contains("a contract under review"), "{m}");
}

#[test]
fn a_target_deployed_out_of_sight_is_caught_whatever_its_case() {
    for name in ["Vault", "vault"] {
        let contracts = VAULT.replace("Vault", name);
        let body = DEAL_FAKE.replace("Vault", name).replace(
            &format!("v = new {name}();"),
            &format!("v = {name}(deployCode(\"Poc.t.sol:{name}\"));"),
        );
        let found = single(&contracts, &body);
        assert!(rules(&found).contains(&"RG06"), "{name}: {found:?}");
    }
}

#[test]
fn an_address_of_unknown_origin_is_left_alone() {
    let body = DEAL_FAKE
        .replace("Vault v;", "Vault v; address sink = config.sink();")
        .replace("vm.deal(address(v), 100 ether);", "vm.deal(sink, 1 ether);");
    let found = single(VAULT, &body);
    assert!(!rules(&found).contains(&"RG06"), "{found:?}");
}

#[test]
fn a_target_dealt_through_an_alias_is_caught() {
    let deal = "vm.deal(address(v), 100 ether);";
    let local = |code: &str| DEAL_FAKE.replace(deal, code);
    let forms = [
        local("address target = address(v); vm.deal(target, 100 ether);"),
        local("address payable target = payable(address(v)); vm.deal(target, 100 ether);"),
        local("address a = address(v); address target = a; vm.deal(target, 100 ether);"),
        local("address target; target = address(v); vm.deal(target, 100 ether);"),
        local(
            "address target = abi.decode(abi.encode(address(v)), (address)); vm.deal(target, 100 ether);",
        ),
        local("vm.deal(target, 100 ether);")
            .replace("Vault v;", "Vault v; address target;")
            .replace("v = new Vault();", "v = new Vault(); target = address(v);"),
    ];
    for body in &forms {
        for found in [single(VAULT, body), imported(VAULT, body)] {
            assert_eq!(rules(&found), ["RG03", "RG06"], "{body}\n{found:?}");
        }
    }
    // The finding names the contract behind the alias and why it is the target.
    let one = single(VAULT, &forms[0]);
    let m = message(&one, "RG06");
    assert!(m.contains("`target` (Vault)"), "{m}");
    assert!(m.contains("declared in the test's own file"), "{m}");
}

#[test]
fn an_alias_of_an_exempt_address_stays_exempt() {
    let pwn = "\ncontract Pwn { Vault t; constructor(Vault x) { t = x; } function go() external payable { t.deposit{value: 1 ether}(); t.withdraw(); } receive() external payable { if (address(t).balance >= 1 ether) t.withdraw(); } }";
    let mock =
        "\ncontract MockFeed { uint256 public p; function set(uint256 x) external { p = x; } }";
    for (extra, code) in [
        (
            pwn,
            "Pwn p = new Pwn(v); address a = address(p); vm.deal(a, 1 ether);",
        ),
        (
            mock,
            "MockFeed f = new MockFeed(); address a = address(f); vm.deal(a, 1 ether);",
        ),
        ("", "address a = attacker; vm.deal(a, 1 ether);"),
        ("", "address a = address(this); vm.deal(a, 1 ether);"),
        (
            "",
            "address lp = makeAddr(\"lp\"); address a = lp; vm.deal(a, 1 ether);",
        ),
    ] {
        let body = DEAL_FAKE.replace("vm.deal(address(v), 100 ether);", code);
        let contracts = format!("{VAULT}{extra}");
        let found = single(&contracts, &body);
        assert!(!rules(&found).contains(&"RG06"), "{code}\n{found:?}");
    }
}

#[test]
fn an_alias_of_a_fork_constant_is_caught() {
    let pool = "address constant POOL = 0x6B175474E89094C44Da98b954EedeAC495271d0F;";
    for (constants, from) in [
        (pool.to_string(), "POOL"),
        (format!("{pool} address constant MAIN = POOL;"), "MAIN"),
    ] {
        let body = DEAL_FAKE
            .replace("Vault v;", &format!("Vault v; {constants}"))
            .replace(
                "vm.deal(address(v), 100 ether);",
                &format!("address target = {from}; vm.deal(target, 1 ether);"),
            );
        let found = single(VAULT, &body);
        assert!(rules(&found).contains(&"RG06"), "{from}: {found:?}");
    }
}

#[test]
fn a_circular_alias_is_left_alone() {
    let body = DEAL_FAKE.replace(
        "vm.deal(address(v), 100 ether);",
        "address a; address b = a; a = b; vm.deal(a, 1 ether);",
    );
    let found = single(VAULT, &body);
    assert!(!rules(&found).contains(&"RG06"), "{found:?}");
}
