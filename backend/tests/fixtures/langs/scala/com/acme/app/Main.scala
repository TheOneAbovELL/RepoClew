package com.acme.app

import com.acme.Shape
import com.acme.Scaling

class Square(side: Double) extends Shape {
  def area(): Double = Scaling.scale(side, side)
}

object Main {
  def totalArea(shapes: Seq[Shape]): Double = {
    var total = 0.0
    for (shape <- shapes) {
      total += shape.area()
    }
    total
  }

  def main(args: Array[String]): Unit = {
    println(totalArea(Seq(new Square(2))))
  }
}
