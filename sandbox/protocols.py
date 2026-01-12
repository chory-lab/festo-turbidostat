"""
Executable protocols and demos for Festo PLR.
"""

import asyncio
from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.resources import Cor_96_wellplate_360ul_Fb
from pylabrobot.powder_dispensing import PowderDispenser
from pylabrobot.liquid_handling.backends.festo.festo_backend import FestoLiquidHandler
from pylabrobot.resources.coordinate import Coordinate
from pylabrobot.resources.festo.festo_deck import FestoDeck
from pylabrobot.resources.festo.festo_tips import Festo1000uLTipRack
from pylabrobot.resources.byonoy import ByonoyResource
from pylabrobot.resources.plate import Plate
from pylabrobot.resources import Brand_96_wellplate_2200ul_Vb as DeepWellPlate


async def interactive_jog_demo():
    """Launch interactive jog mode for manual robot control."""
    lh = LiquidHandler(backend=FestoLiquidHandler(simulating=False), deck=FestoDeck())
    await lh.setup()
    lh.backend.jog()


async def read_plate_with_byonoy(lh: LiquidHandler, byonoy: ByonoyResource, plate: Plate):
    
    byonoy_lid = byonoy.get_resource("byonoy_lid")

    print("\n")
    print("Picking up Byonoy lid from reader...")

    byonoy_lid_pickup_height = 27  # mm above the lid base
    byonoy_lid = byonoy.get_resource("byonoy_lid")
    byonoy_lid_position = Coordinate(x=538, y=-45, z=0)

    # We may want to rationalize the Byonoy resource representation to make this cleaner, but
    # there isn't a good PLR approach for this just yet.
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    await lh.pick_up_resource(plate)
    await lh.drop_resource(plate, offset=Coordinate(18, 5.5, 33))
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, byonoy_lid_pickup_height))
    await lh.drop_resource(byonoy, offset=Coordinate(0, 0, byonoy._size_z+byonoy_lid_pickup_height))

    # Read plate here...

    # Take lid off, put plate back in holder
    await lh.pick_up_resource(byonoy_lid, offset=Coordinate(0, 0, 27))
    await lh.drop_resource(byonoy_lid_position, offset=Coordinate(0, 0, 27))
    await lh.pick_up_resource(plate)
    await lh.drop_resource(lh.deck.plate_holder_positions[0])

    

async def simple_transfer_demo(plate_movement_test=True, liquid_handling_test=True, byonoy_test=True, lid_test=False):

    lh = LiquidHandler(backend=FestoLiquidHandler(simulating=True), deck=FestoDeck())
    await lh.setup()
    await lh.backend.home()

    plates = [Cor_96_wellplate_360ul_Fb(f"test_plate_{i}", with_lid=False) for i in range(5)]
    tip_racks = [Festo1000uLTipRack(f"tip_rack_{i}") for i in range(2)]

    for tip_rack in tip_racks:
        lh.deck.assign_child_resource(tip_rack, location=lh.deck.tip_holder_positions[tip_racks.index(tip_rack)])

    for i in range(5):
        lh.deck.assign_child_resource(plates[i], location=lh.deck.plate_holder_positions[i])

    byonoy = ByonoyResource("byonoy")
    lh.deck.assign_child_resource(byonoy, location=Coordinate(x=381, y=-45, z=13))
    byonoy_lid = byonoy.get_resource("byonoy_lid")

    if lid_test:
        print("\n")
        print("Picking up lid from plate 0...")
        await lh.pick_up_resource(plates[0].lid)
        await lh.drop_resource(plates[1])
    
    if plate_movement_test:
        for i in range(5):
            await lh.pick_up_resource(plates[i])
            await lh.drop_resource(lh.deck.plate_holder_positions[i])
    
    if liquid_handling_test:
        tips = tip_racks[0][0:8]
        await lh.pick_up_tips(tips)
        print("\n")
        for i in range(1):
            wells = plates[i]["A1:H1"]
            await lh.aspirate(wells, vols=[100, 100, 100, 100, 100, 100, 100, 100])
            wells = plates[i]["A2:H2"]
            await lh.dispense(wells, vols=[100, 100, 100, 100, 100, 100, 100, 100])
            print("\n")
    
    if byonoy_test:
        print("\n")
        print("Reading plate 0 with Byonoy reader...")
        await read_plate_with_byonoy(lh, byonoy, plates[0])



    print("TEST END\n\n")


'''
+----------------+  +----------------+  +----------------+
|                |  |                |  |                |
|    tips_0      |  |                |                   |
|                |  |                |  |                |
+----------------+  +----------------+  +----------------+

+----------------+  +----------------+  +----------------+
|                |  |                |  |                |
|    tips_1      |  |                |  |                |
|                |  |                |  |                |
+----------------+  +----------------+  +----------------+

+----------------+  +----------------+  +----------------+
|                |  |                |  |                |
|    plate_1     |  |    plate_3     |  |    plate_5     |
|                |  |                |  |                |
+----------------+  +----------------+  +----------------+

+----------------+  +----------------+  +----------------+
|                |  |                |  |                |
|    plate_0     |  |    plate_2     |  |    plate_4     |
|                |  |                |  |                |
+----------------+  +----------------+  +----------------+
'''

if __name__ == "__main__":
    asyncio.run(interactive_jog_demo())


'''
tips 2 column 1

[Step:0.25mm][Z:ZP] Machine: X= 105.39 Y= 130.38 ZP=  81.00 ZG=   0.00 | World(Pipe): x= 105.4 y= 269.6 z= 159.0

plate 1 column 1
[Step: 1mm][Z:ZP] Machine: X= 105.21 Y= 250.23 ZP=  52.00 ZG=   0.00 | World(Pipe): x= 105.2 y= 149.8 z= 188.0

plate 2 column 1
[Step: 1mm][Z:ZP] Machine: X= 105.21 Y= 371.43 ZP=  52.00 ZG=   0.00 | World(Pipe): x= 105.2 y=  28.6 z= 188.0

plate 3 column 1
[Step: 1mm][Z:ZP] Machine: X= 253.71 Y= 250.44 ZP=  52.00 ZG=   0.00 | World(Pipe): x= 253.7 y= 149.6 z= 188.0
->closer: [Step: 1mm][Z:ZP] Machine: X= 255.39 Y= 251.97 ZP=  50.00 ZG=   0.00 | World(Pipe): x= 255.4 y= 148.0 z= 190.0

plate 3 gripper
[Step: 1mm][Z:ZG] Machine: X= 167.16 Y= 250.44 ZP=  -1.00 ZG=  67.00 | World(Grip): x= 313.2 y= 115.8 z= 100.0

plate 4 column 1
[Step: 1mm][Z:ZP] Machine: X= 404.61 Y= 251.97 ZP=  50.00 ZG=   0.00 | World(Pipe): x= 404.6 y= 148.0 z= 190.0

Well A1 to center-sides for gripper pickup:
X:49.7
Y: -41.89
Z:-5


Byonoy lid pickup position:
[Step: 1mm][Z:ZG] Machine: X= 315.54 Y= 369.54 ZP=   0.00 ZG=  51.00 | World(Grip): x= 457.0 y=   2.7 z= 111.0

Byonoy lid put-down position:
[Step: 1mm][Z:ZG] Machine: X= 472.74 Y= 369.51 ZP=   0.00 ZG=  97.00 | World(Grip): x= 614.2 y=   2.7 z=  65.0

Plate pickup position
[Step: 5mm][Z:ZG] Machine: X= 169.38 Y= 369.51 ZP=   0.00 ZG=  67.00 | World(Grip): x= 310[Step: 5mm][Z:ZG] Machine: X= 169.38 Y= 369.54 ZP=   0.00 ZG=  67.00 | World(Grip): x= 310.9 y=   2.7 z=  95.0

Plate putdown position
[Step: 1mm][Z:ZG] Machine: X= 322.89 Y= 369.57 ZP=   0.00 ZG=  93.00 | World(Grip): x= 464.4 y=   2.7 z=  69.0
'''