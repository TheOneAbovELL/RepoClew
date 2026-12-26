// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @notice A shape with a side.
abstract contract Shape {
    function scale(uint256 size, uint256 by) internal pure returns (uint256) {
        return size * by;
    }
}
