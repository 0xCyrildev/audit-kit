// CLASS: tx.origin authentication (bound to msg.sender)
pragma solidity ^0.8.20;
contract Wallet {
    address public owner;
    constructor() { owner = msg.sender; }
    function withdraw(address payable to, uint256 amt) external {
        require(msg.sender == owner, "not owner");
        to.transfer(amt);
    }
}
