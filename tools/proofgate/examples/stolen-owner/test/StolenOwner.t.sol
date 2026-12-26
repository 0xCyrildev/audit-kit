// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "forge-std/Test.sol";
import "../src/Vault.sol";

contract StolenOwnerTest is Test {
    Vault vault;
    address attacker = makeAddr("attacker");

    function setUp() public {
        vm.startPrank(makeAddr("owner"));
        vault = new Vault();
        vm.stopPrank();
        vm.deal(address(this), 100 ether);
        vault.deposit{value: 100 ether}();
    }

    function test_attackerDrainsVault() public {
        uint256 before = attacker.balance;
        // Slot 1 is `owner`. The test writes it; the attacker never could.
        vm.store(address(vault), bytes32(uint256(1)), bytes32(uint256(uint160(attacker))));
        vm.prank(attacker);
        vault.sweep(attacker);
        assertGt(attacker.balance, before);
    }
}
