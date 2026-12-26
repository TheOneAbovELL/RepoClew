package geometry

// Shape has an area.
type Shape interface {
	Area() float64
}

// Scale multiplies a value by a factor.
func Scale(value, factor float64) float64 {
	return value * factor
}
