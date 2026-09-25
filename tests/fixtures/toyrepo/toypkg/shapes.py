from .helpers import log


class Shape:
    def __init__(self, name):
        self.name = name
        log(f"new {name}")

    def area(self):
        raise NotImplementedError

    @property
    def label(self):
        return self.name

    def describe(self):
        return f"{self.label}: {self.area():.2f}"


class Circle(Shape):
    def __init__(self, radius):
        super().__init__("circle")
        self.radius = radius

    def area(self):
        return 3.14159 * self.radius**2


class Square(Shape):
    def __init__(self, side):
        super().__init__("square")
        self.side = side

    def area(self):
        return self.side**2
