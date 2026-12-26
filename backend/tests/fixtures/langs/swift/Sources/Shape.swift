import Foundation

protocol Shape {
    func area() -> Double
}

func scale(_ value: Double, by factor: Double) -> Double {
    return value * factor
}
