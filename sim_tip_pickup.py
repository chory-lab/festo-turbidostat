"""
Simulate tip pickup from column 0 of tip_rack_0 and print world + machine coords.
"""
import asyncio
import sys
sys.path.insert(0, '.')

from turbidostat import setup_deck
from pylabrobot.resources.coordinate import Coordinate
from pylabrobot.liquid_handling.backends.festo.festo_backend import PipettorTool


async def main():
    lh, res = await setup_deck(simulating=True)
    tip_rack = res["tip_racks"][0]

    tips = tip_rack[0:8]  # first column

    # Compute world coord the same way pick_up_tips does
    reference_op_resource = tips[0]
    world_coord = reference_op_resource.get_absolute_location()
    pickup_world = Coordinate(world_coord.x, world_coord.y, world_coord.z + 8)

    machine_coords = lh.backend.convert_world_coords_to_machine_coords(pickup_world, PipettorTool)

    print(f"Tip spot absolute location : {world_coord}")
    print(f"Pickup world coord (+8 z)  : {pickup_world}")
    print(f"Machine coords             : {machine_coords}")

    # lh.stop() not implemented for FestoLiquidHandler


asyncio.run(main())
