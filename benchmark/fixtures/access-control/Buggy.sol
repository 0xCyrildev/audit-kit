// CLASS: missing access control on a value-moving function
// INVARIANT: only the privileged role may move funds out of the treasury.
pragma solidity ^0.8.20;
contract Treasury {
    mapping(address => uint256) public balances;
    function withdraw(uint256 amt) external {
        // no onlyOwner / role check: any caller drains the treasury
        (bool ok, ) = msg.sender.call{value: amt}("");
        require(ok, "send failed");
    }
}
