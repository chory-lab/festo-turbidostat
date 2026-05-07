# Agent Notes — OSLHS Protocol Testing Sandbox

Orientation guide for AI agents (and new developers) working on this repo.  
**Read this before making changes.** For a detailed change log, see `CHANGELOG.md`.

---

## Repository Overview

This sandbox contains the high-level turbidostat protocol for an automated liquid-handling
system built on PyLabRobot (PLR) with a custom Festo gantry backend.  Three repos interact:

| Repo | Path | Role |
|------|------|------|
| **sandbox** (this repo) | `~/oslhs-protocol-testing/sandbox/` | Protocol scripts, test suite, simulation |
| **pylabrobot-fork** | `~/pylabrobot-fork/` | PLR library fork with Festo backend |
| **liquid-handling-application-service** | `~/liquid-handling-application-service/` | gRPC services for Festo gantry + pipettor |

The sandbox depends on both of the other repos (see `pyproject.toml`). Changes to backend
behavior belong in `pylabrobot-fork`; changes to motion control belong in
`liquid-handling-application-service`; changes to the protocol logic belong here.

---

## Project Structure

```
sandbox/
├── turbidostat.py          # Main protocol: setup_deck(), dilute_plate(), turbidostat()
├── simulation_model.py     # Synthetic biology model for offline testing
├── washer.py               # FestoWasher: pump driver for bleach/drain cycle
├── byonoy.py               # ByonoyAbsorbance96: plate reader driver
├── calibration.py          # Aspirate calibration (opening-time → volume mapping)
├── plot_simulation.py      # Plot simulation results from SQLite DB
├── pyproject.toml          # uv/hatchling project config
├── experiments/            # Auto-created per-run experiment folders with SQLite DBs
├── local/                  # Auto-created at runtime: logs, JSON history, DBs
└── tests/
    ├── __init__.py
    ├── calibration.py      # Aspirate calibration entry point
    ├── test_*.py           # Isolation test scripts (see list below)
    └── local/              # Test-run outputs
```

---

## Running the Protocol

### Simulated run (no hardware)

```bash
cd sandbox
python turbidostat.py --simulating
```

Or for a standalone simulation with SQLite output:

```bash
python tests/test_simulate_protocol.py               # 20 cycles, 2 plates
python tests/test_simulate_protocol.py --cycles 50   # custom cycle count
```

Results land in `experiments/YYYY-MM-DD_NNN/experiment.db`. Copy `plot_simulation.py` is
already placed there by the test script; run it from that folder to generate plots.

### Live run

```bash
python turbidostat.py                  # resume existing controllers
python turbidostat.py --new            # reset all TurbController histories
```

---

## Environment Setup

The project uses `uv` for dependency management.

```bash
cd sandbox
uv sync                 # installs into .venv
source .venv/bin/activate   # or .venv/Scripts/activate on Windows
```

The `pylabrobot` dependency is pulled from the GitLab fork branch `dev`.  
The `application-services` dependency is a local editable install from `../application-services/`.

---

## Test Scripts

All tests live in `tests/`. Run from within the `tests/` directory — each file has
`sys.path.insert(0, '..')` to resolve imports from the sandbox root.

```bash
cd sandbox/tests
python test_simulate_protocol.py      # safe, no hardware required
python test_eject_tips.py             # hardware: eject tips without full deck setup
python test_re_reference.py           # hardware: force home all gantry axes
```

### Full test inventory

| Script | Hardware? | What it tests |
|--------|-----------|---------------|
| `test_simulate_protocol.py` | No | Full protocol loop with synthetic OD data |
| `test_eject_tips.py` | Yes | Eject tips directly (skips deck setup) |
| `test_re_reference.py` | Yes | Force re-home all gantry axes |
| `test_full_cycle.py` | Yes | One complete dilute+read cycle, random volumes |
| `test_full_cycle_single_plate.py` | Yes | Full cycle on a single plate |
| `test_dilute_single_column.py` | Yes | Dilute one column in isolation |
| `test_prepare_byonoy_read.py` | Yes | Byonoy lid/plate staging sequence |
| `test_cleanup_byonoy_read.py` | Yes | Byonoy post-read cleanup sequence |
| `test_wash_tips.py` | Yes | Tip washing routine only |
| `test_go_to_zero.py` | Yes | Move all axes to machine-space zero |
| `test_pump_drain_bleach.py` | Yes | Festo washer drain+bleach pump |
| `test_aspirate_timing.py` | Yes | Characterize aspirate timing |
| `test_volume_sweep.py` | Yes | Sweep dispense volumes for calibration |
| `test_byonoy_read.py` | Yes | Take one manual plate reader measurement |
| `test_byonoy_connect.py` | Yes | Verify Byonoy USB connection |

---

## Protocol Syntax — Key Functions

### `setup_deck(simulating=True)`

Async. Creates the `LiquidHandler` and assigns all deck resources. Always `await` it.

```python
lh, res = await setup_deck(simulating=False)

# res keys:
plates        = res["plates"]         # List[Plate], len 2 — culture plates
media_plates  = res["media_plates"]   # List[Plate], len 4 — media source plates
tip_racks     = res["tip_racks"]      # List[Festo1000uLTipRack], len 2
byonoy        = res["byonoy"]         # ByonoyResource
bleach_washer = res["bleach_washer"]  # CustomWasher (Trough)
water_washers = res["water_washers"]  # List[CustomWasher], len 6
plate_holders = res["plate_holders"]  # List[Coordinate], len 2
```

`simulating=True` (default) uses `SimulatedGantryClient` / `SimulatedPipettorClient` — no
hardware required. Pass `simulating=False` for live hardware.

### `dilute_plate(...)`

Async. One full dilution cycle for a single plate (12 columns × 8 tips).  
Each column: aspirate media → dispense into culture plate → aspirate waste → dispense waste
→ (threaded) drain/bleach pump → wash tips → drop tips.

```python
await dilute_plate(
    lh,
    plates,
    media_plates,
    tip_racks,
    plate_idx=0,           # which culture plate (0 or 1)
    cycle_idx=0,           # determines which media plate to use (cycle_idx % 4)
    plate_holders=plate_holders,
    dilution_volumes=dilution_volumes,  # List[float], len 96, µL per well
    washer_pumps=washer_pumps,          # FestoWasher context manager
    bleach_washer=bleach_washer,
    water_washers=water_washers,
)
```

`dilution_volumes` is column-major: index `col*8 + row`, so A1=0, B1=1 ... H12=95.

### `wash_tips(lh, bleach_washer, water_washers)`

Async. Mix in bleach washer (1 cycle, 275 µL), then mix in each water washer (1 cycle,
325 µL), then final 100 µL dispense into `water_washers[-1]` to flush residual volume.

### `prepare_byonoy_read(lh, byonoy, plate)` / `cleanup_byonoy_read(...)`

Async. Move plate onto Byonoy reader (prepare) and return it to its holder (cleanup).  
Lid is parked at `Coordinate(x=556, y=-47, z=0)` during the read.

### `read_plate_with_byonoy(reader, wavelength=600, simulating=False, plate_sim=None, delta_hours=None)`

Async. Returns 96-element list of OD values (column-major). If `simulating=True` and a
`PlateSimulator` is provided, returns simulated OD with noise; otherwise returns `[1.0]*96`.

### `TurbController`

Per-well growth rate estimator and dilution volume calculator.

```python
ctrl = TurbController(id="well_0_0", setpoint=0.8, reset=True)
result = ctrl.step(od_value, current_time)
# result keys: replacement_vol, flowrate, setpoint, k_estimate, od_estimate, timestamp
```

- `reset=True` clears history (use for new experiments)
- `reset=False` (default) loads `local/{id}.json` to resume from prior run
- `EMA_ALPHA = 0.15` — weight of instantaneous growth rate in exponential moving average
- `WELL_VOLUME = 150.0` µL — nominal culture volume
- `max_dilution = 200.0` µL — cap on single-cycle replacement volume
- Lookahead window: 25 min

### `absorbance_to_od(absorbance)`

Converts plate reader absorbance to OD600.  
Calibrated 2026-03-19, R²=0.987:
```
OD = (absorbance − 0.0908) / 0.2041
```

### `well_index_to_name(i)`

Converts flat column-major index (0–95) to alphanumeric well name (`A1`, `B1` … `H12`).

---

## Simulation Model (`simulation_model.py`)

### `PlateSimulator`

Simulates a 96-well plate with stochastic growth.

```python
sim = PlateSimulator()
od_values = sim.read_ods(delta_hours=25/60)    # List[float], len 96, with noise
sim.apply_dilutions(volumes)                   # List[float], µL
```

Each well has an independent growth rate drawn from `N(mean, 0.05)`, floored at 0.1 hr⁻¹.
OD readings include additive Gaussian noise `N(0, 0.01)`, floored at 0.

---

## Hardware I/O

### Festo Washer Pump

```python
with FestoWasher(port='COM3', unit=2, simulating=False) as washer_pumps:
    washer_pumps.drain_waste_and_add_bleach()   # called in a Thread inside dilute_plate()
```

### Byonoy Plate Reader

```python
reader = ByonoyAbsorbance96()
await reader.setup()
result = await reader.read_absorbance(wavelength=600)
# result.data is 8×12 matrix; flatten column-major, then reverse for 180° rotation
await reader.stop()
```

### Direct Pipettor Access (no deck setup)

```python
from pylabrobot.liquid_handling import LiquidHandler
from pylabrobot.liquid_handling.backends.festo.festo_backend import FestoLiquidHandler
from pylabrobot.resources.festo.festo_deck import FestoDeck

lh = LiquidHandler(backend=FestoLiquidHandler(simulating=False, home_on_setup=False), deck=FestoDeck())
response = lh.backend.pipettor.eject_tips()
```

`home_on_setup=False` skips gantry homing — use when you only need the pipettor.

### Gantry Re-referencing (force home all axes)

```python
lh, _ = await setup_deck(simulating=False)
lh.backend.gantry.home(force=True)
status = lh.backend.gantry.is_referenced()  # dict: {"X": bool, "Y": bool, ...}
```

---

## Coordinate System & Deck Layout

Coordinates are in mm; origin is machine-space zero.

| Resource | Location |
|----------|----------|
| Culture plate 0 | `plate_holder_positions[0]` |
| Culture plate 1 | `plate_holder_positions[4]` |
| Media plates 0–3 | `plate_holder_positions[1,5,2,6]` |
| Tip rack 0 | `tip_holder_positions[0]` |
| Tip rack 1 | `tip_holder_positions[1]` |
| Waste washer | `Coordinate(x=22, y=0, z=45)` |
| Bleach washer | `Coordinate(x=60, y=0, z=45)` |
| Water washers 0–5 | `Coordinate(x=60-38*(i%2), y=122+(i//2)*123, z=45)` |
| Byonoy reader | `Coordinate(x=400, y=-47, z=8.5)` |
| Byonoy lid park | `Coordinate(x=556, y=-47, z=0)` |

---

## Data Persistence

- **Per-well controller state**: `local/{id}.json` — JSON history of OD, transfer_vol, k, timestamp
- **Experiment database**: `local/experiment_{timestamp}.db` (live run) or
  `experiments/YYYY-MM-DD_NNN/experiment.db` (simulation)
- **Log file**: `local/turbidostat_{timestamp}.log`
- **Calibration data**: `local/` — written by `calibration.py`

The `local/` directory is gitignored.

---

## Common Failure Modes

| Symptom | Likely cause | Fix |
|---------|-------------|-----|
| `MovementError: Position task failed` | Axis not referenced or drive fault | Run `test_re_reference.py` |
| `RuntimeError` from gantry client | gRPC error propagated correctly (good!) | Check drive status and re-reference |
| Protocol continues after motion error | Old code path before error propagation fix | Verify backend is up-to-date |
| Byonoy hangs on `setup()` | USB connection lost | Reconnect USB, run `test_byonoy_connect.py` |
| `AttributeError: 'dict' has no attribute ...` | Accessing `lh.backend.gantry` directly (it's a gRPC client) | Use `lh.backend.gantry.home()` not `lh.backend.gantry.axes` |
| Wrong OD calibration | Coefficients are sample-dependent | Re-run standard curve, update `absorbance_to_od()` |

---

## Making Changes

- **Protocol logic changes** → `turbidostat.py`, then add a test in `tests/`
- **Deck geometry changes** → update `setup_deck()` and the table above
- **Backend behavior** → `pylabrobot-fork`, not here
- **Motion control** → `liquid-handling-application-service`
- **Document everything** in `CHANGELOG.md` under `[Unreleased]`

When running a real experiment cycle from scratch, the typical bringup sequence is:

1. `test_re_reference.py` — confirm axes are homed
2. `test_byonoy_connect.py` — confirm reader is visible
3. `test_full_cycle.py` — smoke test one dilute+read cycle
4. `python turbidostat.py --new` — start a fresh run
