"""
Festo PLR Deck layout, resource holders, and tip definitions.
"""

from pylabrobot.resources import (
    Deck, Coordinate, Resource, TipRack, TipSpot, Tip, create_ordered_items_2d
)



class PlateHolder(Resource):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            size_x=128,
            size_y=96,
            size_z=14,
        )


class TipRackHolder(Resource):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            size_x=128,
            size_y=96,
            size_z=40,
        )




class FestoDeck(Deck):
    """A deck layout for Festo liquid handlers."""

    def __init__(self):
        super().__init__(size_x=400, size_y=400, size_z=150)

        self.plate_holder_positions = [
            Coordinate(x=97, y=-64.65, z=89),
            Coordinate(x=97, y=61.35, z=89),
            Coordinate(x=246, y=-64.65, z=89),
            Coordinate(x=246, y=54.35, z=89),
            Coordinate(x=395, y=175.35, z=89),
        ]

        self.tip_holder_positions = [
            Coordinate(x=95, y=179.65, z=137),
        ]

        self.plate_holders = []
        for idx, pos in enumerate(self.plate_holder_positions):
            plate_holder = PlateHolder(name=f"Plate_Holder_{idx}")
            self.plate_holders.append(plate_holder)
            self.assign_child_resource(plate_holder, location=pos)

        self.tip_rack_holders = []
        for idx, pos in enumerate(self.tip_holder_positions):
            tip_rack_holder = TipRackHolder(name=f"Tip_Rack_Holder_{idx}")
            self.tip_rack_holders.append(tip_rack_holder)
            self.assign_child_resource(tip_rack_holder, location=pos)

    def assign_resource_to_holder(self, resource, holder_index: int):
        """Assign a resource to a specific plate holder by index."""
        if holder_index < 0 or holder_index >= len(self.plate_holder_positions):
            raise IndexError("Holder index out of range")
        position = self.plate_holder_positions[holder_index]
        self.assign_child_resource(resource, position)