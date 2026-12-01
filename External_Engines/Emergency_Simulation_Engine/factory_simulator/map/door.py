"""
Door class representing passageways between rooms and corridors.
"""
import pygame

class Door:
    def __init__(self, door_id, pos, width, height, open_state=True, locked=False, fire_rating=60, room_ids=None):
        self.id = door_id
        self.pos = tuple(pos)  # (x, y) top-left in world space
        self.width = width
        self.height = height
        self.open = open_state
        self.locked = locked
        self.fire_rating = fire_rating
        self.room_ids = room_ids or []
        
        self.rect = pygame.Rect(pos[0], pos[1], width, height)

    def toggle(self):
        if not self.locked:
            self.open = not self.open
            return True
        return False

    def contains_point(self, x, y):
        return self.rect.collidepoint(x, y)

    def get_info(self):
        return {
            "ID": self.id,
            "State": "OPEN" if self.open else ("LOCKED" if self.locked else "CLOSED"),
            "Fire Rating": f"{self.fire_rating} min",
            "Rooms": ", ".join(self.room_ids) if self.room_ids else "Corridor",
            "Smoke Passage": "Allowed" if self.open else "Blocked"
        }
