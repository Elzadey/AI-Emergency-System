"""
Machinery class representing industrial CNCs, lathes, robots, conveyors, HVAC, and electrical switchgear.
"""
import pygame

class Machine:
    def __init__(self, machine_id, name, machine_type, rect_tuple, flammable=True, power_on=True, initial_temp=30.0, room_id=""):
        self.id = machine_id
        self.name = name
        self.type = machine_type
        self.rect = pygame.Rect(rect_tuple)
        self.flammable = flammable
        self.power_on = power_on
        self.temperature = initial_temp
        self.room_id = room_id
        self.on_fire = False
        self.damage_level = 0.0  # 0.0 to 1.0

    def update(self, dt, ambient_temp=22.0):
        if self.on_fire:
            self.temperature = min(900.0, self.temperature + 40.0 * dt)
            self.damage_level = min(1.0, self.damage_level + 0.05 * dt)
        elif self.power_on:
            # Operating temperature warmth
            target_op_temp = max(initial_operating_temp(self.type), ambient_temp)
            self.temperature += (target_op_temp - self.temperature) * min(1.0, 0.5 * dt)
        else:
            self.temperature += (ambient_temp - self.temperature) * min(1.0, 0.5 * dt)

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def get_info(self):
        return {
            "ID": self.id,
            "Name": self.name,
            "Type": self.type,
            "Power": "ON" if self.power_on else "OFF",
            "Temperature": f"{self.temperature:.1f} °C",
            "Flammable": "Yes" if self.flammable else "No",
            "Status": "BURNING!" if self.on_fire else ("DAMAGED" if self.damage_level > 0.5 else "OPERATIONAL"),
            "Damage": f"{self.damage_level * 100:.1f} %"
        }

def initial_operating_temp(mtype):
    table = {
        "CNC": 40.0,
        "Lathe": 38.0,
        "Drill": 34.0,
        "Laser": 55.0,
        "Robot Arm": 45.0,
        "Conveyor": 28.0,
        "Packaging Machine": 32.0,
        "Transformer": 68.0,
        "HVAC": 32.0,
        "Server Racks": 48.0
    }
    return table.get(mtype, 30.0)
