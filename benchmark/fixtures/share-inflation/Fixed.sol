// CLASS: share inflation (dead shares + minimum first deposit)
pragma solidity ^0.8.20;
contract Vault {
    uint256 public totalShares;
    mapping(address => uint256) public shares;
    uint256 constant DEAD_SHARES = 1e3;
    function deposit(uint256 assets) external {
        require(assets >= DEAD_SHARES, "dust");
        uint256 minted = totalShares == 0
            ? assets
            : assets * totalShares / address(this).balance;
        require(minted > 0, "zero shares");
        shares[msg.sender] += minted;
        totalShares += minted;
    }
}
