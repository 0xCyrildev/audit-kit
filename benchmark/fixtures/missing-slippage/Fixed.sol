// CLASS: slippage protection enforced
pragma solidity ^0.8.20;
contract Router {
    struct SwapData { address tokenIn; address tokenOut; uint256 amountIn; uint256 minOut; }
    function swap(SwapData memory d) external {
        uint256 out = _quote(d.tokenIn, d.tokenOut, d.amountIn);
        require(out >= d.minOut, "slippage");
        _transferOut(d.tokenOut, msg.sender, out);
    }
    function _quote(address, address, uint256 a) internal pure returns (uint256) { return a; }
    function _transferOut(address, address, uint256) internal pure {}
}
