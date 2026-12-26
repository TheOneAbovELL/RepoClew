require_relative "shape"

class Square < Acme::Shape
  def initialize(side)
    @side = side
  end

  def area
    Acme::Shape.scale(@side, @side)
  end
end

def total_area(shapes)
  total = 0
  shapes.each do |shape|
    total += shape.area
  end
  total
end

puts total_area([Square.new(2)])
