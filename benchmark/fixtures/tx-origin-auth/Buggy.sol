// CLASS: tx.origin authentication
// INVARIANT: authorization must bind to msg.sender (immediate caller).
pragma solidity ^0.8.20;
contract Wallet {
    address public owner;
    constructor() { owner = msg.sender; }
    function withdraw(address payable to, uint256 amt) external {
        require(tx.origin == owner, "not owner");   // phishing: owner -> attacker contract -> here
        to.transfer(amt);
    }
}
