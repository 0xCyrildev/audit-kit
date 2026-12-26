// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface Vm {
    function prank(address) external;
    function deal(address, uint256) external;
}

// The target is declared in the PoC's own file.
contract Bank {
    address public owner;

    constructor(address owner_) payable {
        owner = owner_;
    }

    function sweep(address payable to) external {
        require(msg.sender == owner);
        to.transfer(address(this).balance);
    }

    receive() external payable {}
}

contract Attack {
    function run(Bank bank) external payable {
        payable(address(bank)).transfer(msg.value);
    }
}

contract SingleTest {
    Vm constant vm = Vm(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D);
    address owner = address(0xA11CE);
    Bank bank;

    function setUp() public {
        bank = new Bank(owner);
    }

    function test_deal_to_bank() public {
        vm.deal(address(bank), 5 ether);
    }

    function test_prank_owner() public {
        vm.prank(owner);
        bank.sweep(payable(address(0xBAD)));
    }

    function test_own_helper_is_fair() public {
        Attack attack = new Attack();
        vm.deal(address(attack), 1 ether);
        attack.run{value: 1}(bank);
    }
}

contract AllInOneTest {
    Vm constant vm = Vm(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D);

    function test_everything_in_the_body() public {
        Bank bank = new Bank(address(this));
        vm.deal(address(bank), 5 ether);
        bank.sweep(payable(address(0xBAD)));
    }
}
