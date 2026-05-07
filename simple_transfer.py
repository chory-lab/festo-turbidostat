"""
Simple transfer: pick up tips, aspirate from plate column 0, dispense to column 1, return tips.
"""

import asyncio
import sys

from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.liquid_handling.backends.festo.festo_backend import FestoLiquidHandler
from pylabrobot.resources import Cor_96_wellplate_360ul_Fb
from pylabrobot.resources.festo.festo_deck import FestoDeck
from pylabrobot.resources.festo.festo_tips import Festo1000uLTipRack


async def simple_transfer(simulating=True):
    lh = LiquidHandler(backend=FestoLiquidHandler(simulating=simulating), deck=FestoDeck())
    await lh.setup()
    await lh.backend.home()

    plate = Cor_96_wellplate_360ul_Fb("plate_0", with_lid=False)
    tip_rack = Festo1000uLTipRack("tip_rack_0")

    lh.deck.assign_child_resource(tip_rack, location=lh.deck.tip_holder_positions[0])
    lh.deck.assign_child_resource(plate, location=lh.deck.plate_holder_positions[0])

    tips = tip_rack[0:8]
    await lh.pick_up_tips(tips)

    await lh.aspirate(plate["A1:H1"], vols=[100] * 8)
    await lh.dispense(plate["A2:H2"], vols=[100] * 8)

    await lh.drop_tips(tips)

    print("Transfer complete.")


if __name__ == "__main__":
    simulating = "--simulating" in sys.argv
    asyncio.run(simple_transfer(simulating=simulating))
