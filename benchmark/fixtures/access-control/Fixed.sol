// CLASS: access control enforced on value-moving function
pragma solidity ^0.8.20;
contract Treasury {
    address public owner;
    mapping(address => uint256) public balances;
    constructor() { owner = msg.sender; }
    modifier onlyOwner() { require(msg.sender == owner, "not owner"); _; }
    function withdraw(uint256 amt) external onlyOwner {
        (bool ok, ) = msg.sender.call{value: amt}("");
        require(ok, "send failed");
    }
}
