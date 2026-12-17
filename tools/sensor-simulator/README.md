# Q-WATER AP Sensor Simulator

Realistic virtual hardware generator for piezometer + DWLR wells, canal flow meters, soil moisture probes, rain gauges, and surface water level sensors. No physical sensors required.

## Quick Run
1. Seed demo devices into the API database:
   ```bash
   cd server && PYTHONPATH=. .venv/bin/python -m app.cli seed-demo-iot
   ```
2. Publish one clean batch across all sensor classes via HTTP gateway fallback:
   ```bash
   python tools/sensor-simulator/simulate.py --protocol http --mode once
   ```
3. Inject a realistic sensor fault (`spike`, `flatline`, `drift`, `backfill`, or `malformed`):
   ```bash
   python tools/sensor-simulator/simulate.py --fault spike --device SIM-PZ-KRS-01
   ```
4. Benchmark throughput (`>= 500` readings/sec):
   ```bash
   python tools/sensor-simulator/simulate.py --mode load-test --count 1500
   ```
