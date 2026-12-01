# AEGIS workspace inventory

## Repository audit

| Engine | Location | Primary implementation | Entry points / status |
|---|---|---|---|
| Building 3D Generation | `External_Engines/Building_3D_Generation_Engine` | Python PlanTo3D detector, Blender scripts, static Three.js viewer | `detect.py`, `server.py`, `examples/index.html`; sample detection succeeds; existing viewer serves locally |
| Human Simulation | `External_Engines/Human_Simulation_Engine` | C++ JuPedSim with Python bindings and examples | CMake/`pyproject.toml`; source is present, native build/runtime availability remains to be verified |
| Fire and Smoke Simulation | `External_Engines/Fire_Smoke_Simulation_Engine` | FDS Fortran/CMake source tree | CMake build; no FDS executable is available on PATH in this environment |
| Emergency Route Planning | `External_Engines/Emergency_Route_Planning_Engine` | Python algorithms, state, map, and UI modules | `main.py`, `run.bat`; adapter still required before using it with canonical building data |
| Emergency Simulation reference | `External_Engines/Emergency_Simulation_Engine` | Python API/server and factory simulator | `server.py`, `api.py`, `run_simulation.py`; retained as a reference and not duplicated into the core |

The existing root project is an AI video-processing application. Its entry point is
`main.py`; it contains YOLO/Keras integrations and is not yet a unified AEGIS API.

## Building milestone evidence

- Input: `External_Engines/Building_3D_Generation_Engine/examples/sample_plan.pdf`.
- PlanTo3D command: `python detect.py examples\\sample_plan.pdf D:\\AEGIS\\building\\sample_plan.json`.
- Result: one ground floor, five rooms, four detected doors, four windows, and no stairs.
- Existing generated assets: `examples/house/house.glb`, `examples/house/meta.json`, lightmaps, `examples/house.blend`, and the Three.js viewer assets.
- Canonical output: `building/sample/building.json` and `building/sample/building_graph.json`.
- Coordinate conversion: detected PlanTo3D feet are converted to metres with `0.3048`; AEGIS uses plan-right X, plan-up Y, and floor-elevation Z.

## Known prerequisites and limitations

- Blender is not on PATH, so fresh GLB generation cannot currently be executed. Existing GLB assets and the viewer remain usable.
- Poppler (`pdfinfo`, `pdftocairo`, and `pdftotext`) is available.
- Python and Node.js are available.
- FDS is a native solver, not a Python library; its executable/install path must be configured before real fire simulations can run.
- The sample plan has no detected stairs. The canonical output records this as missing rather than fabricating a vertical connection.