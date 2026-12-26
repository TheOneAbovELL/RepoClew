package com.acme.app;

import com.acme.Shape;
import java.util.List;

public class Square extends Shape {
    private final double side;

    public Square(double side) {
        this.side = side;
    }

    @Override
    public double area() {
        return Shape.scale(side, side);
    }

    static double totalArea(List<Shape> shapes) {
        double total = 0;
        for (Shape shape : shapes) {
            total += shape.area();
        }
        return total;
    }

    public static void main(String[] args) {
        System.out.println(totalArea(List.of(new Square(2))));
    }
}
