namespace Acme.Geometry;

public abstract class Shape
{
    public abstract double Area();

    public static double Scale(double value, double factor)
    {
        return value * factor;
    }
}
