#include <stdio.h>
#include "shape.h"

static double total_area(struct square *items, int count) {
    double total = 0;
    for (int i = 0; i < count; i++) {
        total += scale(items[i].side, items[i].side);
    }
    return total;
}

int main(void) {
    struct square items[] = {{2.0}};
    printf("%f\n", total_area(items, 1));
    return 0;
}
