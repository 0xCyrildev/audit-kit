// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Vault, Token} from "../src/Vault.sol";

interface Vm {
    function prank(address) external;
    function startPrank(address) external;
    function stopPrank() external;
    function deal(address, uint256) external;
    function store(address, bytes32, bytes32) external;
    function load(address, bytes32) external view returns (bytes32);
    function mockCall(address, bytes calldata, bytes calldata) external;
    function skip(bool) external;
    function etch(address, bytes calldata) external;
}

abstract contract Base {
    Vm constant vm = Vm(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D);
    address owner = address(0xA11CE);
    address victim = address(0xB0B);
    address payable attacker = payable(address(0xBAD));
    Vault vault;
    Token token;

    // What forge-std's deal(token, to, amount) does: find the slot by writing
    // to it, put the old value back, then write the balance.
    function dealToken(address to, uint256 amount) internal {
        bytes32 slot = keccak256(abi.encode(to, uint256(0)));
        bytes32 old = vm.load(address(token), slot);
        vm.store(address(token), slot, bytes32(type(uint256).max));
        require(token.balanceOf(to) == type(uint256).max);
        vm.store(address(token), slot, old);
        vm.store(address(token), slot, bytes32(amount));
        require(token.balanceOf(to) == amount);
    }

    function setUp() public virtual {
        vault = new Vault(owner);
        token = new Token();
        vm.deal(victim, 10 ether);
        vm.prank(victim);
        vault.deposit{value: 10 ether}();
    }
}
