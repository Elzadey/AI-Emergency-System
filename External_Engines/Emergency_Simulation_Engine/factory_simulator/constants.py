"""
Constants and Enums for the simulation environment.
"""
from enum import Enum

class SensorType(Enum):
    FIRE = "Fire Sensor"
    SMOKE = "Smoke Sensor"
    TEMPERATURE = "Temperature Sensor"
    ESP32_NODE = "ESP32 IoT Node"

class LEDMode(Enum):
    OFF = "OFF"            # Dark Gray: Unused/Inactive corridor segment
    GREEN = "GREEN"        # Bright Green: Safe evacuation path to outer exit
    RED = "RED"            # Red: Dangerous corridor / Fire / Blocked
    ORANGE = "ORANGE"      # Orange: Smoke present, avoid if possible
    YELLOW = "YELLOW"      # Yellow: Alternative route (reachable, secondary)

# Color RGB Mapping for LED Strips
LED_COLOR_MAP = {
    LEDMode.OFF: (60, 65, 75),
    LEDMode.GREEN: (0, 255, 128),
    LEDMode.RED: (255, 40, 40),
    LEDMode.ORANGE: (255, 140, 0),
    LEDMode.YELLOW: (255, 220, 0)
}

class DoorState(Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    LOCKED = "LOCKED"

class HumanState(Enum):
    IDLE = "IDLE"
    WORKING = "WORKING"
    EVACUATING = "EVACUATING"
    PANIC = "PANIC"
    INJURED = "INJURED"
    EVACUATED = "EVACUATED"

class EventType(Enum):
    FIRE_STARTED = "FireStarted"
    SMOKE_DETECTED = "SmokeDetected"
    SENSOR_TRIGGERED = "SensorTriggered"
    DOOR_OPENED = "DoorOpened"
    DOOR_CLOSED = "DoorClosed"
    HUMAN_EVACUATED = "HumanEvacuated"
    HUMAN_INJURED = "HumanInjured"
    EXIT_BLOCKED = "ExitBlocked"
    EMERGENCY_TRIGGERED = "EmergencyTriggered"
    PATH_REROUTED = "PathRerouted"
