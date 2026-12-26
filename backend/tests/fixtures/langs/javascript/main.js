import { Shape, scale } from "./shapes";

class Square extends Shape {
  constructor(side) {
    super();
    this.side = side;
  }
  area() {
    return scale(this.side, this.side);
  }
}

const totalArea = (shapes) => {
  let total = 0;
  for (const shape of shapes) {
    total += shape.area();
  }
  return total;
};

console.log(totalArea([new Square(2)]));
