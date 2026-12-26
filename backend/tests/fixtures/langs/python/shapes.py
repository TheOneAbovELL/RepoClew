"""Shape primitives."""
from abc import ABC


class Shape(ABC):
    """Base class for shapes."""

    def area(self) -> float:
        return 0.0


def scale(value: float, factor: float = 2.0) -> float:
    """Multiply a value by a factor."""
    return value * factor
