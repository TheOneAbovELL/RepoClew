/// Something with an area.
pub trait Shape {
    fn area(&self) -> f64;
}

pub fn scale(value: f64, factor: f64) -> f64 {
    value * factor
}
