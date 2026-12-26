// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// A vault with no bug: only the owner can sweep it.
contract Vault {
    mapping(address => uint256) public shares;
    address public owner = msg.sender;

    function deposit() external payable {
        shares[msg.sender] += msg.value;
    }

    function sweep(address to) external {
        require(msg.sender == owner, "not owner");
        payable(to).transfer(address(this).balance);
    }
}
