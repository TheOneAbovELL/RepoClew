<?php
namespace Acme;

abstract class Shape
{
    abstract public function area(): float;

    public static function scale(float $value, float $factor): float
    {
        return $value * $factor;
    }
}
