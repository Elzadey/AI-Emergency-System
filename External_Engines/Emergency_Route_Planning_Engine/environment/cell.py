from enum import Enum


class CellType(Enum):
    WALL = "#"
    FLOOR = "."
    DOOR = "D"
    EXIT = "E"
    FIRE = "F"

    @classmethod
    def from_char(cls, c):
        for ct in cls:
            if ct.value == c:
                return ct
        return cls.FLOOR


def is_walkable(cell_type):
    return cell_type in (CellType.FLOOR, CellType.DOOR, CellType.EXIT)
