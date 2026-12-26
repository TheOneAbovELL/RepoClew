package com.acme.app

import com.acme.Shape
import com.acme.scale

class Square(private val side: Double) : Shape() {
    override fun area(): Double {
        return scale(side, side)
    }
}

fun totalArea(shapes: List<Shape>): Double {
    var total = 0.0
    for (shape in shapes) {
        total += shape.area()
    }
    return total
}

fun main() {
    println(totalArea(listOf(Square(2.0))))
}
