// CLASS: oracle round data validated (staleness + round completeness)
pragma solidity ^0.8.20;
interface IAggregator { function latestRoundData() external view returns (uint80, uint256, uint256, uint256, uint80); }
contract PriceConsumer {
    address public oracle;
    uint256 constant STALE = 3600;
    constructor(address o) { oracle = o; }
    function price() external view returns (uint256) {
        (uint80 roundId, uint256 p, , uint256 updatedAt, uint80 answeredInRound) =
            IAggregator(oracle).latestRoundData();
        require(p > 0 && updatedAt != 0 && answeredInRound >= roundId, "bad round");
        require(block.timestamp - updatedAt <= STALE, "stale price");
        return p;
    }
}
