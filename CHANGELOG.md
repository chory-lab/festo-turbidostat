# Changelog

All notable changes to this project will be documented in this file.

---

## [Unreleased] — main

### turbidostat.py

**Dilution protocol**
- Removed post-media air aspiration (20 µL air aspirate at `liquid_height=35`) and the
  corresponding extra 20 µL added to dispense volume. Tips now aspirate and dispense
  `column_volumes` directly.
- `drain_waste_and_add_bleach()` is now threaded: a `Thread` is started immediately after
  dispensing waste, runs concurrently with `wash_tips()`, and is joined before `drop_tips()`.
  This overlaps pump cycle time with tip washing to reduce per-column cycle time.

**Tip washing**
- `wash_tips()`: added a final 100 µL dispense into `water_washers[-1]` after all mix
  cycles complete, to flush residual volume from tips into the last water washer.

**OD calibration**
- `absorbance_to_od()`: updated coefficients from new standard curve (calibrated 2026-03-19,
  R²=0.987). Intercept: 0.0925 → 0.0908, slope: 0.1705 → 0.2041.

**Growth rate estimator (`TurbController`)**
- Added `EMA_ALPHA = 0.15` class constant for exponential moving average on growth rate.
- `infer_k()`: now applies EMA smoothing (`k = (1-α)·k_prior + α·k_instant`) instead of
  returning the raw instantaneous estimate. Guards against `od <= 0` and
  `post_dilution_od <= 0` by returning the last stored `k` rather than a hardcoded 0.8.
- `step()`: lookahead window reduced from 50 min → 25 min (`next_delta_time`).

**Deck layout**
- Culture plates and media plates now instantiated `with_lid=True`.
- Waste washer X coordinate: 25 → 22 mm.
- Water washer X spacing: `60 - 35*(i%2)` → `60 - 38*(i%2)` mm.
- Byonoy plate drop offset X: -4 → 2 mm (in both `prepare_byonoy_read` and
  `cleanup_byonoy_read`).

**Imports**
- Added `from threading import Thread`.

---

### simulation_model.py

- `CultureWellModel.__init__()`: added `growth_rate_std=0.05` and
  `measurement_noise_std=0.01` parameters. Each well now draws its own growth rate from
  `N(growth_rate, growth_rate_std)` (floored at 0.1) rather than using a single shared
  value, giving more realistic well-to-well variability in simulation.
- `measure_od()`: returns OD with additive Gaussian noise
  (`max(0.0, od + N(0, measurement_noise_std))`) rather than the noiseless true value.

---

### tests/calibration.py

- `setup_calibration_deck()`: refactored to call `setup_deck()` from `turbidostat.py`
  instead of building its own minimal deck. Dye source is now `media_plates[3]`,
  target plate is `plates[0]`, tip rack is `tip_racks[0]`.
- `run_aspirate_calibration()`: tips are picked up once before the trial loop and dropped
  once after, rather than pick-up/drop per trial. Trial 1 (index 0) is skipped (already
  run). `sys.path.insert(0, '..')` added for correct import resolution from tests/.
- Default entry point changed from `main_repeatability` → `main_aspirate`.

---

### New test scripts

| File | Purpose |
|------|---------|
| `tests/test_re_reference.py` | Force re-reference all gantry axes via `gantry.home(force=True)` |
| `tests/test_eject_tips.py` | Call `pipettor.eject_tips()` directly without deck setup (`home_on_setup=False`) |
| `tests/test_full_cycle.py` | Single full dilute+read cycle with random dilution volumes |
| `tests/test_full_cycle_single_plate.py` | Full cycle on a single plate |
| `tests/test_dilute_single_column.py` | Dilute one column for isolated testing |
| `tests/test_prepare_byonoy_read.py` | Test Byonoy lid/plate staging sequence |
| `tests/test_cleanup_byonoy_read.py` | Test Byonoy post-read cleanup sequence |
| `tests/test_wash_tips.py` | Test tip washing routine in isolation |
| `tests/test_go_to_zero.py` | Move all axes to machine-space zero |
| `tests/test_pump_drain_bleach.py` | Test Festo washer drain+bleach pump call |
| `tests/test_aspirate_timing.py` | Aspirate timing characterization |
| `tests/test_volume_sweep.py` | Sweep dispense volumes for calibration verification |
| `tests/test_byonoy_read.py` | Initialize Byonoy reader and take a manual measurement |
| `tests/test_byonoy_connect.py` | Verify Byonoy USB connection |
| `tests/test_simulate_protocol.py` | Run full turbidostat protocol in simulation mode |
