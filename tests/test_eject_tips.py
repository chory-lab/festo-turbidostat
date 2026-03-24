"""
Eject tips directly via the Festo pipettor, without setting up the deck.

Usage:
    python test_eject_tips.py
"""

import sys
sys.path.insert(0, '..')

from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.liquid_handling.backends.festo.festo_backend import FestoLiquidHandler
from pylabrobot.resources.festo.festo_deck import FestoDeck


lh = LiquidHandler(backend=FestoLiquidHandler(simulating=False, home_on_setup=False), deck=FestoDeck())

print("Ejecting tips...")
response = lh.backend.pipettor.eject_tips()
print(f"Response: {response}")
