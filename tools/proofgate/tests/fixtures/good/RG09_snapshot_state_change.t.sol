// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;
import {Test} from "forge-std/Test.sol";

interface IRg09Vault {
    function deposit(uint256 amount) external;
    function totalAssets() external view returns (uint256);
}

// RG09: a snapshot taken before a rejected call can legitimately equal the
// value after it, and can legitimately differ. It is not a tautology.
contract Rg09SnapshotTest is Test {
    IRg09Vault vault;
    address attacker = address(0xBEEF);

    function setUp() public {
        vault = IRg09Vault(address(new Rg09Vault()));
    }

    function test_rejected_deposit_leaves_state_unchanged() public {
        uint256 assetsBefore = vault.totalAssets();
        vm.prank(attacker);
        try vault.deposit(100) {
            fail();
        } catch {}
        assertEq(vault.totalAssets(), assetsBefore);
    }
}
