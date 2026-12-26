mod shape;

use crate::shape::{scale, Shape};

struct Square {
    side: f64,
}

impl Shape for Square {
    fn area(&self) -> f64 {
        scale(self.side, self.side)
    }
}

fn total_area(shapes: &[Box<dyn Shape>]) -> f64 {
    let mut total = 0.0;
    for shape in shapes {
        total += shape.area();
    }
    total
}

fn main() {
    println!("{}", total_area(&[Box::new(Square { side: 2.0 })]));
}
