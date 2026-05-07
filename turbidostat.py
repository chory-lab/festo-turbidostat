"""
Executable protocols and demos for Festo PLR.
"""

import asyncio
import logging
import math
import numpy as np
from threading import Thread
from typing import List
import json
import datetime
import os
import sys
import sqlite3
import time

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

from washer import FestoWasher
from byonoy import ByonoyAbsorbance96, ByonoyInitRequiredError

logger = logging.getLogger(__name__)


def setup_logging():
    os.makedirs("local", exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = f"local/turbidostat_{timestamp}.log"

    file_handler = logging.FileHandler(log_path)
    file_handler.setLevel(logging.DEBUG)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(file_handler)
    root.addHandler(console_handler)

    logger.info(f"Logging to {log_path}")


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

    logger.info("Picking up Byonoy lid from reader...")
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))

    logger.info("Dropping Byonoy lid to park...")
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    logger.info(f"Picking up {plate.name} to read...")
    await lh.pick_up_resource(plate, offset = Coordinate(0,0,-4))
    logger.info("Dropping plate to Byonoy reader...")
    await lh.drop_resource(byonoy, offset=Coordinate(2, 4.5, 28))
    logger.info("Picking up Byonoy lid from park...")
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    logger.info("Dropping Byonoy lid to reader...")
    await lh.drop_resource(byonoy, offset=Coordinate(0, 0, byonoy._size_z+byonoy_lid_pickup_height-3), speed=20)


async def cleanup_byonoy_read(lh: LiquidHandler, byonoy: ByonoyResource, plate: Plate, plate_holder_idx:int):
    byonoy_lid = byonoy.get_resource("byonoy_lid")
    byonoy_lid_position = Coordinate(x=556, y=-47, z=0)
    byonoy_lid_pickup_height = 24.5  # mm above the lid base


    print("\n Taking lid off Byonoy reader...")
    byonoy_lid.unassign()
    byonoy.assign_child_resource(byonoy_lid, location=Coordinate(0, 0, byonoy._size_z))
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))

    print("\n Dropping lid off at park position...")
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, byonoy_lid_pickup_height), speed=40)

    print(f"\n Picking up {plate.name} from byonoy to return...")
    plate.unassign()
    byonoy.assign_child_resource(plate, location=Coordinate(2, 5, byonoy._size_z-6))
    await lh.pick_up_resource(plate)

    print(f"\n Dropping {plate.name} back to holder...")
    await lh.drop_resource(lh.deck.plate_holder_positions[plate_holder_idx])

    print("\n Picking up Byonoy lid from park...")
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    print("\n Dropping Byonoy lid to reader...")
    await lh.drop_resource(byonoy, offset=Coordinate(0, 0, byonoy._size_z+byonoy_lid_pickup_height-3), speed=40)
    byonoy_lid.unassign()
    byonoy.assign_child_resource(byonoy_lid, location=Coordinate(0, 0, 33))
    byonoy_lid = byonoy.get_resource("byonoy_lid")



async def reinitialize_byonoy(lh, byonoy, reader, plate, plate_holder_idx, plate_in_reader=True):
    """Remove plate (if in reader), re-run reference init with empty reader, return plate."""
    if plate_in_reader:
        print("Byonoy needs re-initialization — removing plate from reader...")
        await cleanup_byonoy_read(lh, byonoy, plate, plate_holder_idx)
    print("Running Byonoy reference initialization (empty reader)...")
    await reader.setup(verbose=False)
    print("Re-initialization complete, returning plate to reader...")
    await prepare_byonoy_read(lh, byonoy, plate)


def absorbance_to_od(absorbance):
    """Convert measured plate reader absorbance at 600nm to OD600.
    Calibrated 2026-03-19 from standard curve (R²=0.987).
    Previous: (absorbance - 0.0925) / 0.1705
    """
    return (absorbance - 0.0908) / 0.2041

def absorbances_to_od(absorbance_values: List[float]) -> List[float]:
    return [absorbance_to_od(v) for v in absorbance_values]


async def read_plate_with_byonoy(reader: ByonoyAbsorbance96 = None,
                                  wavelength: int = 600,
                                  simulating=False, plate_sim=None, delta_hours=None):
    if simulating and plate_sim is not None:
        return plate_sim.read_ods(delta_hours)

    if simulating:
        return [1.0] * 96

    result = await reader.read_absorbance(wavelength=wavelength)
    # Flatten 8x12 matrix to 96-element list (column-major to match well indexing)
    absorbance_values = [result.data[row][col] for col in range(12) for row in range(8)]
    # Reverse for 180° rotation (A1 becomes H12, etc.)
    absorbance_values = absorbance_values[::-1]
    od_values = absorbances_to_od(absorbance_values)
    return od_values


class TurbController:
    def __init__(self, id, setpoint: float = 0.8, max_dilution: float = 200.0, reset = False):
        self.id = id
        self.setpoint = setpoint
        self.max_dilution = max_dilution
        if reset:
            self.history = []
        else:
            self.history = self.load_history()
    
    def load_history(self):
        # Load history from json file named by self.id
        path = f"local/{self.id}.json"
        if os.path.exists(path):
            with open(path, "r") as f:
                return json.load(f)
        return []

    def save_history(self):
        # Save self.history as json file named by self.id

        # Ensure local directory exists
        os.makedirs("local", exist_ok=True)
        with open(f"local/{self.id}.json", "w") as f:
            json.dump(self.history, f)
    
    EMA_ALPHA = 0.15  # weight on instantaneous estimate; 1 - alpha on prior

    def infer_k(self, od: float, current_time: datetime.datetime) -> float:
        if len(self.history) < 2:
            return 0.8  # Default growth rate estimate
        last_od = self.history[-1]["od"]
        last_transfer_vol = self.history[-1]["transfer_vol"]
        last_time = datetime.datetime.fromisoformat(self.history[-1]["timestamp"])
        delta_time = (current_time - last_time).total_seconds()
        if last_od <= 0 or od <= 0:
            return self.history[-1]["k"]
        # Account for the dilution that occurred after the last OD reading
        post_dilution_od = last_od * self.WELL_VOLUME / (self.WELL_VOLUME + last_transfer_vol)
        if post_dilution_od <= 0:
            return self.history[-1]["k"]
        k_instant = (math.log(od) - math.log(post_dilution_od)) / (delta_time / 3600)
        prior_k = self.history[-1]["k"]
        return (1 - self.EMA_ALPHA) * prior_k + self.EMA_ALPHA * k_instant

    WELL_VOLUME = 150.0

    def step(self, od: float, current_time=None) -> dict:
        if current_time is None:
            current_time = datetime.datetime.now()
        k_estimate = self.infer_k(od, current_time)
        next_delta_time = 25 * 60
        transfer_vol_frac = od*np.exp(next_delta_time/3600*k_estimate) / self.setpoint
        transfer_vol = min(max(0.0, (transfer_vol_frac - 1.0) * self.WELL_VOLUME), self.max_dilution)

        self.history.append({"od": od,
                             "transfer_vol": transfer_vol,
                             "k": k_estimate,
                             "timestamp": current_time.isoformat()})
        self.save_history()
        return {
            "replacement_vol": transfer_vol,
            "flowrate": transfer_vol / self.WELL_VOLUME,
            "setpoint": self.setpoint,
            "k_estimate": k_estimate,
            "od_estimate": od,
            "timestamp": current_time,
        }

def well_index_to_name(i: int) -> str:
    row = i % 8
    col = i // 8
    return chr(ord('A') + row) + str(col + 1)


def find_latest_db() -> str | None:
    """Find the most recent experiment database in local/."""
    if not os.path.isdir("local"):
        return None
    db_files = sorted(
        [f for f in os.listdir("local") if f.startswith("experiment_") and f.endswith(".db")],
        reverse=True,
    )
    return os.path.join("local", db_files[0]) if db_files else None


def init_db(new: bool = True) -> sqlite3.Connection:
    os.makedirs("local", exist_ok=True)

    if not new:
        existing = find_latest_db()
        if existing:
            conn = sqlite3.connect(existing)
            print(f"Resuming experiment database: {existing}")
            return conn

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    db_path = f"local/experiment_{timestamp}.db"
    conn = sqlite3.connect(db_path)
    conn.execute("""CREATE TABLE turbidostat (
        flowrate REAL,
        setpoint REAL,
        k_estimate REAL,
        od_estimate REAL,
        replacement_vol REAL,
        plate_id TEXT,
        well TEXT,
        timestamp TEXT
    )""")
    conn.commit()
    print(f"Created experiment database: {db_path}")
    return conn


def log_plate_cycle(conn: sqlite3.Connection, plate_idx: int, step_results: list[dict]):
    rows = []
    for i, r in enumerate(step_results):
        rows.append((
            r["flowrate"],
            r["setpoint"],
            r["k_estimate"],
            r["od_estimate"],
            r["replacement_vol"],
            str(plate_idx),
            well_index_to_name(i),
            r["timestamp"].strftime("%Y-%m-%d %H:%M:%S.%f"),
        ))
    conn.executemany(
        "INSERT INTO turbidostat VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows
    )
    conn.commit()


num_plates = 3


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
    plates = [Cor_96_wellplate_360ul_Fb(f"culture_plate_{i}", with_lid=True) for i in range(2)]
    media_plates = [DeepWellPlate(f"media_plate_{i}", with_lid=True) for i in range(4)]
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
    lh.deck.assign_child_resource(waste_washer, location=Coordinate(x=22, y=0, z=45))
    lh.deck.assign_child_resource(bleach_washer, location=Coordinate(x=60, y=0, z=45))
    
    for i, water_washer in enumerate(water_washers):
        # Logic: Alternating X between 60 and 25, stepping Y every 2 washers
        lh.deck.assign_child_resource(water_washer, location=Coordinate(x=60 - 38*(i%2), y=122 + (i//2)*123, z=45))

    # 6. Assign Reader
    lh.deck.assign_child_resource(byonoy, location=Coordinate(x=400, y=-47, z=8.5))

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
                       dilution_volumes: List[float], washer_pumps, bleach_washer, water_washers: List[CustomWasher] = None):
    
    if all(v == 0.0 for v in dilution_volumes):
        print(f"No dilution needed for plate index {plate_idx} in cycle {cycle_idx}. Skipping.")
        return
    
    plate = plates[plate_idx]
    media_plate_idx = (cycle_idx)%len(media_plates)
    media_plate = media_plates[media_plate_idx]
    tip_rack = tip_racks[plate_idx]
    lid_park = plate_holders[(plate_idx+1)%2]  # Alternate lid park positions
    print(f"Diluting {plate.name}")

    print(f"\n Picking up {plate.lid.name}...")
    await lh.pick_up_resource(plate.lid)
    print(f"\n Dropping {plate.lid.name} to park...")
    await lh.drop_resource(lid_park)

    print(f"\n Picking up {media_plate.lid.name} lid...")
    await lh.pick_up_resource(media_plate.lid)
    print("\n Dropping media plate lid to park...")
    await lh.drop_resource(lid_park + Coordinate(0, 0, 8))
    print("\n\n SUMMARY")
    print(lh.deck.summary())
    for column in range(12):

        column_volumes = dilution_volumes[column*8:(column+1)*8]
        tips = tip_rack[column*8:(column+1)*8]
        await lh.pick_up_tips(tips)
        print(f"Aspirating media from {media_plate.name}")
        await lh.aspirate(media_plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[1]*8)
        print("\n")

        # Dispense into target plate
        print(f"Dispensing media to {plate.name}")

        await lh.dispense(plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[2]*8)
        print("\n")


        # Aspirate equal volume from target plate to maintain volume
        print("Aspirating waste")
        await lh.aspirate(plate[column*8:(column+1)*8], vols=column_volumes, liquid_height=[3.7]*8)
        print("\n")
        print("Dispensing waste")
        total_dispense_waste_vols = [column_volume + 100 for column_volume in column_volumes]
        await lh.dispense([lh.deck.get_resource("waste_washer")]*8, vols=total_dispense_waste_vols, spread = 'tight', liquid_height=[10.5]*8)
        drain_thread = Thread(target=washer_pumps.drain_waste_and_add_bleach)
        drain_thread.start()
        print("\n")

        await wash_tips(lh, bleach_washer, water_washers)
        drain_thread.join()
        print("Dropping tips")
        await lh.drop_tips(tip_rack[column*8:(column+1)*8])

    print(f"\n Replacing media plate lid...")
    await lh.pick_up_resource(lh.deck.get_resource(f"media_plate_{media_plate_idx}_lid"))
    await lh.drop_resource(media_plate)
    

    print("\n Replacing culture plate lid...")
    await lh.pick_up_resource(lh.deck.get_resource(f"culture_plate_{plate_idx}_lid"))
    await lh.drop_resource(plate)



async def wash_tips(lh: LiquidHandler, bleach_washer, water_washers: List[CustomWasher] = None):
    print("Washing tips...")
    await lh.backend.mix([bleach_washer]*8, volume = 275, cycles=1, spread = 'tight', offset=Coordinate(0,31,0))
    print("\n")
    for water_washer in water_washers[:-2]:
        await lh.backend.mix([water_washer]*8, volume = 325, cycles=1, spread = 'tight', offset=Coordinate(0,31,0))
    await lh.dispense([water_washers[-1]]*8, vols=[100]*8, spread='tight', liquid_height=[10.5]*8)
    


async def turbidostat(simulating=False, new=True, n_cycles=50, cycle_interval_hours=25/60):
    lh, res = await setup_deck(simulating=simulating)

    plates = res["plates"]
    media_plates = res["media_plates"]
    tip_racks = res["tip_racks"]
    byonoy = res["byonoy"]
    bleach_washer = res["bleach_washer"]
    water_washers = res["water_washers"]
    plate_holders = res["plate_holders"]

    # Initialize turbidostat controllers (resume from JSON history unless --new)
    plate_turbidostat_controllers = [
        [TurbController(id=f"{i+j*96}", reset=new) for i in range(96)]
        for j in range(num_plates)
    ]

    # Initialize plate reader
    reader = None
    if not simulating:
        reader = ByonoyAbsorbance96()
        await reader.setup()

    # Simulation-only state
    plate_sims = None
    sim_time = datetime.datetime.now()
    if simulating:
        from simulation_model import PlateSimulator
        plate_sims = [PlateSimulator() for _ in range(num_plates)]

    last_plate = None
    dilution_volumes = [0.0 for _ in range(96)]
    db = init_db(new=new)

    print("Starting Turbidostat Loop...")

    with FestoWasher(port='COM3', unit=2, simulating=simulating) as washer_pumps:
        cycle_idx = 0
        while (cycle_idx < n_cycles) if simulating else True:
            print("\n\n\n\n NEW CYCLE INDEX STARTING")
            start_time = time.time()
            sim_time += datetime.timedelta(hours=cycle_interval_hours)

            for plate_idx in range(len(plates)):
                controllers = plate_turbidostat_controllers[(plate_idx+1)%2]
                reader_plate = plates[(plate_idx+1)%2]

                print(f"Reading {reader_plate.name}")
                await prepare_byonoy_read(lh, byonoy, reader_plate)

                dilute_task = asyncio.create_task(dilute_plate(lh,
                                                            plates,
                                                            media_plates,
                                                            tip_racks,
                                                            plate_idx,
                                                            cycle_idx,
                                                            plate_holders,
                                                            dilution_volumes,
                                                            washer_pumps,
                                                            bleach_washer,
                                                            water_washers,
                                                            ))

                plate_in_reader = True
                for reinit_attempt in range(10):
                    try:
                        od_values = await read_plate_with_byonoy(
                            reader=reader,
                            simulating=simulating,
                            plate_sim=plate_sims[(plate_idx+1)%2] if plate_sims else None,
                            delta_hours=cycle_interval_hours,
                        )
                        break
                    except ByonoyInitRequiredError:
                        if reinit_attempt == 9:
                            raise
                        print(f"Byonoy init required (attempt {reinit_attempt+1}/10) — reinitializing...")
                        plate_holder_idx = ((plate_idx+1)%2)*4
                        try:
                            await reinitialize_byonoy(lh, byonoy, reader, reader_plate, plate_holder_idx, plate_in_reader=plate_in_reader)
                            plate_in_reader = True
                        except ByonoyInitRequiredError:
                            plate_in_reader = False
                            print(f"Reinit attempt {reinit_attempt+1} failed, retrying...")
                            continue

                step_results = [controllers[i].step(od_values[i], sim_time) for i in range(96)]
                dilution_volumes = [r["replacement_vol"] for r in step_results]
                #dilution_volumes = [200]*96 # Comment out when finished with dry run tests
                log_plate_cycle(db, (plate_idx+1)%2, step_results)

                print(f"\n  {'Col':<4} {'ODs (A-H)':<72} {'Vols µL (A-H)'}")
                print(f"  {'-'*120}")
                for col in range(12):
                    col_ods  = [round(od_values[col*8 + row], 3) for row in range(8)]
                    col_vols = [round(dilution_volumes[col*8 + row], 1) for row in range(8)]
                    print(f"  {col+1:<4} {str(col_ods):<72} {col_vols}")

                await asyncio.gather(dilute_task)
                plate_holder_idx = ((plate_idx+1)%2)*4
                await cleanup_byonoy_read(lh, byonoy, reader_plate, plate_holder_idx)

                if plate_sims:
                    plate_sims[plate_idx].apply_dilutions(dilution_volumes)

                minimum_cycle_time = 10*60
                time_to_wait = start_time + minimum_cycle_time - time.time()
                if time_to_wait > 0:
                    print(f"Cycle complete. Waiting {time_to_wait:.0f}s to reach minimum cycle time...")
                    await asyncio.sleep(time_to_wait)

                cycle_idx += 1

    if reader is not None:
        await reader.stop()
    db.close()
    print("Turbidostat complete.")

if __name__ == "__main__":
    simulating = "--simulating" in sys.argv
    new = "--new" in sys.argv
    asyncio.run(turbidostat(simulating=simulating, new=new))