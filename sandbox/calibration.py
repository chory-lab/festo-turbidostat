"""
Calibration script for Festo pipettor opening time -> volume mapping.

This script iterates through tip positions, aspirating with raw commands
at fixed pressure and variable opening times, then dispensing to a target plate.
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
ASPIRATE_PRESSURE = -30   # Negative for aspiration (gentle, ~"sipping" pressure)
DISPENSE_PRESSURE = 100   # Positive for dispense (use excess time to ensure full dispense)
DISPENSE_OPENING_TIME = 500  # ms - excess time to ensure complete dispense

# Opening times to test (milliseconds)
OPENING_TIMES_TO_TEST = [50, 100, 150, 200, 300, 400, 500, 600, 800, 1000]

# Liquid heights (mm above well bottom)
SOURCE_LIQUID_HEIGHT = 5.0   # Height in dye source wells
TARGET_LIQUID_HEIGHT = 10.0  # Height for dispensing (above well to avoid contact)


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

    # Resources
    tip_rack = Festo1000uLTipRack("tip_rack_0")
    dye_source = DeepWellPlate("media_plate_0", with_lid=False)
    target_plate = Cor_96_wellplate_360ul_Fb("turbidostat_plate_0", with_lid=False)

    # Assign to deck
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
# Main Calibration Routine
# ============================================================================

async def run_calibration(
    lh: LiquidHandler,
    resources: Dict,
    opening_times: List[int],
    aspirate_pressure: int = ASPIRATE_PRESSURE,
    dispense_pressure: int = DISPENSE_PRESSURE,
    dispense_opening_time: int = DISPENSE_OPENING_TIME,
    source_column: int = 0,
    num_channels: int = 8,
):
    """
    Run calibration sequence testing different opening times.

    For each opening time:
    1. Pick up tips from next available column
    2. Aspirate from dye source (column 0) with raw command
    3. Dispense to target plate with raw command (excess time)
    4. Drop tips back to tip rack

    Args:
        lh: LiquidHandler instance
        resources: Dict with tip_rack, dye_source, target_plate
        opening_times: List of opening times (ms) to test
        aspirate_pressure: Pressure for aspiration (negative mbar)
        dispense_pressure: Pressure for dispense (positive mbar)
        dispense_opening_time: Opening time for dispense (ms) - use excess
        source_column: Column index in dye source to aspirate from
        num_channels: Number of channels to use (1-8)
    """
    tip_rack = resources["tip_rack"]
    dye_source = resources["dye_source"]
    target_plate = resources["target_plate"]

    use_channels = list(range(num_channels))

    print("=" * 60)
    print("CALIBRATION START")
    print(f"Testing {len(opening_times)} opening times: {opening_times}")
    print(f"Aspirate pressure: {aspirate_pressure} mbar")
    print(f"Dispense pressure: {dispense_pressure} mbar")
    print(f"Dispense opening time: {dispense_opening_time} ms (excess)")
    print(f"Source column: {source_column}")
    print(f"Channels: {use_channels}")
    print("=" * 60)

    for trial_idx, opening_time in enumerate(opening_times):
        tip_column = trial_idx % 12  # Wrap around if more than 12 trials
        target_column = trial_idx % 12

        print(f"\n--- Trial {trial_idx + 1}/{len(opening_times)} ---")
        print(f"Opening time: {opening_time} ms")
        print(f"Tip column: {tip_column}, Target column: {target_column}")

        # Get resources for this trial
        tips = tip_rack[tip_column * 8 : tip_column * 8 + num_channels]
        source_wells = dye_source[source_column * 8 : source_column * 8 + num_channels]
        target_wells = target_plate[target_column * 8 : target_column * 8 + num_channels]

        # 1. Pick up tips
        print(f"  Picking up tips from column {tip_column}...")
        await lh.pick_up_tips(tips)

        # 2. Aspirate from dye source with raw command
        print(f"  Aspirating at {aspirate_pressure} mbar for {opening_time} ms...")
        aspirate_ops = build_calibration_ops(source_wells, SOURCE_LIQUID_HEIGHT)
        await lh.backend.aspirate_calibration(
            aspirate_ops,
            use_channels,
            pressure=aspirate_pressure,
            opening_time=opening_time,
        )

        # 3. Dispense to target plate with raw command (excess time)
        print(f"  Dispensing at {dispense_pressure} mbar for {dispense_opening_time} ms...")
        dispense_ops = build_calibration_ops(target_wells, TARGET_LIQUID_HEIGHT)
        await lh.backend.dispense_calibration(
            dispense_ops,
            use_channels,
            pressure=dispense_pressure,
            opening_time=dispense_opening_time,
        )

        # 4. Drop tips back
        print(f"  Dropping tips to column {tip_column}...")
        await lh.drop_tips(tips)

        print(f"  Trial {trial_idx + 1} complete.")

    print("\n" + "=" * 60)
    print("CALIBRATION COMPLETE")
    print(f"Tested opening times: {opening_times}")
    print("Measure dispensed volumes in target plate columns 0-{len(opening_times)-1}")
    print("=" * 60)


# ============================================================================
# Entry Point
# ============================================================================

async def main(simulating: bool = True):
    """Run 8-channel calibration with default opening times."""
    lh, resources = await setup_calibration_deck(simulating=simulating)

    await run_calibration(
        lh,
        resources,
        opening_times=OPENING_TIMES_TO_TEST,
        num_channels=8,
    )


if __name__ == "__main__":
    simulating = "--simulating" in sys.argv or "-s" in sys.argv
    print(f"Simulating: {simulating}")
    asyncio.run(main(simulating=simulating))
