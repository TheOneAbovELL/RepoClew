package main

import (
	"fmt"

	"acme.dev/shapes/geometry"
)

type Square struct {
	Side float64
}

func (s Square) Area() float64 {
	return geometry.Scale(s.Side, s.Side)
}

func totalArea(shapes []geometry.Shape) float64 {
	total := 0.0
	for _, shape := range shapes {
		total += shape.Area()
	}
	return total
}

func main() {
	fmt.Println(totalArea([]geometry.Shape{Square{Side: 2}}))
}
