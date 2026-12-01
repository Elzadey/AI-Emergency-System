"""
ESP32Node class representing IoT microcontrollers.
"""
import pygame
from factory_simulator.constants import SensorType

class ESP32Node:
    def __init__(self, node_id, name, pos, ip="192.168.1.100"):
        self.id = node_id
        self.name = name
        self.type = SensorType.ESP32_NODE
        self.pos = tuple(pos)
        self.ip = ip
        self.status = "ONLINE"
        self.connected_sensors = []
        self.rect = pygame.Rect(pos[0] - 20, pos[1] - 20, 40, 40)

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def update(self, dt, world):
        pass

    def get_info(self):
        return {
            "Node ID": self.id,
            "Name": self.name,
            "IP Address": self.ip,
            "Status": self.status,
            "Sensors Attached": len(self.connected_sensors),
            "Protocol": "MQTT / Firebase Ready"
        }
