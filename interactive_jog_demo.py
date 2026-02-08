"""
Interactive jog mode for manual robot control.
"""

import asyncio
import sys

from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.liquid_handling.backends.festo.festo_backend import FestoLiquidHandler
from pylabrobot.resources.festo.festo_deck import FestoDeck


async def interactive_jog_demo():
    """Launch interactive jog mode for manual robot control."""
    lh = LiquidHandler(backend=FestoLiquidHandler(simulating=False), deck=FestoDeck())
    await lh.setup()
    lh.backend.jog()


if __name__ == "__main__":
    asyncio.run(interactive_jog_demo())
