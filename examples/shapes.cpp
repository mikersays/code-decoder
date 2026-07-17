// shapes.cpp — measure a few circles and describe them
#include <iostream>
#include <vector>
using namespace std;

// A blueprint for circle shapes.
class Circle {
private:
    double radius;  // distance from the middle to the edge
public:
    Circle(double r) {
        radius = r;
    }
    double area() {
        return 3.14159 * radius * radius;
    }
};

int main() {
    vector<double> sizes = {1.0, 2.5, 4.0};  // radii to try

    // Make a circle of each size and report how big it is.
    for (int i = 0; i < 3; i++) {
        Circle c(sizes[i]);
        double a = c.area();

        if (a > 20.0) {
            cout << "Circle " << i + 1 << " is big: " << a << endl;
        } else {
            cout << "Circle " << i + 1 << " is small: " << a << endl;
        }
    }

    return 0;
}
