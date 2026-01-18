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

    byonoy_lid_pickup_height = 27  # mm above the lid base
    byonoy_lid = byonoy.get_resource("byonoy_lid")
    byonoy_lid_position = Coordinate(x=538, y=-45, z=0)

    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    await lh.pick_up_resource(plate)
    await lh.drop_resource(plate, offset=Coordinate(18, 5.5, 33))
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    await lh.drop_resource(byonoy, offset=Coordinate(0, 0, byonoy._size_z+byonoy_lid_pickup_height))

async def cleanup_byonoy_read(lh: LiquidHandler, byonoy: ByonoyResource, plate: Plate):
    byonoy_lid = byonoy.get_resource("byonoy_lid")
    byonoy_lid_position = Coordinate(x=538, y=-45, z=0)

    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, 27))
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, 27))
    await lh.pick_up_resource(plate)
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
    lh = LiquidHandler(backend=FestoLiquidHandler(simulating=simulating), deck=FestoDeck())
    await lh.setup()

    # 1. Instantiate Resources
    plates = [Cor_96_wellplate_360ul_Fb(f"test_plate_{i}", with_lid=False) for i in range(3)]
    media_plates = [DeepWellPlate(f"media_plate_{i}", with_lid=False) for i in range(3)]
    tip_racks = [Festo1000uLTipRack(f"tip_rack_{i}") for i in range(3)]
    
    lid_park = Cor_96_wellplate_360ul_Fb("lid_park", with_lid=False)

    waste_washer = CustomWasher("waste_washer")
    bleach_washer = CustomWasher("bleach_washer")
    water_washers = [CustomWasher(f"water_washer_{i}") for i in range(6)]
    
    byonoy = ByonoyResource("byonoy")
    
    # 2. Assign Tip Racks
    for i, tip_rack in enumerate(tip_racks):
        lh.deck.assign_child_resource(tip_rack, location=lh.deck.tip_holder_positions[i])

    # 3. Assign Plates (Target Plates at 4, 5, 6)
    lh.deck.assign_child_resource(plates[0], location=lh.deck.plate_holder_positions[4])
    lh.deck.assign_child_resource(plates[1], location=lh.deck.plate_holder_positions[5])
    lh.deck.assign_child_resource(plates[2], location=lh.deck.plate_holder_positions[6])

    lh.deck.assign_child_resource(lid_park, location=lh.deck.plate_holder_positions[10])

    # 4. Assign Media Plates (Media Plates at 3, 7, 11)
    lh.deck.assign_child_resource(media_plates[0], location=lh.deck.plate_holder_positions[3])
    lh.deck.assign_child_resource(media_plates[1], location=lh.deck.plate_holder_positions[7])
    lh.deck.assign_child_resource(media_plates[2], location=lh.deck.plate_holder_positions[11])
    
    # 5. Assign Washers (Custom Coordinates)
    lh.deck.assign_child_resource(waste_washer, location=Coordinate(x=45, y=0, z=80))
    lh.deck.assign_child_resource(bleach_washer, location=Coordinate(x=5, y=0, z=80))
    
    for i, water_washer in enumerate(water_washers):
        # Logic: Alternating X between 45 and 5, stepping Y every 2 washers
        lh.deck.assign_child_resource(water_washer, location=Coordinate(x=45 - 40*(i%2), y=122 + (i//2)*108, z=80))

    # 6. Assign Reader
    lh.deck.assign_child_resource(byonoy, location=Coordinate(x=381, y=-45, z=13))

    # 7. Package resources for easy access
    resources = {
        "plates": plates,
        "media_plates": media_plates,
        "tip_racks": tip_racks,
        "lid_park": lid_park,
        "waste_washer": waste_washer,
        "bleach_washer": bleach_washer,
        "water_washers": water_washers,
        "byonoy": byonoy
    }

    return lh, resources

async def dilute_plate(lh: LiquidHandler, plate: Plate|None, media_plate:Plate, 
                       tip_rack: Festo1000uLTipRack, dilution_volumes: List[float],
                       bleach_washer, water_washers: List[CustomWasher] = None):
    if plate is None:
        return

    for column in range(6,12):
        column_volumes = dilution_volumes[column*8:(column+1)*8]
        tips = tip_rack[column*8:(column+1)*8]

        print("Picking up tips")
        await lh.pick_up_tips(tips)
        print("\n")
        
        print("Aspirating media")
        await lh.aspirate(media_plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[1]*8)
        print("\n")
        
        # Dispense into target plate
        print("Dispensing media")
        await lh.dispense(plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[2]*8)
        print("\n")

        # Mixing step could be added here
        mixing_volume = 100
        #for _ in range(3):
        #    await lh.aspirate(plate[column*8:(column+1)*8], vols=[mixing_volume]*8, liquid_height=[3]*8)
        #    await lh.dispense(plate[column*8:(column+1)*8], vols=[mixing_volume]*8, liquid_height=[3]*8)

        # Aspirate equal volume from target plate to maintain volume
        print("Aspirating waste")
        await lh.aspirate(plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[10.5]*8)
        print("\n")
        print("Dispensing waste")
        await lh.dispense([lh.deck.get_resource("waste_washer")]*8, vols=column_volumes, spread = 'tight', liquid_height=[10.5]*8)
        print("\n")

        await wash_tips(lh, bleach_washer, water_washers)
        await lh.drop_tips(tip_rack[column*8:(column+1)*8])


#waste_positions = [Coordinate(x=60, y=36 - 9*i, z=87) for i in range(8)]
#bleach_positions = [Coordinate(x=20, y=36 - 9*i, z=87) for i in range(8)]
#waters = [[Coordinate(x=60 - 40*(j%2), y=(36 - 9*i) + (j//2)*132, z=87) for i in range(8)] for j in range(6)]

async def wash_tips(lh: LiquidHandler, bleach_washer, water_washers: List[CustomWasher] = None):
    print("Washing tips...")
    await lh.backend.mix([bleach_washer]*8, volume = 500, cycles=1, spread = 'tight', offset=Coordinate(0,31,0))
    print("\n")
    for water_washer in water_washers:
        await lh.backend.mix([water_washer]*8, volume = 750, cycles=1, spread = 'tight', offset=Coordinate(0,31,0))

async def turbidostat():
    # Call the generic setup
    lh, res = await setup_deck(simulating=False)
    
    # Unpack resources needed for this workflow
    plates = res["plates"]
    media_plates = res["media_plates"]
    tip_racks = res["tip_racks"]
    byonoy = res["byonoy"]
    bleach_washer = res["bleach_washer"]
    water_washers = res["water_washers"]
    
    # Initialize controllers (assuming global plate_turbidostat_controllers exists)
    last_plate = None
    dilution_volumes = [0.0 for _ in range(96)]

    print("Starting Turbidostat Loop...")

    while True:
        for plate_idx, plate_turbidostat_controller in zip(range(len(plates)), plate_turbidostat_controllers):
            
            plate = plates[plate_idx]
            last_plate = plates[plate_idx - 1] if plate_idx > 0 else None
            
            await prepare_byonoy_read(lh, byonoy, plate)

            dilute_task = asyncio.create_task(dilute_plate(lh, 
                                                           last_plate, 
                                                           media_plates[plate_idx-1], 
                                                           tip_racks[plate_idx-1],
                                                           dilution_volumes,
                                                           bleach_washer, 
                                                           water_washers,
                                                           ))

            od_values = await read_plate_with_byonoy()

            # Assuming plate_turbidostat_controllers is defined globally as in your snippet
            dilution_volumes = [plate_turbidostat_controller[i].step(od_values[i]) for i in range(96)] 

            await asyncio.gather(dilute_task)
            await cleanup_byonoy_read(lh, byonoy, plate)
            
            last_plate = plate

async def test_dilute_plate():
    # Call the generic setup
    lh, res = await setup_deck(simulating=True)

    # Pick specific resources to test (e.g., the first set)
    # Note: Using index 0 means using the plate at deck pos 4 and media at pos 3
    # as defined in the master setup.
    plate = res["plates"][0]
    media_plate = res["media_plates"][0]
    tip_rack = res["tip_racks"][0]
    bleach_washer = res["bleach_washer"]
    water_washers = res["water_washers"]

    dilution_volumes = [50.0 for _ in range(96)]

    print(f"Testing dilution on {plate.name} using {media_plate.name}...")
    await dilute_plate(lh, plate, media_plate, tip_rack, dilution_volumes, bleach_washer, water_washers)


if __name__ == "__main__":
    #asyncio.run(turbidostat())
    asyncio.run(test_dilute_plate())