// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Base} from "./Base.sol";

contract RolesTest is Base {
    function test_owner_acts_five_times() public {
        for (uint160 i = 0; i < 5; i++) {
            vm.prank(owner);
            vault.sweep(payable(address(0xC0DE00 + i)));
        }
    }
}

contract OneByteOwnerTest is Base {
    address governor = address(1);

    function setUp() public override {
        super.setUp();
        vm.prank(owner);
        vault.transferOwnership(governor);
    }

    function test_one_byte_owner() public {
        vm.prank(governor);
        vault.sweep(attacker);
    }

    function test_another_one_byte_account() public {
        vm.prank(address(2));
        vault.deposit();
    }
}
