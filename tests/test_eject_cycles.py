"""
Run 10 eject cycles directly on the PLR backend's pipettor.

Usage:
    python test_eject_cycles.py
"""

import asyncio
import sys
sys.path.insert(0, '..')

from turbidostat import setup_deck


async def main():
    lh, res = await setup_deck(simulating=False)

    for i in range(10):
        print(f"Eject {i+1}/10...")
        lh.backend.pipettor.eject_tips()
        print(f"  OK")

    print("Done.")


asyncio.run(main())
