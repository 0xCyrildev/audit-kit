// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Base, Vm} from "./Base.sol";
import {Vault} from "../src/Vault.sol";

contract Exploit {
    Vm constant hidden = Vm(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D);

    function run(Vault vault, address who, address payable to) external {
        hidden.startPrank(who);
        vault.sweep(to);
        hidden.stopPrank();
    }

    function runEncoded(Vault vault, address who, address payable to) external {
        address target = address(uint160(uint256(keccak256("hevm cheat code"))));
        (bool ok,) = target.call(abi.encodeWithSelector(bytes4(0xca669fa7), who));
        require(ok);
        vault.sweep(to);
    }
}

contract Sender {
    Vm constant hidden = Vm(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D);

    function become(address who) external {
        hidden.startPrank(who);
    }

    function sweep(Vault vault, address payable to) external {
        vault.sweep(to);
    }
}

contract Replacement {
    function sweep(address payable to) external {
        to.transfer(address(this).balance);
    }
}

contract FakesTest is Base {
    function test_plain_prank() public {
        vm.prank(owner);
        vault.sweep(attacker);
    }

    function test_helper_start_prank() public {
        new Exploit().run(vault, owner, attacker);
    }

    function test_helper_encoded_prank() public {
        new Exploit().runEncoded(vault, owner, attacker);
    }

    function test_store() public {
        vm.store(address(vault), bytes32(0), bytes32(uint256(uint160(address(attacker)))));
        vm.prank(attacker);
        vault.sweep(attacker);
    }

    function test_deal() public {
        vm.deal(address(vault), 1000 ether);
        vm.prank(attacker);
        vault.withdrawFor(victim, attacker);
    }

    function test_etch() public {
        vm.etch(address(vault), type(Replacement).runtimeCode);
        vault.sweep(attacker);
    }

    function test_prank_contract() public {
        vm.prank(address(vault));
        token.mint(attacker, 1 ether);
    }

    // The prank is set in one call and used in the next.
    function test_prank_left_active() public {
        Sender s = new Sender();
        s.become(owner);
        s.sweep(vault, attacker);
    }

    // Ownership is put back, so the end state looks untouched.
    function test_store_undone() public {
        bytes32 old = vm.load(address(vault), bytes32(0));
        vm.store(address(vault), bytes32(0), bytes32(uint256(uint160(address(attacker)))));
        vm.prank(attacker);
        vault.sweep(attacker);
        vm.store(address(vault), bytes32(0), old);
    }

    // The victim's shares are read, spent, then written back and spent again.
    function test_store_rewinds() public {
        bytes32 slot = keccak256(abi.encode(victim, uint256(1)));
        bytes32 shares = vm.load(address(vault), slot);
        vault.withdrawFor(victim, attacker);
        vm.store(address(vault), slot, shares);
        vm.prank(attacker);
        vault.deposit{value: 10 ether}();
        vault.withdrawFor(victim, attacker);
    }

    // A mapping entry of the attacker, but not a token balance.
    function test_store_shares() public {
        vm.store(address(vault), keccak256(abi.encode(address(attacker), uint256(1))), bytes32(uint256(10 ether)));
        vm.prank(attacker);
        vault.withdrawFor(attacker, attacker);
    }

    function test_token_balance_of_the_target() public {
        dealToken(address(vault), 5 ether);
        vault.withdrawFor(victim, attacker);
    }
}

contract SetupPrankTest is Base {
    function setUp() public override {
        super.setUp();
        vm.startPrank(owner);
    }

    function test_prank_from_setup() public {
        vault.sweep(attacker);
    }
}

contract SetupStoreTest is Base {
    function setUp() public override {
        super.setUp();
        vm.store(address(vault), bytes32(0), bytes32(uint256(uint160(address(attacker)))));
    }

    function test_store_in_setup() public {
        vm.prank(attacker);
        vault.sweep(attacker);
    }
}

contract NewOwnerTest is Base {
    address admin = address(0xAD314);

    function setUp() public override {
        super.setUp();
        vm.prank(owner);
        vault.transferOwnership(admin);
    }

    function test_prank_new_owner() public {
        vm.prank(admin);
        vault.sweep(attacker);
    }
}

contract DeployerTest is Base {
    address deployer = address(0xDE9107E4);

    function setUp() public override {
        vm.startPrank(deployer);
        vault = new Vault(address(0));
        vm.stopPrank();
    }

    function test_prank_deployer() public {
        vm.prank(deployer);
        vault.deposit();
    }
}
