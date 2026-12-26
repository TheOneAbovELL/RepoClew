<?php
namespace Acme;

use Acme\Shape;
require_once __DIR__ . '/Shape.php';

class Square extends Shape
{
    public function __construct(private float $side) {}

    public function area(): float
    {
        return Shape::scale($this->side, $this->side);
    }
}

function total_area(array $shapes): float
{
    $total = 0;
    foreach ($shapes as $shape) {
        $total += $shape->area();
    }
    return $total;
}

echo total_area([new Square(2)]);
