// CLASS: oracle round data used without staleness / validity checks
// INVARIANT: price must be fresh, from a valid round, before it settles value.
pragma solidity ^0.8.20;
interface IAggregator { function latestRoundData() external view returns (uint80, uint256, uint256, uint256, uint80); }
contract PriceConsumer {
    address public oracle;
    constructor(address o) { oracle = o; }
    function price() external view returns (uint256) {
        (, uint256 p, , , ) = IAggregator(oracle).latestRoundData();
        return p;                                       // no updatedAt / answeredInRound check
    }
}
