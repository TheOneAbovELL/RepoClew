import { Shape, scale } from "./shapes";

export class Square extends Shape {
  constructor(private side: number) {
    super();
  }
  area(): number {
    return scale(this.side, this.side);
  }
}

export const totalArea = (shapes: Shape[]): number => {
  return shapes.reduce((sum, s) => sum + s.area(), 0);
};
