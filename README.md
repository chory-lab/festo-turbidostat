# Turbidostat Protocol Testing

Automated turbidostat protocols for the Festo liquid handler with Byonoy plate reader integration, developed for Chory Lab at Duke University.

## Project Structure

```
.
├── turbidostat.py          # Main turbidostat protocol
├── byonoy.py               # Byonoy Absorbance 96 plate reader interface
├── washer.py               # Festo washer pump interface
├── simulation_model.py     # Plate growth simulation for testing
├── interactive_jog_demo.py # Manual robot jog control
├── local/                  # Runtime data (logs, databases, controller state)
└── tests/                  # Test scripts and calibration routines
    ├── tests.py            # Unit tests for protocol functions
    ├── calibration.py      # Pipettor calibration routines
    ├── read_plate.py       # Standalone plate reader test
    └── test_serial_dilution.py  # Serial dilution calibration
```

## Main Scripts

### turbidostat.py

The main turbidostat protocol that maintains cell cultures at a target optical density through automated dilution cycles.

**Features:**
- Reads OD via Byonoy Absorbance 96 plate reader
- Calculates dilution volumes based on growth rate estimates
- Logs all data to SQLite database and per-well JSON history
- Supports resuming experiments (`--new` flag for fresh start)

**Usage:**
```bash
python turbidostat.py                    # Resume existing experiment
python turbidostat.py --new              # Start fresh experiment
python turbidostat.py --simulating       # Run in simulation mode
python turbidostat.py --simulating --new # Simulate fresh experiment
```

### byonoy.py

Standalone HID interface for Byonoy plate readers (Absorbance 96).

**Key classes:**
- `ByonoyAbsorbance96`: Main interface for absorbance measurements
- `MeasurementResult`: Dataclass containing 8x12 absorbance matrix

**Usage:**
```python
from byonoy import ByonoyAbsorbance96

reader = ByonoyAbsorbance96()
await reader.setup()  # Initializes and takes reference measurement
result = await reader.read_absorbance(wavelength=600)
print(result.data)  # 8x12 matrix of absorbance values
await reader.stop()
```

### washer.py

Interface for Festo washer pumps via serial/Modbus communication.

**Usage:**
```python
from washer import FestoWasher

with FestoWasher(port='COM3', unit=2, simulating=False) as washer:
    washer.drain_waste_and_add_bleach()
```

### interactive_jog_demo.py

Launches interactive jog mode for manual robot positioning and calibration.

```bash
python interactive_jog_demo.py
```

Use keyboard controls to move axes and record positions for resource calibration.

## Tests Directory

### tests/tests.py

Collection of test functions for protocol development:

| Function | Description |
|----------|-------------|
| `test_dilute_plate()` | Test full plate dilution cycle |
| `test_read_plate_with_byonoy()` | Test plate reader integration |
| `test_wash_tips()` | Test tip washing routine |
| `test_transfer_media_to_plate()` | Simple aspriate/dispense test |
| `test_read_loop()` | Repeated plate reading with movement |
| `test_serial_dilution()` | Volume calibration via serial dilution |
| `simple_transfer_demo()` | Basic plate/tip/liquid operations demo |

**Usage:**
```bash
cd tests
python tests.py --simulating
```

### tests/calibration.py

Pipettor calibration routines for mapping opening time to dispensed volume.

**Functions:**
- `run_aspirate_calibration()`: Variable aspirate times, excess dispense
- `run_dispense_calibration()`: Excess aspirate, variable dispense times
- `run_repeatability_test()`: Fixed parameters, multiple iterations

**Usage:**
```bash
cd tests
python calibration.py              # Run repeatability test
python calibration.py --simulating # Simulate
```

### tests/read_plate.py

Standalone script to read a plate on the Byonoy and print results.

```bash
cd tests
python read_plate.py        # Default 600nm
python read_plate.py 450    # Specify wavelength
```

### tests/test_serial_dilution.py

Serial dilution test using raw aspirate commands for volume calibration.

```bash
cd tests
python test_serial_dilution.py
```

## Data Storage

All runtime data is stored in `local/`:

- `experiment_YYYYMMDD_HHMMSS.db`: SQLite database with turbidostat measurements
- `turbidostat_YYYYMMDD_HHMMSS.log`: Log files (when logging is enabled)
- `{well_id}.json`: Per-well controller history for experiment resumption

## Configuration

Key parameters in `turbidostat.py`:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `setpoint` | 0.8 | Target OD for turbidostat control |
| `max_dilution` | 200.0 | Maximum dilution volume (uL) |
| `WELL_VOLUME` | 150.0 | Working volume per well (uL) |
| `cycle_interval_hours` | 25/60 | Time between cycles |

Calibration parameters in `calibration.py`:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `ASPIRATE_PRESSURE` | -20 mbar | Aspiration pressure |
| `DISPENSE_PRESSURE` | 100 mbar | Dispense pressure |
| `OPENING_TIMES_TO_TEST` | [20, 50, 100, 200, 300, 400] ms | Calibration sweep |

## Dependencies

- PyLabRobot (Festo fork)
- hidapi (for Byonoy communication)
- pymodbus (for washer communication)
- numpy

Install with:
```bash
uv sync
```

## Simulation Mode

All scripts support `--simulating` flag for testing without hardware:

```bash
python turbidostat.py --simulating
python interactive_jog_demo.py  # Note: jog requires hardware
cd tests && python tests.py --simulating
```

Simulation mode prints axis movements and coordinates without executing hardware commands.
