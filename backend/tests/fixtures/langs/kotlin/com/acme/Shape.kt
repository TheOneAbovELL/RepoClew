package com.acme

abstract class Shape {
    abstract fun area(): Double
}

fun scale(value: Double, factor: Double): Double {
    return value * factor
}
