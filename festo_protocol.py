from natsort import natsorted
import glob
import os
import json
import numpy as np
import pandas as pd
import logging
import time
from pylabrobot.resources import (
    corning_96_wellplate_360ul_flat,
    opentrons_24_tuberack_eppendorf_2ml_safelock_snapcap,
    opentrons_96_tiprack_300ul,
    nest_12_reservoir_15ml,
    nest_96_wellplate_2ml_deep,
    corning_6_wellplate_16point8ml_flat,
    Cor_96_wellplate_360ul_Fb,
    Cor_96_wellplate_360ul_Fb_Lid,
)
import seaborn
import pylabrobot

from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.liquid_handling import LiquidHandlerChatterboxBackend
from pylabrobot.liquid_handling import LiquidHandlerBackend
from pylabrobot.visualizer.visualizer import Visualizer
from pylabrobot.resources.opentrons import OTDeck

from pylabrobot.resources.opentrons.load import *
from pylabrobot.resources.opentrons.plates import *
from pylabrobot.resources.agenbio.plates import AGenBio_4_troughplate_75000_Vb

from pylabrobot.resources.resource_stack import ResourceStack
from pylabrobot.resources.plate import Lid


from pylabrobot.resources import set_tip_tracking, set_volume_tracking, set_cross_contamination_tracking
set_tip_tracking(True), set_volume_tracking(True)


# import opentrons


# For database construction & usage


async def setup_lh() -> LiquidHandler:
    '''
    Sets up the liquid handling and the visualizer.

    Setup the liquid handler. Note that current usage is for an opentrons deck configuration and a chatterbox backend, for real usages will be festo specific, once developed.

    Returns:
        LiquidHandler: the liquid handler to use for the rest of the usages.
    '''
    lh = LiquidHandler(backend=LiquidHandlerChatterboxBackend(), deck=OTDeck())

    await lh.setup()

    vis = Visualizer(resource=lh)
    await vis.setup()

    return lh


async def mix(lh, plate, cycles, volume, positions):
    '''
    Mixes a plate at up to 8 positions for a certain number of cycles, for a certain volume,
    assumes that there are already 8 tips on machine head.
    '''
    for _ in range(cycles):
        await lh.aspirate(plate[positions], vols=(volume))
        await lh.dispense(plate[positions], vols=(volume))


async def clean_tips(lh, wash):
    '''
    Assumes that the lh, has 8 dirty tips that are currently attached to the head of the machine
    will run through the cleaning process with 2x bleach washes, then as many water washes as there are water_plates


    This method also impliments a wait to allow excess liquid to drip, as well as air blowout to ensure that no liquid 
    makes its way up into the tips
    '''
    for i in range(2):
        await lh.aspirate(wash['A2']*8, vols=[200]*8)
        await lh.dispense(wash['A2']*8, vols=[200]*8)

    for i in range(3, 5):
        await lh.aspirate(wash[f'A{i}']*8, vols=[200]*8)
        await lh.dispense(wash[f'A{i}']*8, vols=[200]*8)


async def dilute_96w_plate(cycle_idx, replacement_volumes, tip_rack, plate_stack: ResourceStack, plate_lid_loc: ResourceStack, media_stack: ResourceStack, media_lid_loc: ResourceStack, lh, wash, cols_of_none):
    '''
    Removes lids of the designated culture plate and media plate, dilutes the given bacterial plate (all cols minus the cols_of_none (which empty columns). after diluting each column, clean the tips to ensure no bacterial well hopping or media contamination.)
    '''

    # remove the lid on top of the plate to the other plate,
    await lh.move_lid(lid=plate_stack.get_top_item(), to=plate_lid_loc)

    # remove the media lid to the top of the other media container
    await lh.move_lid(lid=media_stack.get_top_item(), to=media_lid_loc)

    plate = plate_stack.get_top_item()
    media = media_stack.get_top_item()

    for col_num in range(12 - cols_of_none):
        # set the indexes for the replacement volumes & plates
        array_idxs = [col_num*8 + i for i in range(8)]

        # want to get volumes first, to determine if picking up tips is needed for partially full plates
        volumes = [replacement_volumes[array_idxs[i]] for i in range(8)]

        for i in range(8):
            if volumes[i] is None:
                volumes[i] = 0

        positions = [f'{cptl_alphabet[i]}{col_num+1}' for i in range(8)]
        await lh.pick_up_tips(tip_rack[positions])

        # aspirate media from media reservoir
        await lh.aspirate(media[positions], vols=volumes)

        # dispense into the culture plate
        await lh.dispense(plate[positions], vols=volumes)

        # mix the bacterial colonies
        await mix(cycles=2, plate=plate, positions=positions, volume=volumes, lh=lh)

        await lh.aspirate(plate[positions], vols=volumes)

        # now to dispense the spent media (with bacteria) into waste
        await lh.dispense(wash['A1']*8, vols=volumes)

        # cleaning proceedure
        await clean_tips(lh=lh, wash=wash)

        # drop clean tips back into rack
        await lh.drop_tips(tip_spots=tip_rack[positions], use_channels=[i for i in range(8)])

    # add the lids back to the culture and media plates respectivly.
    await lh.move_lid(lid=media_lid_loc.get_top_item(), to=media_stack)
    await lh.move_lid(lid=plate_lid_loc.get_top_item(), to=plate_stack)


async def read_plate(lh: LiquidHandler, plate) -> list:
    # insert plate reader location as a plate on the deck,

    # placeholder variable
    plate_reader_location = -1  # TODO
    lh.move_plate(plate=plate, to=plate_reader_location)

    # call plate reader to read plate
    # plate data = await plate_reader.read_plate()

    # placeholder variable
    plate_data = [0]*96
    return plate_data


async def deck_setup(lh: LiquidHandler, fill=True) -> list:
    # Declare a tip rack object - using opentrons for right now.
    tip_rack_0 = opentrons_96_tiprack_300ul("tip_rack_0")
    tip_rack_1 = opentrons_96_tiprack_300ul("tip_rack_1")

    # Assign the tip rack to spot 1
    lh.deck.assign_child_at_slot(tip_rack_0, 7)
    lh.deck.assign_child_at_slot(tip_rack_1, 10)

    tip_racks = [tip_rack_0, tip_rack_1]

    # Declare a plate object
    culture_plate_0 = Cor_96_wellplate_360ul_Fb(
        "culture_plate_0", with_lid=False)
    culture_plate_1 = Cor_96_wellplate_360ul_Fb(
        "culture_plate_1", with_lid=False)

    culture_plates = [
        culture_plate_0,
        culture_plate_1,
    ]

    # bleach plate /w water to rinse to ensure residual bacteria in tips are cleaned
    wash = AGenBio_4_troughplate_75000_Vb('wash')
    lh.deck.assign_child_at_slot(wash, 11)

    # instantiate media plates w/ lids & add to deck
    media_plates = [
        Cor_96_wellplate_360ul_Fb(f"media_plate_{i}", with_lid=False) for i in range(6)
    ]

    # for visualization purposes, ensure filling of tubes, set properly
    # ================================

    # fill all tubes w/ various fludids
    if fill:
        for j in range(1, 13):
            for i in range(8):
                # Using the f-string allows us to iterate through
                # wells A1 -> B1 -> C1 -> ... -> H1
                # all in one line of code!

                # set arbitrary volume for culture plates
                for media_plate in media_plates:
                    media_plate[f'{cptl_alphabet[i]}{j}'][0].tracker.set_liquids([
                                                                                 ("media", 300)])
                culture_plate_1[f'{cptl_alphabet[i]}{j}'][0].tracker.set_liquids([
                                                                                 ("media", 150)])
                culture_plate_0[f'{cptl_alphabet[i]}{j}'][0].tracker.set_liquids([
                                                                                 ("media", 150)])

        wash['A1'][0].tracker.set_liquids([('waste', 0)])
        wash['A2'][0].tracker.set_liquids([('bleach', 30000)])
        wash['A3'][0].tracker.set_liquids([('water', 30000)])
        wash['A4'][0].tracker.set_liquids([('waste', 30000)])

    # ================================

    return tip_racks, wash, media_plates, culture_plates


# setup lid stacking for each of the media plates

async def setup_stacks(media_plates, culture_plates, lh: LiquidHandler, media_slots=None, culture_slots=None):
    '''
    ALSO adds lids to each container as part of the stack not an attribute of the plates themselves
    '''

    if media_slots is None:
        media_slots = [i for i in range(1, 7)]

    if culture_slots is None:
        culture_slots = [8, 9]

    media_stacks = []

    for i, media_plate in enumerate(media_plates):
        media_stacks.append(ResourceStack(name=f'media_stack_{i}', direction='z', resources=[
                            Cor_96_wellplate_360ul_Fb_Lid(name=f'media_lid_{i}'), media_plate]))
        lh.deck.assign_child_at_slot(media_stacks[i], media_slots[i])

    culture_stacks = []

    for i, culture_plate in enumerate(culture_plates):
        culture_stacks.append(ResourceStack(name=f'culture_stack_{i}', direction='z', resources=[
                              Cor_96_wellplate_360ul_Fb_Lid(name=f'culture_lid_{i}'), culture_plate]))
        lh.deck.assign_child_at_slot(culture_stacks[i], culture_slots[i])

    return media_stacks, culture_stacks


async def turb_main_loop(cycles):
    # --------------------------------
    # FLAGS/system settings
    is_simulated_plate_reader_data = True
    # TODO: make this a system argument -> flag
    std_slope = 0.252
    std_intercept = 0.089
    well_volume = 150   # µL

    # colums without any colonies (starting from left)
    cols_of_none = 0

    max_well_volume = 350

    setpoint = 0.7      # to set the OD (bacterial concentration)

    # --------------------------------

    # TODO
    # REMEMBER TO INSTANTIALIZE & CLEAR THE DB SESSION, OR IMPORT IT HERE!
    # currently done earlier in ipynb, make into method and plate here

    # --------------------------------

    # setup data sim

    # setup plate reader

    lh = setup_lh()
    idx = 0
    tip_racks, wash, media_plates, culture_plates = await deck_setup(lh=lh)
    media_stacks, culture_stacks = await setup_stacks(media_plates=media_plates, culture_plates=culture_plates, lh=lh)

    # add plates do DB

    num_plates = len(culture_plates)
    num_media_plates = len(media_plates)

    max_transfer_frac = (max_well_volume - well_volume) / max_well_volume

    # setup turbidostat controllers

    # continued turbidostat
    while idx < cycles:
        cycle_idx = idx % num_plates

        tip_rack = tip_racks[cycle_idx]
        plate_stack = culture_stacks[cycle_idx]
        plate_lid_loc = culture_stacks[(idx + 1) % num_plates]

        # TODO: configure testing to switch when media plate wells are below max_transfer_vol?
        media_stack = media_stacks[idx % num_media_plates]
        media_lid_loc = media_stacks[(idx + 1) % num_media_plates]

        # read plate data into db and turbidostat controllers

        # add calculated info into the database

        # use dummy variable as a placeholder
        replacement_fractions = [0]*96
        await dilute_96w_plate(cycle_idx, well_volume*replacement_fractions, lh=lh, media_lid_loc=media_lid_loc, plate_lid_loc=plate_lid_loc, cols_of_none=cols_of_none, tip_rack=tip_rack, plate_stack=plate_stack, media_stack=media_stack, wash=wash)

        # access pumps to refill media, empty waste, and flush bleach and water periodically.
        idx += 1
