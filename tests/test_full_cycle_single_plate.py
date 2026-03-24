"""
Test one full turbidostat cycle for a single plate:
prepare read -> read ODs -> compute dilution volumes -> dilute -> cleanup read.

Useful for verifying the read/dilute interleaving before running the full loop.
"""

import asyncio
import datetime
import sys
sys.path.insert(0, '..')

from turbidostat import (
    setup_deck,
    prepare_byonoy_read,
    cleanup_byonoy_read,
    dilute_plate,
    read_plate_with_byonoy,
    TurbController,
)
from washer import FestoWasher
from byonoy import ByonoyAbsorbance96


async def test_full_cycle_single_plate(simulating=False):
    lh, res = await setup_deck(simulating=simulating)

    plates = res["plates"]
    media_plates = res["media_plates"]
    tip_racks = res["tip_racks"]
    byonoy = res["byonoy"]
    bleach_washer = res["bleach_washer"]
    water_washers = res["water_washers"]
    plate_holders = res["plate_holders"]

    plate_idx = 0
    cycle_idx = 0

    controllers = [TurbController(id=f"test_{i}", reset=True) for i in range(96)]

    reader = None
    plate_sim = None
    if not simulating:
        reader = ByonoyAbsorbance96()
        await reader.setup()
    else:
        from simulation_model import PlateSimulator
        plate_sim = PlateSimulator()

    print(f"Preparing Byonoy read for {plates[plate_idx].name}...")
    await prepare_byonoy_read(lh, byonoy, plates[plate_idx])

    print("Reading ODs...")
    od_values = await read_plate_with_byonoy(
        reader=reader,
        simulating=simulating,
        plate_sim=plate_sim,
        delta_hours=25/60,
    )
    print(f"OD values (first 8): {[round(v, 3) for v in od_values[:8]]}")

    sim_time = datetime.datetime.now()
    step_results = [controllers[i].step(od_values[i], sim_time) for i in range(96)]
    dilution_volumes = [r["replacement_vol"] for r in step_results]
    print(f"Dilution volumes (first 8): {[round(v, 2) for v in dilution_volumes[:8]]}")

    with FestoWasher(port='COM3', unit=2, simulating=simulating) as washer_pumps:
        print("Diluting plate...")
        await dilute_plate(
            lh, plates, media_plates, tip_racks,
            plate_idx, cycle_idx, plate_holders,
            dilution_volumes, washer_pumps, bleach_washer, water_washers,
        )

    print("Cleaning up Byonoy read...")
    plate_holder_idx = plate_idx * 4
    await cleanup_byonoy_read(lh, byonoy, plates[plate_idx], plate_holder_idx)

    if reader is not None:
        await reader.stop()

    print("Full cycle complete.")


if __name__ == "__main__":
    simulating = "--simulating" in sys.argv
    asyncio.run(test_full_cycle_single_plate(simulating=simulating))
