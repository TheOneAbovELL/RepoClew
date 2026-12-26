export interface HasArea {
  area(): number;
}

export abstract class Shape implements HasArea {
  abstract area(): number;
}

export type Factor = number;

export enum Unit { Cm, Inch }

export function scale(value: number, factor: Factor): number {
  return value * factor;
}
