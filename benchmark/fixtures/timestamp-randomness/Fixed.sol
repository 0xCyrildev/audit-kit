// CLASS: commit-reveal instead of timestamp outcomes
pragma solidity ^0.8.20;
contract Lottery {
    address public winner;
    mapping(address => bytes32) public commits;
    function commit(bytes32 h) external { commits[msg.sender] = h; }
    function reveal(bytes32 salt) external {
        require(commits[msg.sender] == keccak256(abi.encodePacked(salt, msg.sender)), "bad reveal");
        winner = msg.sender;
        delete commits[msg.sender];
    }
}
