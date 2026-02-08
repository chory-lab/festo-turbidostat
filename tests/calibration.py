"""
Calibration script for Festo pipettor opening time -> volume mapping.

This script provides two calibration modes:
1. Aspirate calibration: Aspirate at variable opening times, dispense to excess
2. Dispense calibration: Aspirate to excess, dispense at variable opening times

Volumes can be measured gravimetrically or via absorbance.
"""

import asyncio
import sys
from dataclasses import dataclass
from typing import List, Tuple, Dict, Optional

from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.liquid_handling.backends.festo.festo_backend import FestoLiquidHandler
from pylabrobot.resources import Cor_96_wellplate_360ul_Fb
from pylabrobot.resources import Brand_96_wellplate_2200ul_Vb as DeepWellPlate
from pylabrobot.resources.coordinate import Coordinate
from pylabrobot.resources.festo.festo_deck import FestoDeck
from pylabrobot.resources.festo.festo_tips import Festo1000uLTipRack


# ============================================================================
# Simple op class for calibration (backend only needs resource, offset, liquid_height)
# ============================================================================

@dataclass
class CalibrationOp:
    resource: any
    offset: Coordinate
    liquid_height: Optional[float] = None


# ============================================================================
# Calibration Parameters
# ============================================================================

# Pressure settings (mbar)
ASPIRATE_PRESSURE = -20
DISPENSE_PRESSURE = 100

# Opening times for calibration sweeps (milliseconds)
OPENING_TIMES_TO_TEST = [20, 50, 100, 200, 300, 400]

# Excess opening time to ensure complete transfer (ms)
EXCESS_OPENING_TIME = 600

# Liquid heights (mm above well bottom)
SOURCE_LIQUID_HEIGHT = 0
TARGET_LIQUID_HEIGHT = 2.0


# ============================================================================
# Deck Setup
# ============================================================================

async def setup_calibration_deck(simulating: bool = True) -> Tuple[LiquidHandler, Dict]:
    """
    Initialize deck with minimal resources for calibration:
    - 1 tip rack
    - 1 dye source plate (media_plate_0)
    - 1 target plate (turbidostat_plate_0)
    """
    lh = LiquidHandler(backend=FestoLiquidHandler(simulating=simulating), deck=FestoDeck())
    await lh.setup()

    tip_rack = Festo1000uLTipRack("tip_rack_0")
    dye_source = DeepWellPlate("media_plate_0", with_lid=False)
    target_plate = Cor_96_wellplate_360ul_Fb("turbidostat_plate_0", with_lid=False)

    lh.deck.assign_child_resource(tip_rack, location=lh.deck.tip_holder_positions[0])
    lh.deck.assign_child_resource(dye_source, location=lh.deck.plate_holder_positions[1])
    lh.deck.assign_child_resource(target_plate, location=lh.deck.plate_holder_positions[0])

    resources = {
        "tip_rack": tip_rack,
        "dye_source": dye_source,
        "target_plate": target_plate,
    }

    return lh, resources


# ============================================================================
# Calibration Helpers
# ============================================================================

def build_calibration_ops(wells, liquid_height: float) -> List[CalibrationOp]:
    """Build calibration operation objects for the given wells."""
    return [
        CalibrationOp(
            resource=well,
            offset=Coordinate(0, 0, 0),
            liquid_height=liquid_height,
        )
        for well in wells
    ]


# ============================================================================
# Aspirate Calibration
# ============================================================================

async def run_aspirate_calibration(
    lh: LiquidHandler,
    resources: Dict,
    opening_times: List[int],
    aspirate_pressure: int = ASPIRATE_PRESSURE,
    dispense_pressure: int = DISPENSE_PRESSURE,
    excess_dispense_time: int = EXCESS_OPENING_TIME,
    source_column: int = 0,
    num_channels: int = 8,
):
    """
    Aspirate calibration: variable aspirate times, dispense to excess.
    
    This measures how much liquid is aspirated at different opening times.
    Dispense uses excess time to ensure all aspirated liquid is transferred.

    Args:
        lh: LiquidHandler instance
        resources: Dict with tip_rack, dye_source, target_plate
        opening_times: List of aspirate opening times (ms) to test
        aspirate_pressure: Pressure for aspiration (negative mbar)
        dispense_pressure: Pressure for dispense (positive mbar)
        excess_dispense_time: Opening time for dispense (ms) - excess to empty tips
        source_column: Column index in dye source to aspirate from
        num_channels: Number of channels to use (1-8)
    """
    tip_rack = resources["tip_rack"]
    dye_source = resources["dye_source"]
    target_plate = resources["target_plate"]

    use_channels = list(range(num_channels))

    print("=" * 60)
    print("ASPIRATE CALIBRATION")
    print("=" * 60)
    print(f"Testing {len(opening_times)} aspirate opening times: {opening_times}")
    print(f"Aspirate pressure: {aspirate_pressure} mbar")
    print(f"Dispense pressure: {dispense_pressure} mbar")
    print(f"Dispense opening time: {excess_dispense_time} ms (excess)")
    print(f"Source column: {source_column}")
    print(f"Channels: {use_channels}")
    print("=" * 60)

    for trial_idx, opening_time in enumerate(opening_times):
        tip_column = trial_idx % 12
        target_column = trial_idx % 12

        print(f"\n--- Trial {trial_idx + 1}/{len(opening_times)} ---")
        print(f"Aspirate opening time: {opening_time} ms")
        print(f"Tip column: {tip_column}, Target column: {target_column}")

        tips = tip_rack[tip_column * 8 : tip_column * 8 + num_channels]
        source_wells = dye_source[source_column * 8 : source_column * 8 + num_channels]
        target_wells = target_plate[target_column * 8 : target_column * 8 + num_channels]

        # 1. Pick up tips
        print(f"  Picking up tips from column {tip_column}...")
        await lh.pick_up_tips(tips)

        # 2. Aspirate with variable opening time
        print(f"  Aspirating at {aspirate_pressure} mbar for {opening_time} ms...")
        aspirate_ops = build_calibration_ops(source_wells, SOURCE_LIQUID_HEIGHT)
        await lh.backend.aspirate_calibration(
            aspirate_ops,
            use_channels,
            pressure=aspirate_pressure,
            opening_time=opening_time,
        )

        # 3. Dispense with excess time (empties tips completely)
        print(f"  Dispensing at {dispense_pressure} mbar for {excess_dispense_time} ms (excess)...")
        dispense_ops = build_calibration_ops(target_wells, TARGET_LIQUID_HEIGHT)
        await lh.backend.dispense_calibration(
            dispense_ops,
            use_channels,
            pressure=dispense_pressure,
            opening_time=excess_dispense_time,
        )

        # 4. Drop tips
        print(f"  Dropping tips to column {tip_column}...")
        await lh.drop_tips(tips)

        print(f"  Trial {trial_idx + 1} complete.")

    print("\n" + "=" * 60)
    print("ASPIRATE CALIBRATION COMPLETE")
    print(f"Tested aspirate opening times: {opening_times}")
    print(f"Measure dispensed volumes in target plate columns 0-{len(opening_times)-1}")
    print("Volume in each well = volume aspirated at that opening time")
    print("=" * 60)


# ============================================================================
# Dispense Calibration
# ============================================================================

async def run_dispense_calibration(
    lh: LiquidHandler,
    resources: Dict,
    opening_times: List[int],
    aspirate_pressure: int = ASPIRATE_PRESSURE,
    dispense_pressure: int = DISPENSE_PRESSURE,
    excess_aspirate_time: int = EXCESS_OPENING_TIME,
    source_column: int = 0,
    num_channels: int = 8,
):
    """
    Dispense calibration: aspirate to excess, variable dispense times.
    
    This measures how much liquid is dispensed at different opening times.
    Aspirate uses excess time to ensure tips are fully loaded.

    Args:
        lh: LiquidHandler instance
        resources: Dict with tip_rack, dye_source, target_plate
        opening_times: List of dispense opening times (ms) to test
        aspirate_pressure: Pressure for aspiration (negative mbar)
        dispense_pressure: Pressure for dispense (positive mbar)
        excess_aspirate_time: Opening time for aspirate (ms) - excess to fill tips
        source_column: Column index in dye source to aspirate from
        num_channels: Number of channels to use (1-8)
    """
    tip_rack = resources["tip_rack"]
    dye_source = resources["dye_source"]
    target_plate = resources["target_plate"]

    use_channels = list(range(num_channels))

    print("=" * 60)
    print("DISPENSE CALIBRATION")
    print("=" * 60)
    print(f"Testing {len(opening_times)} dispense opening times: {opening_times}")
    print(f"Aspirate pressure: {aspirate_pressure} mbar")
    print(f"Aspirate opening time: {excess_aspirate_time} ms (excess)")
    print(f"Dispense pressure: {dispense_pressure} mbar")
    print(f"Source column: {source_column}")
    print(f"Channels: {use_channels}")
    print("=" * 60)

    for trial_idx, opening_time in enumerate(opening_times):
        tip_column = trial_idx % 12
        target_column = trial_idx % 12

        print(f"\n--- Trial {trial_idx + 1}/{len(opening_times)} ---")
        print(f"Dispense opening time: {opening_time} ms")
        print(f"Tip column: {tip_column}, Target column: {target_column}")

        tips = tip_rack[tip_column * 8 : tip_column * 8 + num_channels]
        source_wells = dye_source[source_column * 8 : source_column * 8 + num_channels]
        target_wells = target_plate[target_column * 8 : target_column * 8 + num_channels]

        # 1. Pick up tips
        print(f"  Picking up tips from column {tip_column}...")
        await lh.pick_up_tips(tips)

        # 2. Aspirate with excess time (fills tips completely)
        print(f"  Aspirating at {aspirate_pressure} mbar for {excess_aspirate_time} ms (excess)...")
        aspirate_ops = build_calibration_ops(source_wells, SOURCE_LIQUID_HEIGHT)
        await lh.backend.aspirate_calibration(
            aspirate_ops,
            use_channels,
            pressure=aspirate_pressure,
            opening_time=int(opening_time*1.5),
        )

        # 3. Dispense with variable opening time
        print(f"  Dispensing at {dispense_pressure} mbar for {opening_time} ms...")
        dispense_ops = build_calibration_ops(target_wells, TARGET_LIQUID_HEIGHT)
        await lh.backend.dispense_calibration(
            dispense_ops,
            use_channels,
            pressure=dispense_pressure,
            opening_time=opening_time,
        )

        # 4. Drop tips (may still have residual liquid)
        print(f"  Dropping tips to column {tip_column}...")
        await lh.drop_tips(tips)

        print(f"  Trial {trial_idx + 1} complete.")

    print("\n" + "=" * 60)
    print("DISPENSE CALIBRATION COMPLETE")
    print(f"Tested dispense opening times: {opening_times}")
    print(f"Measure dispensed volumes in target plate columns 0-{len(opening_times)-1}")
    print("Volume in each well = volume dispensed at that opening time")
    print("=" * 60)



# ============================================================================
# Repeatability Test
# ============================================================================

async def run_repeatability_test(
    lh: LiquidHandler,
    resources: Dict,
    n_iterations: int = 10,
    aspirate_pressure: int = ASPIRATE_PRESSURE,
    dispense_pressure: int = DISPENSE_PRESSURE,
    aspirate_opening_time: int = 300,
    dispense_opening_time: int = 300,
    source_column: int = 0,
    target_column: int = 0,
    num_channels: int = 8,
):
    """
    Repeatability test: run the same aspirate/dispense cycle multiple times.

    Uses a single column of tips and dispenses into the same target wells each
    iteration. This tests how consistent the pipetting is at fixed parameters.

    Args:
        lh: LiquidHandler instance
        resources: Dict with tip_rack, dye_source, target_plate
        n_iterations: Number of times to repeat the cycle
        aspirate_pressure: Pressure for aspiration (negative mbar)
        dispense_pressure: Pressure for dispense (positive mbar)
        aspirate_opening_time: Opening time for aspirate (ms)
        dispense_opening_time: Opening time for dispense (ms)
        source_column: Column index in dye source to aspirate from
        target_column: Column index in target plate to dispense into
        num_channels: Number of channels to use (1-8)
    """
    tip_rack = resources["tip_rack"]
    dye_source = resources["dye_source"]
    target_plate = resources["target_plate"]

    use_channels = list(range(num_channels))

    print("=" * 60)
    print("REPEATABILITY TEST")
    print("=" * 60)
    print(f"Iterations: {n_iterations}")
    print(f"Aspirate: {aspirate_pressure} mbar, {aspirate_opening_time} ms")
    print(f"Dispense: {dispense_pressure} mbar, {dispense_opening_time} ms")
    print(f"Source column: {source_column}, Target column: {target_column}")
    print(f"Channels: {use_channels}")
    print("=" * 60)

    tips = tip_rack[target_column * 8 : target_column * 8 + num_channels]
    source_wells = dye_source[source_column * 8 : source_column * 8 + num_channels]
    target_wells = target_plate[target_column * 8 : target_column * 8 + num_channels]

    # Pick up tips once
    print(f"\nPicking up tips from column {target_column}...")
    await lh.pick_up_tips(tips)

    aspirate_ops = build_calibration_ops(source_wells, SOURCE_LIQUID_HEIGHT)
    dispense_ops = aspirate_ops

    for i in range(n_iterations):
        print(f"\n--- Iteration {i + 1}/{n_iterations} ---")

        print(f"  Aspirating at {aspirate_pressure} mbar for {aspirate_opening_time} ms...")
        await lh.backend.aspirate_calibration(
            aspirate_ops,
            use_channels,
            pressure=aspirate_pressure,
            opening_time=aspirate_opening_time,
        )

        print(f"  Dispensing at {dispense_pressure} mbar for {dispense_opening_time} ms...")
        await lh.backend.dispense_calibration(
            dispense_ops,
            use_channels,
            pressure=dispense_pressure,
            opening_time=dispense_opening_time,
        )

    # Drop tips at the end
    print(f"\nDropping tips to column {target_column}...")
    await lh.drop_tips(tips)

    print("\n" + "=" * 60)
    print("REPEATABILITY TEST COMPLETE")
    print(f"Ran {n_iterations} iterations at fixed parameters")
    print(f"Final volume in target column {target_column} = {n_iterations} x dispensed volume")
    print("=" * 60)


async def main_repeatability(simulating: bool = True):
    """Run repeatability test with default parameters."""
    lh, resources = await setup_calibration_deck(simulating=simulating)
    await run_repeatability_test(
        lh,
        resources,
        n_iterations=10,
        aspirate_opening_time=30,
        dispense_opening_time=300,
        num_channels=8,
    )


# ============================================================================
# Entry Points
# ============================================================================

async def main_aspirate(simulating: bool = True):
    """Run aspirate calibration with default parameters."""
    lh, resources = await setup_calibration_deck(simulating=simulating)
    await run_aspirate_calibration(
        lh,
        resources,
        opening_times=OPENING_TIMES_TO_TEST,
        num_channels=8,
    )


async def main_dispense(simulating: bool = True):
    """Run dispense calibration with default parameters."""
    lh, resources = await setup_calibration_deck(simulating=simulating)
    await run_dispense_calibration(
        lh,
        resources,
        opening_times=OPENING_TIMES_TO_TEST,
        num_channels=8,
    )


async def main_both(simulating: bool = True):
    """Run both calibrations sequentially (requires 2 target plates or manual swap)."""
    lh, resources = await setup_calibration_deck(simulating=simulating)
    
    print("\n" + "#" * 60)
    print("# RUNNING ASPIRATE CALIBRATION FIRST")
    print("#" * 60 + "\n")
    await run_aspirate_calibration(
        lh,
        resources,
        opening_times=OPENING_TIMES_TO_TEST,
        num_channels=8,
    )
    
    input("\nSwap target plate and press Enter to continue with dispense calibration...")
    
    print("\n" + "#" * 60)
    print("# RUNNING DISPENSE CALIBRATION")
    print("#" * 60 + "\n")
    await run_dispense_calibration(
        lh,
        resources,
        opening_times=OPENING_TIMES_TO_TEST,
        num_channels=8,
    )


if __name__ == "__main__":
    simulating = "--simulating" in sys.argv or "-s" in sys.argv
    asyncio.run(main_repeatability(simulating=simulating))
