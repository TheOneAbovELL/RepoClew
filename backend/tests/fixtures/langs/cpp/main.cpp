#include <iostream>
#include <vector>
#include "shape.hpp"

class Square : public acme::Shape {
public:
    explicit Square(double side) : side_(side) {}
    double area() const override;
private:
    double side_;
};

double Square::area() const {
    return acme::scale(side_, side_);
}

double total_area(const std::vector<acme::Shape*>& shapes) {
    double total = 0;
    for (const auto* shape : shapes) {
        total += shape->area();
    }
    return total;
}

int main() {
    Square s(2);
    std::cout << total_area({&s}) << std::endl;
    return 0;
}
