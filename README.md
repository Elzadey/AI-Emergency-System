# AEGIS — AI-Powered Emergency Management and Evacuation System

AEGIS is an integrated emergency management platform designed to simulate emergency scenarios inside real buildings, monitor potential hazards through AI-powered cameras, and support evacuation by generating and updating emergency routes.

The system integrates building visualization, human movement simulation, fire and smoke simulation, AI-based detection, and intelligent route planning into one workflow.

The project is demonstrated using the real **Agricultural Research Center** building model.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
- [System Workflow](#system-workflow)
- [Building Reconstruction and Visualization](#1-building-reconstruction-and-visualization)
- [Building and Exit Validation](#2-building-and-exit-validation)
- [Camera Deployment](#3-camera-deployment)
- [Human Simulation](#4-human-simulation)
- [AI-Based Human Detection](#5-ai-based-human-detection)
- [Fire and Smoke Simulation](#6-fire-and-smoke-simulation)
- [AI-Based Fire and Smoke Detection](#7-ai-based-fire-and-smoke-detection)
- [Emergency Route Planning](#8-emergency-route-planning)
- [Full Emergency Simulation and Evacuation](#9-full-emergency-simulation-and-evacuation)
- [Technologies Used](#technologies-used)
- [Project Structure](#project-structure)

---

## Project Overview

AEGIS aims to provide an integrated environment for understanding and managing emergency situations inside buildings.

Instead of treating building visualization, fire simulation, human movement, and evacuation planning as separate processes, AEGIS connects these components to create a unified emergency response workflow.

The system uses:

- A real building model as the simulation environment.
- Human simulation to represent occupants moving inside the building.
- Camera-based AI detection to monitor people and identify hazards.
- Fire and smoke simulation to represent emergency conditions.
- A* pathfinding to calculate evacuation routes.
- Validation mechanisms to evaluate building exits and support the evacuation process.

## Key Features

- Real building visualization using IFC building data.
- 2D floor plans and 3D building representation.
- Building entrance and exit validation.
- Indoor and outdoor camera deployment.
- Human movement simulation using JuPedSim.
- AI-based human detection using YOLO.
- Fire and smoke simulation using FDS.
- AI-based fire and smoke detection.
- Emergency route planning using A*.
- Dynamic evacuation route updates based on detected hazards.
- Integrated emergency simulation and evacuation workflow.

## System Workflow

The AEGIS workflow follows these main stages:

1. Import and visualize the real building.
2. Validate building doors and exits.
3. Deploy cameras across the building and outdoor areas.
4. Start human movement simulation.
5. Detect people through AI-powered cameras.
6. Start fire and smoke simulation.
7. Detect fire and smoke through AI models.
8. Generate or update evacuation routes.
9. Run the complete emergency scenario and monitor evacuation.

---

## 1. Building Reconstruction and Visualization

AEGIS uses the real Agricultural Research Center building model as its simulation environment.

The building data is used to represent the actual structure and support the visualization and simulation components.

The building is presented through:

- 3D building visualization.
- 2D floor-plan visualization.
- Building entrances and relevant navigation elements.

### Building Visualization

![Building Entrance Candidates](assets/bulid/entrance_candidates.png)

![Building Gate Route](assets/bulid/gate_route.png)

---

## 2. Building and Exit Validation

Before running emergency scenarios, the building's navigation elements and exits are checked.

The validation process examines individual doors and exits to ensure that the required building references are available for the evacuation workflow.

This stage helps establish the building navigation data used by the route-planning component.

### Validation Results

Validation screenshots and results:

![Building Validation 1](assets/VAL/Screenshot%202026-12-13%20223114.png)

![Building Validation 2](assets/VAL/Screenshot%202026-12-13%20223249.png)

![Building Validation 3](assets/VAL/Screenshot%202026-12-13%20223318.png)

![Building Validation 4](assets/VAL/Screenshot%202026-12-21%20145845.png)

![Building Validation 5](assets/VAL/Screenshot%202026-12-21%20145910.png)

---

## 3. Camera Deployment

AEGIS provides camera deployment across different building floors and outdoor areas.

Cameras are positioned to monitor relevant areas and provide visual input for the AI detection components.

The camera deployment includes:

- Floor 1.
- Floor 2.
- Floor 3.
- Outdoor areas.
- Camera focus and monitoring views.

Different scene conditions are also considered to demonstrate camera monitoring under different visual environments.

### Camera Deployment Views

![Camera Focus](assets/CAMER/CAMERAFOUCE.png)

![Floor 1 Cameras](assets/CAMER/FLOOR1.png)

![Floor 2 Cameras](assets/CAMER/FLOOR2.png)

![Floor 3 Cameras](assets/CAMER/FLOOR3.png)

![Outdoor Cameras](assets/CAMER/OUTDOOR.png)

---

## 4. Human Simulation

The Human Simulation Engine is integrated into AEGIS to represent people moving inside the building.

The simulation allows occupants to appear and move through the building environment, providing the human movement component required for emergency scenarios.

AEGIS uses **JuPedSim** for pedestrian simulation.

### Human Simulation Results

![Human Simulation 1](assets/HUM/Screenshot%202026-12-17%20215101.png)

![Human Simulation 2](assets/HUM/Screenshot%202026-12-18%20173817.png)

![Human Simulation 3](assets/HUM/Screenshot%202026-12-18%20173909.png)

![Human Simulation 4](assets/HUM/Screenshot%202026-12-21%20145305.png)

![Human Simulation 5](assets/HUM/Screenshot%202026-12-21%20145323.png)

---

## 5. AI-Based Human Detection

AEGIS integrates YOLO-based computer vision to detect people through the deployed camera views.

The detection component provides visual monitoring of occupants and connects camera observations with the emergency management workflow.

This enables the system to use camera-based information alongside the human simulation environment.

---

## 6. Fire and Smoke Simulation

The Fire and Smoke Simulation Engine represents fire and smoke conditions inside the building.

AEGIS integrates **Fire Dynamics Simulator (FDS)** to simulate fire-related conditions and provide information that can support emergency response and route planning.

### Fire and Smoke Simulation

![Fire Simulation 1](assets/FIRE/Screenshot%202026-12-21%20145209.png)

![Fire Simulation 2](assets/FIRE/Screenshot%202026-12-21%20145233.png)

---

## 7. AI-Based Fire and Smoke Detection

In addition to fire and smoke simulation, AEGIS uses AI-based detection models to identify fire and smoke from camera input.

The detection component monitors camera views and provides hazard information to the emergency response workflow.

When a fire or smoke hazard is detected, the system can initiate the emergency route-planning process.

---

## 8. Emergency Route Planning

AEGIS integrates an emergency route-planning component based on the **A* pathfinding algorithm**.

The route planner uses building navigation information and available hazard information to determine evacuation paths.

When a hazard is detected, the system can calculate or update routes to help occupants avoid affected areas and reach designated exits.

The route-planning workflow considers:

- Building navigation structure.
- Available exits.
- Detected fire and smoke hazards.
- Route accessibility.
- Alternative evacuation paths.

### Route Planning Results

![Emergency Route 1](assets/ROUTE/Screenshot%202026-12-19%20223554.png)

![Emergency Route 2](assets/ROUTE/Screenshot%202026-12-19%20223812.png)

![Emergency Route 3](assets/ROUTE/Screenshot%202026-12-20%20154034.png)

![Emergency Route 4](assets/ROUTE/Screenshot%202026-12-20%20154127.png)

![Emergency Route 5](assets/ROUTE/Screenshot%202026-12-20%20154245.png)

![Emergency Route 6](assets/ROUTE/Screenshot%202026-12-20%20154402.png)

---

## 9. Full Emergency Simulation and Evacuation

The final stage brings the integrated AEGIS components together in one emergency scenario.

During the demonstration:

1. The human simulation runs inside the building.
2. Cameras monitor the environment.
3. AI models detect people and potential fire or smoke hazards.
4. The emergency response workflow is triggered when a hazard is detected.
5. The route-planning component generates or updates evacuation paths.
6. Occupants follow the available evacuation routes toward designated safe areas outside the building.

The simulation provides a visual demonstration of how the integrated components cooperate during an emergency.

### Full Emergency Scenario

![Emergency Simulation 1](assets/SIMULATION/Screenshot%202026-12-20%20221443.png)

![Emergency Simulation 2](assets/SIMULATION/Screenshot%202026-12-20%20221540.png)

![Emergency Simulation 3](assets/SIMULATION/Screenshot%202026-12-21%20144012.png)

![Emergency Simulation 4](assets/SIMULATION/Screenshot%202026-12-21%20144047.png)

![Emergency Simulation 5](assets/SIMULATION/Screenshot%202026-12-21%20144102.png)

![Emergency Simulation 6](assets/SIMULATION/Screenshot%202026-12-21%20144116.png)

![Emergency Simulation 7](assets/SIMULATION/Screenshot%202026-12-21%20144141.png)

![Emergency Simulation 8](assets/SIMULATION/Screenshot%202026-12-21%20144201.png)

---

## Technologies Used

AEGIS combines technologies from building information modeling, simulation, computer vision, and pathfinding.

| Area | Technology |
|---|---|
| Building Data | IFC |
| Building Visualization | 2D and 3D Visualization |
| Human Simulation | JuPedSim |
| Fire and Smoke Simulation | Fire Dynamics Simulator (FDS) |
| Object Detection | YOLO |
| Route Planning | A* Pathfinding |
| AI and Machine Learning | Python-based Models |
| Backend | Python |
| Version Control | Git and GitHub |

---

## Project Structure

The project is organized into components responsible for building data, simulation engines, AI models, route planning, backend services, and the user interface.

```text
AEGIS/
│
├── Backend/
│   └── data/
│       └── building/
│
├── External_Engines/
│   ├── Human_Simulation_Engine/
│   ├── Fire_Smoke_Simulation_Engine/
│   └── Emergency_Route_Planning_Engine/
│
├── Models/
│   └── Classifier/
│
├── assets/
│   ├── bulid/
│   ├── CAMER/
│   ├── FIRE/
│   ├── HUM/
│   ├── ROUTE/
│   ├── SIMULATION/
│   └── VAL/
│
└── README.md
```

*The structure above highlights the main project components and is not an exhaustive listing of every file.*

---

## Project Goal

AEGIS demonstrates how building information, AI-powered monitoring, emergency simulations, and intelligent route planning can be integrated into a unified platform to support emergency management and evacuation scenarios in real building environments.