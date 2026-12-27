// CLASS: delegatecall restricted to the audited implementation
pragma solidity ^0.8.20;
contract Proxy {
    address public impl;
    mapping(address => uint256) public balances;
    constructor() { impl = msg.sender; }
    function execute(address target, bytes calldata data) external {
        require(target == impl, "untrusted target");
        (bool ok, ) = target.delegatecall(data);
        require(ok, "delegatecall failed");
    }
}
