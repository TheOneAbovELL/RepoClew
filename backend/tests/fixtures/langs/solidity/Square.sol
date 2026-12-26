// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Shape} from "./Shape.sol";

contract Square is Shape {
    uint256 public side;

    function area(uint256 size) public pure returns (uint256) {
        return scale(size, size);
    }

    function totalArea(uint256[] memory sides) public pure returns (uint256) {
        uint256 total = 0;
        for (uint256 i = 0; i < sides.length; i++) {
            total += area(sides[i]);
        }
        return total;
    }
}
