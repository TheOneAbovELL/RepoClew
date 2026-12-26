class Square: Shape {
    let side: Double

    init(side: Double) {
        self.side = side
    }

    func area() -> Double {
        return scale(side, by: side)
    }
}

func totalArea(_ shapes: [Shape]) -> Double {
    var total = 0.0
    for shape in shapes {
        total += shape.area()
    }
    return total
}

print(totalArea([Square(side: 2)]))
