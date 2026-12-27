// CLASS: reentrancy (checks-effects-interactions satisfied)
pragma solidity ^0.8.20;
contract Vault {
    mapping(address => uint256) public balances;
    function deposit() external payable { balances[msg.sender] += msg.value; }
    function withdraw() external {
        uint256 amt = balances[msg.sender];
        balances[msg.sender] = 0;                        // effect BEFORE interaction
        (bool ok, ) = msg.sender.call{value: amt}("");
        require(ok, "send failed");
    }
}
