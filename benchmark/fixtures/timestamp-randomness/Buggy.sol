// CLASS: block.timestamp dependence for an outcome
// INVARIANT: outcomes must not be predictable or miner-influenceable.
pragma solidity ^0.8.20;
contract Lottery {
    address public winner;
    function play() external {
        if (block.timestamp % 7 == 0) winner = msg.sender;   // timestamp grinding / manipulation
    }
}
