using System;
using System.Collections.Generic;
using Acme.Geometry;

namespace Acme.App;

public class Square : Shape
{
    private readonly double _side;
    public Square(double side) { _side = side; }
    public override double Area() => Shape.Scale(_side, _side);
}

public static class Program
{
    static double TotalArea(IEnumerable<Shape> shapes)
    {
        double total = 0;
        foreach (var shape in shapes)
        {
            total += shape.Area();
        }
        return total;
    }

    public static void Main(string[] args)
    {
        Console.WriteLine(TotalArea(new[] { new Square(2) }));
    }
}
