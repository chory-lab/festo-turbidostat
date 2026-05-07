"""
Print current axis positions in both machine and world coordinates.

Usage:
    python print_axis_positions.py
"""

import asyncio
import sys
sys.path.insert(0, '.')

from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.liquid_handling.backends.festo.festo_backend import (
    FestoLiquidHandler, PipettorTool, GripperTool
)
from pylabrobot.resources.festo.festo_deck import FestoDeck


async def main():
    lh = LiquidHandler(
        backend=FestoLiquidHandler(simulating=False, home_on_setup=False),
        deck=FestoDeck()
    )
    await lh.setup()

    response = lh.backend.gantry.get_location()
    coords = [c.position for c in response.coordinates]
    # Server axis order: ZP=0, ZG=1, X=2, Y=3
    machine = {"ZP": coords[0], "ZG": coords[1], "X": coords[2], "Y": coords[3]}

    world_pipe = lh.backend.convert_machine_coords_to_world_coords(machine, PipettorTool)
    world_grip = lh.backend.convert_machine_coords_to_world_coords(machine, GripperTool)

    print(f"Machine:      X={machine['X']:8.3f}  Y={machine['Y']:8.3f}  ZP={machine['ZP']:8.3f}  ZG={machine['ZG']:8.3f}")
    print(f"World(Pipe):  x={world_pipe.x:8.3f}  y={world_pipe.y:8.3f}  z={world_pipe.z:8.3f}")
    print(f"World(Grip):  x={world_grip.x:8.3f}  y={world_grip.y:8.3f}  z={world_grip.z:8.3f}")


asyncio.run(main())
