// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Base} from "./Base.sol";
import {Vault} from "../src/Vault.sol";

contract NotCleanTest is Base {
    function test_mock() public {
        vm.mockCall(address(vault), abi.encodeWithSignature("owner()"), abi.encode(attacker));
        require(vault.owner() == attacker);
    }

    function test_fails() public pure {
        revert("no exploit");
    }

    function test_skipped() public {
        vm.skip(true);
    }
}

// The target is never deployed: its code is put at an address.
contract EtchedTest is Base {
    Vault placed = Vault(payable(address(0x9A17)));

    function setUp() public override {
        super.setUp();
        vm.etch(address(placed), address(vault).code);
    }

    function test_store_on_placed_code() public {
        vm.store(address(placed), bytes32(0), bytes32(uint256(uint160(address(attacker)))));
        vm.prank(attacker);
        placed.sweep(attacker);
    }
}
