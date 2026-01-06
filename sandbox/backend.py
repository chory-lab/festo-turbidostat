"""
Festo PLR LiquidHandler backend implementation.
"""

import sys
from time import sleep
from typing import List
from collections import deque
from enum import IntEnum

from pylabrobot.resources import Coordinate, Resource
from pylabrobot.liquid_handling import LiquidHandlerBackend
from pylabrobot.liquid_handling.standard import ResourcePickup, ResourceDrop, Pickup

from application_services.client.gripper_client import GripperClient
from application_services.client.gantry_client import GantryClient
from application_services.client.pipettor_client import PipettorClient

from deck import PipettorTool, GripperTool, FestoTool, TIP_LENGTH


class GripperState(IntEnum):
    OPEN = 0
    CLOSED = 1


CURRENT_STATE = {
    "position": {"X": 0, "Y": 0, "ZG": 0, "ZP": 0},
    "gripper": GripperState.OPEN,
}

SPEEDY = 50.0


# ============================================================================
# Simulated Clients
# ============================================================================

class SimulatedGantryClient:
    def __init__(self, host, port, axes):
        self.host = host
        self.port = port
        self.axes = axes
        self.position = {axis: 0.0 for axis in axes}

    def move_to(self, movements):
        for movement in movements:
            for axis, params in movement.items():
                if params.get("position_type") == "relative":
                    self.position[axis] += params["position"]
                else:
                    self.position[axis] = params["position"]
        print(f"[SIM] Position: X={self.position.get('X', 0):.2f}  Y={self.position.get('Y', 0):.2f}  "
              f"ZP={self.position.get('ZP', 0):.2f}  ZG={self.position.get('ZG', 0):.2f}")
        return {"status": "success", "position": self.position.copy()}

    def home(self):
        for axis in self.position:
            self.position[axis] = 0.0
        print(f"[SIM] Homed - Position: X=0.00  Y=0.00  ZP=0.00  ZG=0.00")
        return {"status": "success", "position": self.position.copy()}

    def get_location(self):
        class MockCoordinate:
            def __init__(self, position):
                self.position = position

        class MockResponse:
            def __init__(self, positions):
                self.coordinates = [
                    MockCoordinate(positions.get("ZP", 0.0)),
                    MockCoordinate(positions.get("ZG", 0.0)),
                    MockCoordinate(positions.get("X", 0.0)),
                    MockCoordinate(positions.get("Y", 0.0)),
                ]

        return MockResponse(self.position)


class SimulatedGripperClient:
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.state = GripperState.OPEN

    def grip(self):
        self.state = GripperState.CLOSED
        return {"status": "success", "state": self.state}

    def release(self):
        self.state = GripperState.OPEN
        return {"status": "success", "state": self.state}


class SimulatedPipettorClient:
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.tips_attached = False

    def aspirate(self, volumes):
        return {"status": "success", "volumes_aspirated": volumes}

    def dispense(self, volumes):
        return {"status": "success", "volumes_dispensed": volumes}

    def pickup_tips(self, count):
        self.tips_attached = True
        return {"status": "success", "tips_attached": self.tips_attached}

    def eject_tips(self):
        self.tips_attached = False
        return {"status": "success", "tips_attached": self.tips_attached}


# ============================================================================
# Backend Implementation
# ============================================================================

class FestoLiquidHandler(LiquidHandlerBackend):

    JOG_STEP_SIZES = [1, 5, 10, 25, 50]

    DEFAULT_AXES_CONFIG = {
        "X": {"ip": "192.168.0.100", "unique_id": None},
        "Y": {"ip": "192.168.0.101", "unique_id": None},
        "ZG": {"ip": "192.168.0.102", "unique_id": None},
        "ZP": {"ip": "192.168.0.103", "unique_id": None},
    }

    def __init__(self, axes=None, simulating: bool = False):
        self.axes = axes or self.DEFAULT_AXES_CONFIG
        self.host = "localhost"
        self.port = "50051"
        self.simulating = simulating
        self.rapid_velocity = SPEEDY

        if self.simulating:
            self.gantry = SimulatedGantryClient(self.host, self.port, self.axes)
            self.gripper = SimulatedGripperClient(self.host, self.port)
            self.pipettor = SimulatedPipettorClient(self.host, self.port)
        else:
            self.gantry = GantryClient(self.host, self.port, self.axes)
            self.gripper = GripperClient(self.host, self.port)
            self.pipettor = PipettorClient(self.host, self.port)

        self.current_state = CURRENT_STATE
        self.machine_position = {axis: 0.0 for axis in self.axes.keys()}
        self._jog_step_index = 2
        self._jog_z_axis = "ZP"

    @property
    def num_channels(self) -> int:
        return 8

    def return_vol_dict(self, volume: float):
        return {i: volume for i in range(8)}

    async def home(self):
        self.gantry.home()

    def get_gantry_position(self):
        return self.gantry.get_location()

    # ========== Validation ==========

    def validate_tip_alignment(self, ops: List[Pickup], use_channels: List[int], 
                                y_spacing: float = 9.0, tol: float = 0.1):
        xs = [op.resource.get_absolute_location().x + op.offset.x for op in ops]
        ys = [op.resource.get_absolute_location().y + op.offset.y for op in ops]

        if len(set(round(x, 3) for x in xs)) != 1:
            raise ValueError("Tip spots not aligned in X")

        ys_sorted = sorted(ys)
        deltas = [round(ys_sorted[i + 1] - ys_sorted[i], 3) for i in range(len(ys_sorted) - 1)]
        if any(abs(d - y_spacing) > tol for d in deltas):
            raise ValueError(f"Tip spots not evenly spaced {y_spacing} mm apart in Y")

    def validate_liquid_op_alignment(self, ops: List, use_channels: List[int], 
                                      y_spacing: float = 9.0, tol: float = 0.5):
        xs = [op.resource.get_absolute_location().x + op.offset.x for op in ops]
        ys = [op.resource.get_absolute_location().y + op.offset.y for op in ops]

        if len(set(round(x, 3) for x in xs)) != 1:
            raise ValueError("Wells not aligned in X")

        if len(ys) > 1:
            ys_sorted = sorted(ys)
            deltas = [round(ys_sorted[i + 1] - ys_sorted[i], 3) for i in range(len(ys_sorted) - 1)]
            if any(abs(d - y_spacing) > tol for d in deltas):
                raise ValueError(f"Wells not evenly spaced {y_spacing} mm apart in Y")

    # ========== Liquid Handling Operations ==========

    async def pick_up_tips(self, ops: List[Pickup], use_channels: List[int], **kwargs):
        self.validate_tip_alignment(ops, use_channels, y_spacing=9.0, tol=0.5)

        reference_op = ops[0]
        tip_spot = reference_op.resource
        coordinate = tip_spot.get_absolute_location() + reference_op.offset

        for op in ops:
            print(op.resource.get_absolute_location())

        print(f"Picking up tips at {coordinate}")
        self.move_pipettor_to_coordinate(coordinate)
        self.pipettor.pickup_tips(1)
        self._retract_z("ZP")

    def drop_tips(self, coordinate: Coordinate):
        self.move_pipettor_to_coordinate(coordinate)
        self.pipettor.eject_tips()
        self._retract_z("ZP")

    async def aspirate(self, ops: List, use_channels: List[int], **kwargs):
        self.validate_liquid_op_alignment(ops, use_channels, y_spacing=9.0, tol=0.5)

        reference_op = ops[0]
        well = reference_op.resource
        coordinate = well.get_absolute_location() + reference_op.offset + Coordinate(0, 0, TIP_LENGTH)

        volumes = {use_channels[i]: op.volume for i, op in enumerate(ops)}

        print(f"Aspirating at {coordinate} with volumes: {volumes}")
        self.move_pipettor_to_coordinate(coordinate)
        self._retract_z("ZP")

    async def dispense(self, ops: List, use_channels: List[int], **kwargs):
        self.validate_liquid_op_alignment(ops, use_channels, y_spacing=9.0, tol=0.5)

        reference_op = ops[0]
        well = reference_op.resource
        coordinate = well.get_absolute_location() + reference_op.offset + Coordinate(0, 0, TIP_LENGTH)

        volumes = {use_channels[i]: op.volume for i, op in enumerate(ops)}

        print(f"Dispensing at {coordinate} with volumes: {volumes}")
        self.move_pipettor_to_coordinate(coordinate)
        self._retract_z("ZP")

    # ========== Movement Helpers ==========

    def _parse_movements(self, coordinates, move_type: str = "absolute"):
        movements = deque()
        for axis in self.axes:
            if axis in coordinates:
                movements.append(self._coordinate_to_movement(axis, coordinates[axis], move_type))
        return movements

    def _coordinate_to_movement(self, coordinate, value, move_type: str = "absolute"):
        return {
            coordinate: {
                "position": value,
                "velocity": self.rapid_velocity,
                "position_type": move_type,
            }
        }

    def _retract_z(self, axis_label, amount: float = 0.0, position_type: str = "absolute"):
        retract_z = deque()
        retract_z.append({
            axis_label: {
                "position": amount,
                "velocity": 50.0,
                "position_type": position_type,
            }
        })
        self.gantry.move_to(retract_z)

    def _update_state(self, response):
        pass

    def _print_position(self):
        try:
            response = self.gantry.get_location()
            coords = [c.position for c in response.coordinates]
            print(f"[POS] X={coords[2]:.2f}  Y={coords[3]:.2f}  ZP={coords[0]:.2f}  ZG={coords[1]:.2f}")
        except Exception as e:
            print(f"[POS] Error getting position: {e}")

    def move_pipettor_to_coordinate(self, coordinate: Coordinate):
        machine_coords = self.convert_world_coords_to_machine_coords(coordinate, PipettorTool)
        movements = self._parse_movements(machine_coords)

        self._retract_z("ZP")
        self._retract_z("ZG")

        response = self.gantry.move_to(movements)
        self._print_position()
        self._update_state(response)

    def move_gripper_to_coordinate(self, coordinate: Coordinate):
        machine_coords = self.convert_world_coords_to_machine_coords(coordinate, GripperTool)
        movements = self._parse_movements(machine_coords)

        response = self.gantry.move_to(movements)
        self._print_position()
        self._update_state(response)

    # ========== Coordinate Transforms ==========

    def convert_world_coords_to_machine_coords(self, coordinate: Coordinate, tool: FestoTool) -> dict:
        x = coordinate.x - tool.offsets.x
        y = coordinate.y - tool.offsets.y
        z = coordinate.z - tool.offsets.z

        return {
            "X": x,
            "Y": -y + 400,
            tool.axis: -z + 240
        }

    def convert_machine_coords_to_world_coords(self, machine_coords: dict, tool: FestoTool) -> Coordinate:
        world_x = machine_coords.get("X", 0) + tool.offsets.x
        world_y = 400 - machine_coords.get("Y", 0) + tool.offsets.y
        world_z = 240 - machine_coords.get(tool.axis, 0) + tool.offsets.z
        return Coordinate(x=world_x, y=world_y, z=world_z)

    # ========== Column-based Operations ==========

    def column_idx_to_pipettor_target(self, resource, column: int) -> Coordinate:
        return resource[column * resource.num_items_y][0].location

    def aspirate_from_column(self, resource: Resource, column: int, volumes: float):
        coordinate = self.column_idx_to_pipettor_target(resource, column)
        self.aspirate(coordinate, volumes)

    def dispense_to_column(self, resource: Resource, column: int, volumes: float):
        coordinate = self.column_idx_to_pipettor_target(resource, column)
        self.dispense(coordinate, volumes)

    # ========== Gripper Operations ==========

    async def pick_up_resource(self, pickup: ResourcePickup):
        location = pickup.resource.location + pickup.resource.get_anchor(x="c", y="c", z="c")
        location_offset = Coordinate(0, 0, 0)
        location += location_offset
        self.gripper.release()
        self.move_gripper_to_coordinate(location)
        self.grip()
        self.move_gripper_to_coordinate(location + Coordinate(0, 0, 50))

    async def _move_resource(self, target_coordinate: Coordinate):
        self.move_gripper_to_coordinate(target_coordinate)
        self.release()

    async def drop_resource(self, drop: ResourceDrop):
        await self._move_resource(
            target_coordinate=drop.destination + drop.resource.get_anchor(x="c", y="c", z="c")
        )
        self.release()

    def grip(self):
        self.gripper.grip()
        sleep(0.050)

    def release(self):
        self.gripper.release()
        sleep(0.050)

    # ========== Jog Mode ==========

    def _init_jog_state(self):
        if not hasattr(self, '_jog_step_index'):
            self._jog_step_index = 2
        if not hasattr(self, '_jog_z_axis'):
            self._jog_z_axis = "ZP"

    @property
    def jog_step_size(self) -> float:
        self._init_jog_state()
        return self.JOG_STEP_SIZES[self._jog_step_index]

    def _jog_move(self, axis: str, direction: int):
        step = self.jog_step_size * direction

        if axis in ("Y", "ZP", "ZG"):
            step = -step

        movement = deque([{
            axis: {
                "position": step,
                "velocity": self.rapid_velocity,
                "position_type": "relative",
            }
        }])

        response = self.gantry.move_to(movement)
        self.machine_position[axis] += step
        self._update_state(response)
        return response

    def jog(self):
        """Enter interactive jog mode. Blocks until user presses ESC or 'q'."""
        import os

        self._init_jog_state()
        is_windows = os.name == 'nt'

        if is_windows:
            import msvcrt

            def get_key():
                key = msvcrt.getch()
                if key == b'\xe0' or key == b'\x00':
                    key2 = msvcrt.getch()
                    key_map = {b'K': 'LEFT', b'M': 'RIGHT', b'H': 'UP', b'P': 'DOWN',
                               b'I': 'PGUP', b'Q': 'PGDN'}
                    return key_map.get(key2)
                elif key == b'\x1b':
                    return 'ESC'
                elif key == b'\t':
                    return '\t'
                else:
                    try:
                        return key.decode('utf-8')
                    except:
                        return None

            def clear_line():
                print(f"\r{' '*70}\r", end='', flush=True)
        else:
            import tty
            import termios

            def get_key():
                fd = sys.stdin.fileno()
                old_settings = termios.tcgetattr(fd)
                try:
                    tty.setraw(fd)
                    ch = sys.stdin.read(1)
                    if ch == '\x1b':
                        ch2 = sys.stdin.read(1)
                        if ch2 == '[':
                            ch3 = sys.stdin.read(1)
                            key_map = {'D': 'LEFT', 'C': 'RIGHT', 'A': 'UP', 'B': 'DOWN'}
                            if ch3 in key_map:
                                return key_map[ch3]
                            elif ch3 == '5':
                                sys.stdin.read(1)
                                return 'PGUP'
                            elif ch3 == '6':
                                sys.stdin.read(1)
                                return 'PGDN'
                        return 'ESC'
                    return ch
                finally:
                    termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

            def clear_line():
                print(f"\r\033[K", end='', flush=True)

        def print_status():
            clear_line()
            try:
                response = self.gantry.get_location()
                coords = [c.position for c in response.coordinates]
                machine_coords = {"X": coords[2], "Y": coords[3], "ZP": coords[0], "ZG": coords[1]}

                tool = PipettorTool if self._jog_z_axis == "ZP" else GripperTool
                world = self.convert_machine_coords_to_world_coords(machine_coords, tool)

                print(f"[Step:{self.jog_step_size:2}mm][Z:{self._jog_z_axis}] "
                      f"Machine: X={coords[2]:7.2f} Y={coords[3]:7.2f} ZP={coords[0]:7.2f} ZG={coords[1]:7.2f} | "
                      f"World({tool.__name__[:4]}): x={world.x:6.1f} y={world.y:6.1f} z={world.z:6.1f}",
                      end='', flush=True)
            except Exception as e:
                print(f"[Step: {self.jog_step_size:2}mm] [Z: {self._jog_z_axis}] Position error: {e}",
                      end='', flush=True)

        print("\n" + "=" * 60)
        print("JOG MODE - Use arrow keys to move, ESC or 'q' to exit")
        print("  Arrows: X/Y | PgUp/PgDn: Z | +/-: step | Tab: toggle ZP/ZG")
        print("  g: grip | r: release | h: home | p: get position")
        print("  t: pickup tips | e: eject tips")
        print("=" * 60)
        print_status()

        while True:
            key = get_key()

            if key is None:
                continue
            elif key in ('q', 'Q', 'ESC'):
                print("\n\nExiting jog mode.")
                break
            elif key == 'LEFT':
                self._jog_move("X", -1)
            elif key == 'RIGHT':
                self._jog_move("X", 1)
            elif key == 'UP':
                self._jog_move("Y", 1)
            elif key == 'DOWN':
                self._jog_move("Y", -1)
            elif key == 'PGUP':
                self._jog_move(self._jog_z_axis, 1)
            elif key == 'PGDN':
                self._jog_move(self._jog_z_axis, -1)
            elif key in ('+', '='):
                if self._jog_step_index < len(self.JOG_STEP_SIZES) - 1:
                    self._jog_step_index += 1
            elif key == '-':
                if self._jog_step_index > 0:
                    self._jog_step_index -= 1
            elif key == '\t':
                self._jog_z_axis = "ZG" if self._jog_z_axis == "ZP" else "ZP"
            elif key in ('g', 'G'):
                self.grip()
            elif key in ('r', 'R'):
                self.release()
            elif key in ('t', 'T'):
                self.pipettor.pickup_tips(8)
                print("\n[TIPS PICKED UP]", end='', flush=True)
            elif key in ('e', 'E'):
                self.pipettor.eject_tips()
                print("\n[TIPS EJECTED]", end='', flush=True)
            elif key in ('h', 'H'):
                self.gantry.home()
                for axis in self.machine_position:
                    self.machine_position[axis] = 0.0
                print("\n[HOMED]", end='', flush=True)
            elif key in ('p', 'P'):
                try:
                    response = self.gantry.get_location()
                    coords = [c.position for c in response.coordinates]
                    server_axis_order = ["ZP", "ZG", "X", "Y"]
                    pos_str = "  ".join(f"{server_axis_order[i]}={coords[i]:.3f}" for i in range(len(coords)))
                    print(f"\n[POSITION] {pos_str}")
                except Exception as e:
                    print(f"\n[POSITION ERROR] {e}")
                continue

            print_status()

    # ========== Not Implemented ==========

    def aspirate96(self, *args, **kwargs):
        raise NotImplementedError("aspirate96 is not implemented for FestoLiquidHandler")

    def dispense96(self, *args, **kwargs):
        raise NotImplementedError("dispense96 is not implemented for FestoLiquidHandler")

    def can_pick_up_tip(self, *args, **kwargs):
        return True

    def drop_tips96(self, *args, **kwargs):
        raise NotImplementedError("drop_tips96 is not implemented for FestoLiquidHandler")

    def move_picked_up_resource(self, *args, **kwargs):
        raise NotImplementedError("move_picked_up_resource is not implemented for FestoLiquidHandler")

    def pick_up_tips96(self, *args, **kwargs):
        raise NotImplementedError("pick_up_tips96 is not implemented for FestoLiquidHandler")

    def stop(self, *args, **kwargs):
        raise NotImplementedError("stop is not implemented for FestoLiquidHandler")