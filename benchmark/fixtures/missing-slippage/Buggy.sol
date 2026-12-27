// CLASS: missing slippage protection on swap settlement
// INVARIANT: a swap must revert if output < caller's minimum acceptable.
pragma solidity ^0.8.20;
contract Router {
    struct SwapData { address tokenIn; address tokenOut; uint256 amountIn; uint256 minOut; }
    function swap(SwapData memory d) external {
        uint256 out = _quote(d.tokenIn, d.tokenOut, d.amountIn);
        _transferOut(d.tokenOut, msg.sender, out);     // d.minOut never enforced
    }
    function _quote(address, address, uint256 a) internal pure returns (uint256) { return a; }
    function _transferOut(address, address, uint256) internal pure {}
}
