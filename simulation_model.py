import math

class CultureWellModel:
    
    def __init__(self, starting_od=0.01, well_volume=150, growth_rate=0.8):
        self.od = starting_od
        self.well_volume = well_volume
        self.growth_rate = growth_rate

    def measure_od(self, sim_time):
        """
        sim_time: time in hours
        Updates and returns OD after exponential growth.
        """
        self.od *= math.exp(self.growth_rate * sim_time)
        return self.od

    def dilute(self, volume):
        """
        volume: volume of culture removed and replaced with fresh medium
        Assumes total volume remains constant.
        """
        if volume < 0:
            raise ValueError("Dilution volume must be non-negative")

        fraction_remaining = self.well_volume / (self.well_volume + volume)
        self.od *= fraction_remaining
        # total well volume stays the same
        return self.od


class PlateSimulator:
    def __init__(self, n_wells=96, starting_od=0.01, well_volume=150, growth_rate=0.8):
        self.wells = [CultureWellModel(starting_od, well_volume, growth_rate) for _ in range(n_wells)]

    def read_ods(self, delta_hours):
        """Advance growth by delta_hours, return list of OD values."""
        return [w.measure_od(delta_hours) for w in self.wells]

    def apply_dilutions(self, volumes):
        """Apply dilution volumes (uL) to each well."""
        for w, v in zip(self.wells, volumes):
            if v > 0:
                w.dilute(v)
