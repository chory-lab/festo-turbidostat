"""
Pick up tips from column 0 of tip_rack_0, then eject them.

Usage:
    python test_pickup_and_eject.py
"""

import asyncio
import sys
sys.path.insert(0, '..')

from turbidostat import setup_deck


async def main():
    lh, res = await setup_deck(simulating=False)
    tip_rack = res["tip_racks"][0]

    for col, label in [(col, f"column {col}") for col in range(12)]:
        tips = tip_rack[col*8:(col+1)*8]
        print(f"tip_rack_0 {label}: picking up...")
        await lh.pick_up_tips(tips)
        print(f"tip_rack_0 {label}: ejecting...")
        await lh.drop_tips(tips)
        print(f"tip_rack_0 {label}: done.")

    print("All columns complete.")


asyncio.run(main())
