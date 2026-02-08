from agrow_pumps import AgrowModbusInterface
from enum import Enum


class Pump(Enum):
    DRAIN_WASTE = 0
    ADD_BLEACH = 1


class FestoWasher(AgrowModbusInterface):

    def __init__(self, port, unit, simulating=False):
        self.simulating = simulating
        if not simulating:
            super().__init__(port, unit)

    def __enter__(self):
        if self.simulating:
            return self
        return super().__enter__()

    def __exit__(self, *args):
        if self.simulating:
            return
        return super().__exit__(*args)

    def drain_waste_and_add_bleach(self):
        if self.simulating:
            return
        print(self.modbus_pump_map)
        self.pump_by_number(0, 60, speed='high')
        self.pump_by_number(1, 30, speed='high')

if __name__=='__main__':
    with FestoWasher(port = 'COM3', unit=2) as washer:
        washer.drain_waste_and_add_bleach()