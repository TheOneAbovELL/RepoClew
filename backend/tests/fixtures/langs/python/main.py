from shapes import Shape, scale


class Square(Shape):
    def __init__(self, side):
        self.side = side

    def area(self) -> float:
        return scale(self.side, self.side)


def total_area(shapes):
    total = 0
    for shape in shapes:
        total += shape.area()
    return total


if __name__ == "__main__":
    print(total_area([Square(2)]))
