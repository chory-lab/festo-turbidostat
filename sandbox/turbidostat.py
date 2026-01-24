"""
Executable protocols and demos for Festo PLR.
"""

import asyncio
import math
import numpy as np
from typing import List
import json
import datetime
import os
import sys

from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.resources import Cor_96_wellplate_360ul_Fb
from pylabrobot.powder_dispensing import PowderDispenser
from pylabrobot.liquid_handling.backends.festo.festo_backend import FestoLiquidHandler
from pylabrobot.resources.coordinate import Coordinate
from pylabrobot.resources.festo.festo_deck import FestoDeck
from pylabrobot.resources.festo.festo_tips import Festo1000uLTipRack
from pylabrobot.resources.byonoy import ByonoyResource
from pylabrobot.resources.plate import Plate
from pylabrobot.resources.trough import Trough, TroughBottomType
from typing import List, Tuple, Dict
from pylabrobot.resources import Brand_96_wellplate_2200ul_Vb as DeepWellPlate

#from pyonoy import PyonoyReader

def CustomWasher(name: str) -> Trough:
  """Hamilton cat. no.: 56695-01 (white/translucent), 56695-02 (black/conductive)
  Trough 200 mL, w lid, self standing (V-bottom).
  True maximal volume capacity ~300 mL.
  Compatible with Trough_CAR_4R200_A00 (185436).
  """
  return Trough(
    name=name,
    size_x=38.0,
    size_y=122.0,
    size_z=95.0,
    material_z_thickness=1.5,
    through_base_to_container_base=1.2,
    max_volume=200_000,  # units: µL
    model=CustomWasher.__name__,
    bottom_type=TroughBottomType.FLAT,
    compute_volume_from_height= lambda h: h * 4636.0,
    compute_height_from_volume= lambda v: v / 4636.0,
  )


async def prepare_byonoy_read(lh: LiquidHandler, byonoy: ByonoyResource, plate: Plate):
    byonoy_lid = byonoy.get_resource("byonoy_lid")

    byonoy_lid_pickup_height = 24.5  # mm above the lid base
    byonoy_lid = byonoy.get_resource("byonoy_lid")
    byonoy_lid_position = Coordinate(x=556, y=-47, z=0)

    print("\n Picking up Byonoy lid from reader...")
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    print("\n Dropping Byonoy lid to park...")
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    print("\n Picking up plate to read...")
    await lh.pick_up_resource(plate, offset = Coordinate(0,0,-6))
    print("\n Dropping plate to Byonoy reader...")
    await lh.drop_resource(byonoy, offset=Coordinate(-4, 4.5, 31))
    print("\n Picking up Byonoy lid from park...")
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    print("\n Dropping Byonoy lid to reader...")
    await lh.drop_resource(byonoy, offset=Coordinate(0, 0, byonoy._size_z+byonoy_lid_pickup_height))


async def cleanup_byonoy_read(lh: LiquidHandler, byonoy: ByonoyResource, plate: Plate):
    byonoy_lid = byonoy.get_resource("byonoy_lid")
    byonoy_lid_position = Coordinate(x=556, y=-47, z=0)
    byonoy_lid_pickup_height = 24.5  # mm above the lid base


    print("\n Taking lid off Byonoy reader...")
    byonoy_lid.unassign()
    byonoy.assign_child_resource(byonoy_lid, location=Coordinate(0, 0, byonoy._size_z))
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))

    print("\n Dropping lid off at park position...")
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, byonoy_lid_pickup_height))

    print("\n Picking up plate to return...")
    plate.unassign()
    byonoy.assign_child_resource(plate, location=Coordinate(-4, 5, byonoy._size_z-3))
    await lh.pick_up_resource(plate)

    print("\n Dropping plate back to holder...")
    await lh.drop_resource(lh.deck.plate_holder_positions[0])

async def read_plate_with_byonoy(simulating=False):
    # Read plate here...
    data = {}  # Placeholder for read data

    # Convert to list of OD values


class TurbController:
    def __init__(self, id, setpoint: float = 0.2, max_dilution: float = 200.0, reset = False):
        self.id = id
        self.setpoint = setpoint
        self.max_dilution = max_dilution
        if reset:
            self.history = []
        else:
            self.history = self.load_history()
    
    def load_history(self):
        # Load history from json file named by self.id
        with open(f"local/{self.id}.json", "r") as f:
            self.history = json.load(f)

    def save_history(self):
        # Save self.history as json file named by self.id

        # Ensure local directory exists
        os.makedirs("local", exist_ok=True)
        with open(f"local/{self.id}.json", "w") as f:
            json.dump(self.history, f)
    
    def infer_k(self, od: float, current_time: datetime.datetime) -> float:
        if len(self.history) < 2:
            return 0.8  # Default growth rate estimate
        last_od = self.history[-1]["od"]
        last_time = datetime.datetime.fromisoformat(self.history[-1]["timestamp"])
        delta_time = (current_time - last_time).total_seconds() 
        if last_od <= 0:
            return 0.8
        k_estimate = (math.log(od) - math.log(last_od)) / (delta_time / 3600)
        return k_estimate

    def step(self, od: float) -> float:
        current_time = datetime.datetime.now()
        k_estimate = self.infer_k(od, current_time)
        next_delta_time = 12 * 60 
        transfer_vol_frac = od*np.exp(next_delta_time/3600*k_estimate) / self.setpoint
        transfer_vol = min(max(0.0, (transfer_vol_frac - 1.0) * 200.0), self.max_dilution)
        
        self.history.append({"od": od, 
                             "transfer_vol": transfer_vol,
                             "k": k_estimate, 
                             "timestamp": current_time.isoformat()})
        self.save_history()
        return transfer_vol

num_plates = 3
plate_turbidostat_controllers = [[TurbController(id = f"{i+j*96}", reset = True) for i in range(96)] for j in range(num_plates)]


async def setup_deck(simulating: bool = True) -> Tuple[LiquidHandler, Dict]:
    """
    Initializes the Festo LiquidHandler and assigns all resources to the deck
    according to the master configuration.
    
    Returns:
        lh: The initialized LiquidHandler
        resources: A dictionary containing lists of plates, racks, washers, etc.
    """
    #deck = Deck.load_from_json("festo_deck_configuration.json")
    lh = LiquidHandler(backend=FestoLiquidHandler(simulating=simulating), deck=FestoDeck())
    await lh.setup()

    # 1. Instantiate Resources
    plates = [Cor_96_wellplate_360ul_Fb(f"culture_plate_{i}", with_lid=True) for i in range(3)]
    media_plates = [DeepWellPlate(f"media_plate_{i}", with_lid=True) for i in range(6)]
    tip_racks = [Festo1000uLTipRack(f"tip_rack_{i}") for i in range(2)]
    
    lid_park = Cor_96_wellplate_360ul_Fb("lid_park", with_lid=False)

    waste_washer = CustomWasher("waste_washer")
    bleach_washer = CustomWasher("bleach_washer")
    water_washers = [CustomWasher(f"water_washer_{i}") for i in range(6)]
    
    byonoy = ByonoyResource("byonoy")
    
    # 2. Assign Tip Racks
    for i, tip_rack in enumerate(tip_racks):
        lh.deck.assign_child_resource(tip_rack, location=lh.deck.tip_holder_positions[i])

    # 3. Assign Plates
    plate_holders = [lh.deck.plate_holder_positions[0], lh.deck.plate_holder_positions[4]]
    lh.deck.assign_child_resource(plates[0], location=plate_holders[0])
    lh.deck.assign_child_resource(plates[1], location=plate_holders[1])

    # 4. Assign Media Plates (Media Plates at 1, 5, 2, 6, 3, 7)
    media_plate_holders = [lh.deck.plate_holder_positions[1],
                           lh.deck.plate_holder_positions[5],
                           lh.deck.plate_holder_positions[2],
                           lh.deck.plate_holder_positions[6],
                           lh.deck.plate_holder_positions[3],
                           lh.deck.plate_holder_positions[7]]
    
    for i, media_plate in enumerate(media_plates):
        lh.deck.assign_child_resource(media_plate, location=media_plate_holders[i])
    
    # 5. Assign Washers (Custom Coordinates)
    lh.deck.assign_child_resource(waste_washer, location=Coordinate(x=45, y=0, z=80))
    lh.deck.assign_child_resource(bleach_washer, location=Coordinate(x=5, y=0, z=80))
    
    for i, water_washer in enumerate(water_washers):
        # Logic: Alternating X between 45 and 5, stepping Y every 2 washers
        lh.deck.assign_child_resource(water_washer, location=Coordinate(x=45 - 40*(i%2), y=122 + (i//2)*108, z=80))

    # 6. Assign Reader
    lh.deck.assign_child_resource(byonoy, location=Coordinate(x=400, y=-47, z=5.5))

    # 7. Package resources for easy access
    resources = {
        "plates": plates,
        "media_plates": media_plates,
        "tip_racks": tip_racks,
        "lid_park": lid_park,
        "plate_holders": plate_holders,
        "waste_washer": waste_washer,
        "bleach_washer": bleach_washer,
        "water_washers": water_washers,
        "byonoy": byonoy
    }

    return lh, resources

async def dilute_plate(lh: LiquidHandler, plates: List[Plate]|None, media_plates: List[Plate], 
                       tip_racks: List[Festo1000uLTipRack], plate_idx: int, cycle_idx: int, plate_holders,
                       dilution_volumes: List[float], bleach_washer, water_washers: List[CustomWasher] = None):
    
    if all(v == 0.0 for v in dilution_volumes):
        print(f"No dilution needed for plate index {plate_idx} in cycle {cycle_idx}. Skipping.")
        return
    
    plate = plates[plate_idx]
    media_plate = media_plates[plate_idx]
    tip_rack = tip_racks[plate_idx]
    lid_park = plate_holders[(plate_idx+1)%2]  # Alternate lid park positions
    
    '''
    print("\n Picking up culture plate lid...")
    print(plate.lid.location)
    await lh.pick_up_resource(plate.lid)
    print("\n Dropping culture plate lid to park...")
    await lh.drop_resource(lid_park)

    print("\n Picking up media plate lid...")
    print(media_plate.location)
    print(media_plate.lid.location)
    await lh.pick_up_resource(media_plate.lid)
    print("\n Dropping media plate lid to park...")
    await lh.drop_resource(lid_park + Coordinate(0, 0, 8))
    '''
    for column in range(6,12):
        column_volumes = dilution_volumes[column*8:(column+1)*8]
        tips = tip_rack[column*8:(column+1)*8]
        print("\n")
        print(f"Picking up tips from {tip_rack.name}, column {column}...")
        await lh.pick_up_tips(tips)
        
        '''
        print("Aspirating media")
        await lh.aspirate(media_plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[1]*8)
        print("\n")
        
        # Dispense into target plate
        print("Dispensing media")
        await lh.dispense(plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[2]*8)
        print("\n")


        # Aspirate equal volume from target plate to maintain volume
        print("Aspirating waste")
        await lh.aspirate(plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[3.7]*8)
        print("\n")
        print("Dispensing waste")
        await lh.dispense([lh.deck.get_resource("waste_washer")]*8, vols=column_volumes, spread = 'tight', liquid_height=[10.5]*8)
        print("\n")

        await wash_tips(lh, bleach_washer, water_washers)
        '''
        print("Dropping tips")
        await lh.drop_tips(tip_rack[column*8:(column+1)*8])
    
    '''
    print("\n Replacing media plate lid...")
    await lh.pick_up_resource(lh.deck.get_resource(f"media_plate_{plate_idx}_lid"))
    await lh.drop_resource(media_plate)

    print("\n Replacing culture plate lid...")
    await lh.pick_up_resource(lh.deck.get_resource(f"culture_plate_{plate_idx}_lid"))
    await lh.drop_resource(plate)
    '''





async def wash_tips(lh: LiquidHandler, bleach_washer, water_washers: List[CustomWasher] = None):
    print("Washing tips...")
    await lh.backend.mix([bleach_washer]*8, volume = 500, cycles=1, spread = 'tight', offset=Coordinate(0,31,0))
    print("\n")
    for water_washer in water_washers:
        await lh.backend.mix([water_washer]*8, volume = 750, cycles=1, spread = 'tight', offset=Coordinate(0,31,0))

async def turbidostat():
    # Call the generic setup
    lh, res = await setup_deck(simulating=True)
    
    # Unpack resources needed for this workflow
    plates = res["plates"]
    media_plates = res["media_plates"]
    tip_racks = res["tip_racks"]
    byonoy = res["byonoy"]
    bleach_washer = res["bleach_washer"]
    water_washers = res["water_washers"]
    plate_holders = res["plate_holders"]
    
    # Initialize controllers (assuming global plate_turbidostat_controllers exists)
    last_plate = None
    dilution_volumes = [0.0 for _ in range(96)]

    print("Starting Turbidostat Loop...")

    while True:
        cycle_idx = 0
        for plate_idx, plate_turbidostat_controller in zip(range(len(plates)), plate_turbidostat_controllers):
            
            plate = plates[plate_idx]
            await prepare_byonoy_read(lh, byonoy, plate)

            dilute_task = asyncio.create_task(dilute_plate(lh, 
                                                           last_plate, 
                                                           media_plates, 
                                                           tip_racks,
                                                           plate_idx,
                                                           cycle_idx,
                                                           plate_holders,
                                                           dilution_volumes,
                                                           bleach_washer, 
                                                           water_washers,
                                                           ))

            od_values = await read_plate_with_byonoy()

            # Assuming plate_turbidostat_controllers is defined globally as in your snippet
            dilution_volumes = [plate_turbidostat_controller[i].step(od_values[i]) for i in range(96)] 

            # Save to database

            await asyncio.gather(dilute_task)
            await cleanup_byonoy_read(lh, byonoy, plate)
            
            last_plate = plate
        cycle_idx += 1

async def test_dilute_plate():
    # Call the generic setup
    lh, res = await setup_deck(simulating=False)

    # Pick specific resources to test (e.g., the first set)
    # Note: Using index 0 means using the plate at deck pos 4 and media at pos 3
    # as defined in the master setup.
    plates = res["plates"]
    media_plates = res["media_plates"]
    tip_racks = res["tip_racks"]
    bleach_washer = res["bleach_washer"]
    water_washers = res["water_washers"]
    plate_holders = res["plate_holders"]

    dilution_volumes = [50.0 for _ in range(96)]

    print(f"Testing dilution on {plates[0].name} using {media_plates[0].name}...")
    await dilute_plate(lh, plates, media_plates, tip_racks, 1, 0, plate_holders, dilution_volumes, bleach_washer, water_washers)

async def test_read_plate_with_byonoy(simulating=False):
    # Call the generic setup
    lh, res = await setup_deck(simulating=simulating)

    plates = res["plates"]
    byonoy = res["byonoy"]

    print(f"Testing Byonoy read on {plates[0].name}...")
    await prepare_byonoy_read(lh, byonoy, plates[0])
    od_values = await read_plate_with_byonoy()
    print("Read OD values:", od_values)
    await cleanup_byonoy_read(lh, byonoy, plates[0])

if __name__ == "__main__":
    simulating = "--simulating" in sys.argv
    asyncio.run(test_dilute_plate())