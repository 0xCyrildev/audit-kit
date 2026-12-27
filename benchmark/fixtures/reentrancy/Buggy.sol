// CLASS: reentrancy (checks-effects-interactions violated)
// INVARIANT: balances must be zeroed BEFORE the external value transfer.
pragma solidity ^0.8.20;
contract Vault {
    mapping(address => uint256) public balances;
    function deposit() external payable { balances[msg.sender] += msg.value; }
    function withdraw() external {
        uint256 amt = balances[msg.sender];
        (bool ok, ) = msg.sender.call{value: amt}("");   // interaction BEFORE effect
        require(ok, "send failed");
        balances[msg.sender] = 0;                        // too late: re-entered above
    }
}
