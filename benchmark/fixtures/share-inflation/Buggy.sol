// CLASS: first-deposit share inflation (ERC4626-style)
// INVARIANT: share price must not be manipulable to round later deposits to 0.
pragma solidity ^0.8.20;
contract Vault {
    uint256 public totalShares;
    mapping(address => uint256) public shares;
    function deposit(uint256 assets) external {
        uint256 minted = totalShares == 0
            ? assets
            : assets * totalShares / address(this).balance;   // 1-wei donation rounds victim to 0
        shares[msg.sender] += minted;
        totalShares += minted;
    }
}
