#pragma once

namespace acme {

class Shape {
public:
    virtual ~Shape() = default;
    virtual double area() const = 0;
};

inline double scale(double value, double factor) {
    return value * factor;
}

}
