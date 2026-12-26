import 'shape.dart';

class Square extends Shape {
  final double side;
  Square(this.side);

  @override
  double area() {
    return scale(side, side);
  }
}

double totalArea(List<Shape> shapes) {
  double total = 0;
  for (final shape in shapes) {
    total += shape.area();
  }
  return total;
}

void main() {
  print(totalArea([Square(2)]));
}
