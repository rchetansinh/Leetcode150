class Engine:
    def start(self) -> str:
        return "Combustion engine roaring."

class ElectricMotor:
    def start(self) -> str:
        return "Electric motor humming silently."

class Car:  # Car HAS-A power_unit (Composition)
    def __init__(self, model: str, power_unit):
        self.model = model
        self.power_unit = power_unit  # Injected component

    def drive(self) -> str:
        # Delegates startup to whatever component was passed in
        return f"{self.model}: {self.power_unit.start()}"

# Swap behavior dynamically without changing the Car class!
petrol_car = Car("Sedan", Engine())
ev_car = Car("EV Concept", ElectricMotor())

print(petrol_car.drive())  # Sedan: Combustion engine roaring.
print(ev_car.drive())      # EV Concept: Electric motor humming silently.