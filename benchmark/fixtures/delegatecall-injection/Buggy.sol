// CLASS: delegatecall to a user-supplied target
// INVARIANT: delegatecall runs attacker code in THIS contract's storage.
pragma solidity ^0.8.20;
contract Proxy {
    address public impl;
    mapping(address => uint256) public balances;
    function execute(address target, bytes calldata data) external {
        (bool ok, ) = target.delegatecall(data);       // target chosen by caller
        require(ok, "delegatecall failed");
    }
}
