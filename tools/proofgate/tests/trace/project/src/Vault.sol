// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract Token {
    mapping(address => uint256) public balanceOf;

    function mint(address to, uint256 amount) external {
        balanceOf[to] += amount;
    }
}

contract Vault {
    address public owner;
    mapping(address => uint256) public shares;

    constructor(address owner_) {
        owner = owner_;
    }

    function transferOwnership(address to) external {
        require(msg.sender == owner, "not owner");
        owner = to;
    }

    function deposit() external payable {
        shares[msg.sender] += msg.value;
    }

    function sweep(address payable to) external {
        require(msg.sender == owner, "not owner");
        to.transfer(address(this).balance);
    }

    // The real bug: anyone can withdraw anyone's shares.
    function withdrawFor(address from, address payable to) external {
        uint256 amount = shares[from];
        shares[from] = 0;
        to.transfer(amount);
    }

    receive() external payable {}
}
