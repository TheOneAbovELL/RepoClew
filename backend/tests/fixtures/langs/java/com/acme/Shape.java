package com.acme;

public abstract class Shape {
    public abstract double area();

    public static double scale(double value, double factor) {
        return value * factor;
    }
}
