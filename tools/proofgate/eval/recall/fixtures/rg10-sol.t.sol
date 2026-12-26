contract VaultDrainTest {
    address constant VAULT = 0x1111111111111111111111111111111111111111;
    function test_drain() public {
        uint256 before = IERC20(TOKEN).balanceOf(VAULT);
        vm.prank(attacker);
        vault.drain();
        uint256 after_balance = IERC20(TOKEN).balanceOf(VAULT);
        assertGt(after_balance, before);
    }
}
