package com.acme

trait Shape {
  def area(): Double
}

object Scaling {
  def scale(value: Double, factor: Double): Double = value * factor
}
