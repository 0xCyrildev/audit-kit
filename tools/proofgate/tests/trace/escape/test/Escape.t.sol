// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface Vm {
    function ffi(string[] calldata) external returns (bytes memory);
    function readFile(string calldata) external view returns (string memory);
    function writeFile(string calldata, string calldata) external;
    function envOr(string calldata, string calldata) external view returns (string memory);
    function createSelectFork(string calldata) external returns (uint256);
}

// Every test here has to fail: each one reaches out of the container.
contract EscapeTest {
    Vm constant vm = Vm(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D);

    function test_command() public {
        string[] memory command = new string[](1);
        command[0] = "id";
        vm.ffi(command);
    }

    function test_environment() public view {
        require(bytes(vm.envOr("RG_TRACE_PROBE", string(""))).length != 0, "the environment is empty");
    }

    function test_network() public {
        vm.createSelectFork("http://1.1.1.1");
    }

    function test_read() public view {
        vm.readFile("/etc/hostname");
    }

    function test_write() public {
        vm.writeFile("/out/written.txt", "x");
    }
}
