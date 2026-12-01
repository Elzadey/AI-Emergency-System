import sys
import math
import pygame

# ==============================================================================
# COLOR PALETTE (CAD STANDARD & USER SPECIFIED)
# ==============================================================================
COLOR_BG            = (245, 245, 245)  # Light gray background
COLOR_EXT_WALL      = (30, 30, 30)     # Dark gray/black outer walls
COLOR_INT_WALL      = (50, 50, 50)     # Interior walls
COLOR_CORRIDOR      = (220, 245, 220)  # Light green corridors
COLOR_ROOM_FLOOR    = (238, 240, 243)  # Crisp light CAD floor
COLOR_ROOM_ALT      = (232, 235, 240)  # Alternate room floor tint
COLOR_MACHINE_BODY  = (180, 180, 180)  # Machine main body
COLOR_MACHINE_DARK  = (110, 115, 120)  # Machine CAD detail
COLOR_MACHINE_ACC   = (60, 120, 180)   # Machine steel blue accent
COLOR_STORAGE_RACK  = (210, 210, 210)  # Storage rack frames
COLOR_RACK_DETAIL   = (150, 150, 150)  # Shelf & brace lines
COLOR_PALLET_BOX    = (215, 175, 125)  # Wooden pallet box color
COLOR_TEXT          = (15, 15, 15)     # Crisp dark text
COLOR_TEXT_MUTED    = (90, 95, 100)    # Secondary labels
COLOR_FIRE_RED      = (220, 30, 30)    # Red fire safety equipment
COLOR_EXIT_GREEN    = (0, 180, 60)     # Bright exit sign green
COLOR_EXIT_BG       = (10, 40, 15)     # Exit sign background fill
COLOR_ENTRY_BLUE    = (20, 100, 220)   # Main entrance blue
COLOR_DOOR          = (60, 60, 60)     # Door leaf color
COLOR_DOOR_SWING    = (140, 140, 140)  # Swing arc lines
COLOR_ARROW         = (30, 130, 50)    # Green corridor arrows
COLOR_HUD_BG        = (25, 30, 40, 230)# Sleek CAD HUD background
COLOR_GRID          = (220, 225, 230)  # Subtle CAD grid lines

# ==============================================================================
# INITIALIZATION & CONSTANTS (HIGH RESOLUTION CANVAS)
# ==============================================================================
CANVAS_WIDTH  = 2400
CANVAS_HEIGHT = 1200

# ==============================================================================
# DATA STRUCTURES FOR ROOMS, MACHINES, RACKS, DOORS, EXITS & FIRE SAFETIES
# ==============================================================================
class Room:
    def __init__(self, room_id, name, rect, category="service", fill_color=COLOR_ROOM_FLOOR):
        self.id = room_id
        self.name = name
        self.rect = pygame.Rect(rect)
        self.category = category
        self.fill_color = fill_color

class Machine:
    def __init__(self, m_id, name, m_type, rect, angle=0, details=None):
        self.id = m_id
        self.name = name
        self.type = m_type
        self.rect = pygame.Rect(rect)
        self.angle = angle
        self.details = details or {}

class StorageRack:
    def __init__(self, r_id, rack_type, rect, orientation="V", shelves=4):
        self.id = r_id
        self.type = rack_type
        self.rect = pygame.Rect(rect)
        self.orientation = orientation
        self.shelves = shelves

class Door:
    def __init__(self, x, y, width, wall_type="H", swing_dir=1):
        self.x = x
        self.y = y
        self.width = width
        self.wall_type = wall_type  # 'H' or 'V'
        self.swing_dir = swing_dir  # 1 or -1

class ExitPoint:
    def __init__(self, exit_id, name, x, y, width, wall_side, exit_type="EMERGENCY_EXIT"):
        self.id = exit_id
        self.name = name
        self.x = x
        self.y = y
        self.width = width
        self.wall_side = wall_side  # 'N', 'S', 'E', 'W'
        self.type = exit_type      # 'MAIN_ENTRY', 'EMERGENCY_EXIT', 'LOADING_EXIT', 'FIRE_ESCAPE'

class FireEquipment:
    def __init__(self, eq_type, x, y, label=""):
        self.type = eq_type  # 'EXT', 'FHC', 'EXIT', 'ALARM'
        self.x = x
        self.y = y
        self.label = label

# ==============================================================================
# CAD FACILITY LAYOUT GENERATOR
# ==============================================================================
class FacilityLayout:
    def __init__(self):
        self.rooms = []
        self.corridors = []
        self.machines = []
        self.racks = []
        self.doors = []
        self.exits = []
        self.stairs = []
        self.shafts = []
        self.fire_equip = []
        self.arrows = []
        
        self.build_topology()

    def build_topology(self):
        # ----------------------------------------------------------------------
        # SPATIAL BOUNDARIES
        # ----------------------------------------------------------------------
        # Outer Building Rectangle: (40, 20, 2320, 1160)
        self.ext_rect = pygame.Rect(40, 20, 2320, 1160)

        # Corridors Loop & Cross Corridors (Width = ~70px)
        self.corridors.append(pygame.Rect(177, 137, 2046, 70))   # Top Corridor
        self.corridors.append(pygame.Rect(177, 995, 2046, 70))   # Bottom Corridor
        self.corridors.append(pygame.Rect(177, 207, 70, 788))    # Left Corridor
        self.corridors.append(pygame.Rect(2153, 207, 70, 788))   # Right Corridor
        self.corridors.append(pygame.Rect(247, 565, 1906, 70))   # Horiz Cross Corridor
        self.corridors.append(pygame.Rect(1165, 207, 70, 788))   # Vert Cross Corridor

        # Directional Arrows Data (x, y, dx, dy)
        # Top: Left -> Right
        for x in range(300, 2100, 250):
            self.arrows.append((x, 172, 1, 0))
        # Bottom: Right -> Left
        for x in range(2100, 300, -250):
            self.arrows.append((x, 1030, -1, 0))
        # Left: Bottom -> Top
        for y in range(920, 250, -200):
            self.arrows.append((212, y, 0, -1))
        # Right: Top -> Bottom
        for y in range(250, 950, 200):
            self.arrows.append((2188, y, 0, 1))
        # Cross Horiz: Bidirectional
        for x in range(350, 1100, 250):
            self.arrows.append((x, 600, 1, 0))
        for x in range(2000, 1300, -250):
            self.arrows.append((x, 600, -1, 0))
        # Cross Vert: Bidirectional
        for y in range(300, 520, 150):
            self.arrows.append((1200, y, 0, 1))
        for y in range(920, 700, -150):
            self.arrows.append((1200, y, 0, -1))

        # ----------------------------------------------------------------------
        # TOP PERIMETER ROOMS (14 Rooms left to right)
        # ----------------------------------------------------------------------
        top_y = 25
        top_h = 110
        top_rooms_def = [
            ("Cafeteria", 165),
            ("Dining Area", 185),
            ("Mfg Hall A Entrance", 165),
            ("Welding Room", 165),
            ("Tool Room", 165),
            ("Shaft", 75),
            ("Electrical Room", 165),
            ("Compressor Room", 165),
            ("Mechanical Room", 165),
            ("Generator Room", 165),
            ("Fire Pump Room", 165),
            ("Server Room", 165),
            ("Shaft", 75),
            ("Security Control Center", 325)
        ]
        curr_x = 45
        for idx, (name, width) in enumerate(top_rooms_def):
            rect = (curr_x, top_y, width, top_h)
            cat = "shaft" if "Shaft" in name else "service"
            r = Room(f"TR_{idx+1}", name, rect, category=cat)
            self.rooms.append(r)
            if "Shaft" in name:
                self.shafts.append(r.rect)
            # Add door connecting to Top Corridor
            self.doors.append(Door(curr_x + width//2, top_y + top_h, 24, wall_type="H", swing_dir=1))
            curr_x += width

        # ----------------------------------------------------------------------
        # BOTTOM PERIMETER ROOMS (13 Rooms left to right)
        # ----------------------------------------------------------------------
        bot_y = 1065
        bot_h = 110
        bot_rooms_def = [
            ("Security Control Center", 175),
            ("HVAC Room", 175),
            ("Locker Room", 175),
            ("Administration Offices", 240),
            ("Electrical Control Room", 175),
            ("Cafeteria Office", 175),
            ("Large Room", 175),
            ("Tool Room", 175),
            ("Electrical Room", 175),
            ("Mechanical Room", 175),
            ("Server Room A", 130),
            ("Server Room B", 130),
            ("Shipping Area", 235)
        ]
        curr_x = 45
        for idx, (name, width) in enumerate(bot_rooms_def):
            rect = (curr_x, bot_y, width, bot_h)
            r = Room(f"BR_{idx+1}", name, rect, category="service")
            self.rooms.append(r)
            # Door connecting to Bottom Corridor
            self.doors.append(Door(curr_x + width//2, bot_y, 24, wall_type="H", swing_dir=-1))
            curr_x += width

        # ----------------------------------------------------------------------
        # LEFT PERIMETER ROOMS (Top to Bottom)
        # ----------------------------------------------------------------------
        left_x = 45
        left_w = 130
        left_rooms_def = [
            ("Meeting Room", 123),
            ("Washrooms", 110),
            ("Shaft", 70),
            ("Service Rooms", 140), # Staircase & Utility
            ("Maintenance Closet", 140),
            ("Fire Room", 90),
            ("Compressor Room", 80),
            ("Pump Room", 85),
            ("Security Office", 90)
        ]
        curr_y = 137
        for idx, (name, height) in enumerate(left_rooms_def):
            rect = (left_x, curr_y, left_w, height)
            cat = "shaft" if "Shaft" in name else ("stairs" if "Service" in name else "service")
            r = Room(f"LR_{idx+1}", name, rect, category=cat)
            self.rooms.append(r)
            if "Shaft" in name:
                self.shafts.append(r.rect)
            elif "Service" in name:
                self.stairs.append((r.rect, "LEFT STAIRWELL"))
            self.doors.append(Door(left_x + left_w, curr_y + height//2, 22, wall_type="V", swing_dir=1))
            curr_y += height

        # ----------------------------------------------------------------------
        # RIGHT PERIMETER ROOMS (Top to Bottom)
        # ----------------------------------------------------------------------
        right_x = 2225
        right_w = 130
        right_rooms_def = [
            ("Meeting Rooms", 123),
            ("Washrooms", 100),
            ("Locker Room", 100),
            ("Shaft", 70),
            ("Right Staircase", 140),
            ("Washrooms", 100),
            ("Loading Dock Staging", 100),
            ("Shipping Area", 100),
            ("Fire Zone", 95)
        ]
        curr_y = 137
        for idx, (name, height) in enumerate(right_rooms_def):
            rect = (right_x, curr_y, right_w, height)
            cat = "shaft" if "Shaft" in name else ("stairs" if "Staircase" in name else "service")
            r = Room(f"RR_{idx+1}", name, rect, category=cat)
            self.rooms.append(r)
            if "Shaft" in name:
                self.shafts.append(r.rect)
            elif "Staircase" in name:
                self.stairs.append((r.rect, "RIGHT STAIRWELL"))
            self.doors.append(Door(right_x, curr_y + height//2, 22, wall_type="V", swing_dir=-1))
            curr_y += height

        # ----------------------------------------------------------------------
        # EXTERIOR EXITS & BUILDING ENTRY POINTS (PROMINENT CUTOUTS & BADGES)
        # ----------------------------------------------------------------------
        self.exits = [
            # NORTH WALL EXITS
            ExitPoint("EXIT_N_MAIN", "MAIN FACILITY ENTRANCE", 485, 20, 55, "N", exit_type="MAIN_ENTRY"),
            ExitPoint("EXIT_N1", "NORTH EMERGENCY EXIT 1", 1200, 20, 45, "N", exit_type="EMERGENCY_EXIT"),
            ExitPoint("EXIT_N2", "NORTH EMERGENCY EXIT 2", 2150, 20, 45, "N", exit_type="EMERGENCY_EXIT"),

            # SOUTH WALL EXITS
            ExitPoint("EXIT_S1", "SOUTH EMERGENCY EXIT 1", 690, 1180, 45, "S", exit_type="EMERGENCY_EXIT"),
            ExitPoint("EXIT_S2", "SOUTH EMERGENCY EXIT 2", 1600, 1180, 45, "S", exit_type="EMERGENCY_EXIT"),
            ExitPoint("EXIT_S_DOCK", "SOUTH SHIPPING DOCK EXIT", 2240, 1180, 60, "S", exit_type="LOADING_EXIT"),

            # WEST WALL EXITS
            ExitPoint("EXIT_W_STAIR", "WEST FIRE ESCAPE STAIRWELL", 40, 510, 45, "W", exit_type="FIRE_ESCAPE"),
            ExitPoint("EXIT_W_FIRE", "WEST FIRE ROOM EXIT", 40, 855, 45, "W", exit_type="EMERGENCY_EXIT"),

            # EAST WALL EXITS
            ExitPoint("EXIT_E_STAIR", "EAST FIRE ESCAPE STAIRWELL", 2360, 510, 45, "E", exit_type="FIRE_ESCAPE"),
            ExitPoint("EXIT_E_DOCK", "EAST LOADING DOCK ROLL-UP DOOR", 2360, 820, 65, "E", exit_type="LOADING_EXIT"),
        ]

        # ----------------------------------------------------------------------
        # CENTRAL INDUSTRIAL BLOCKS (2x2 Layout)
        # ----------------------------------------------------------------------
        # BLOCK 1: TOP LEFT BLOCK (X: 247..1165, Y: 207..565)
        rect_mfg_a = (247, 207, 570, 358)
        rect_assembly = (817, 207, 348, 358)
        r_hall_a = Room("C_HALLa", "Manufacturing Hall A", rect_mfg_a, category="industrial")
        r_assembly = Room("C_ASSY", "Assembly Area", rect_assembly, category="industrial")
        self.rooms.extend([r_hall_a, r_assembly])

        # BLOCK 2: TOP RIGHT BLOCK (X: 1235..2153, Y: 207..565)
        rect_packaging = (1235, 207, 410, 358)
        rect_raw_storage = (1645, 207, 508, 358)
        r_pack = Room("C_PACK", "Packaging Zone", rect_packaging, category="industrial")
        r_raw = Room("C_RAW", "Raw Material Storage", rect_raw_storage, category="storage")
        self.rooms.extend([r_pack, r_raw])

        # BLOCK 3: BOTTOM LEFT BLOCK (X: 247..1165, Y: 635..995)
        rect_mfg_b = (247, 635, 918, 360)
        r_hall_b = Room("C_HALLb", "Manufacturing Hall B", rect_mfg_b, category="industrial")
        self.rooms.append(r_hall_b)

        # BLOCK 4: BOTTOM RIGHT BLOCK (X: 1235..2153, Y: 635..995)
        rect_maint = (1235, 635, 410, 360)
        rect_fin_storage = (1645, 635, 380, 360)
        rect_dock = (2025, 635, 128, 360)
        r_maint = Room("C_MAINT", "Maintenance Hall", rect_maint, category="industrial")
        r_fin = Room("C_FIN", "Finished Goods Storage", rect_fin_storage, category="storage")
        r_dock = Room("C_DOCK", "Loading Dock", rect_dock, category="shipping")
        self.rooms.extend([r_maint, r_fin, r_dock])

        # Central Block Access Doors
        self.doors.append(Door(530, 207, 36, wall_type="H", swing_dir=1))   # Hall A Top Exit
        self.doors.append(Door(247, 380, 36, wall_type="V", swing_dir=1))   # Hall A Left Corridor Door
        self.doors.append(Door(817, 380, 32, wall_type="V", swing_dir=1))   # Hall A -> Assembly Door
        self.doors.append(Door(990, 565, 36, wall_type="H", swing_dir=1))   # Assembly -> Cross Corridor
        
        self.doors.append(Door(1440, 207, 36, wall_type="H", swing_dir=1))  # Packaging Top Door
        self.doors.append(Door(1645, 380, 32, wall_type="V", swing_dir=1))  # Packaging -> Raw Storage
        self.doors.append(Door(2153, 380, 36, wall_type="V", swing_dir=-1)) # Raw Storage Right Door

        self.doors.append(Door(247, 815, 36, wall_type="V", swing_dir=1))   # Hall B Left Door
        self.doors.append(Door(700, 635, 36, wall_type="H", swing_dir=-1))  # Hall B Cross Corridor Door
        self.doors.append(Door(700, 995, 36, wall_type="H", swing_dir=1))   # Hall B Bottom Door

        self.doors.append(Door(1235, 815, 36, wall_type="V", swing_dir=1))  # Maint Hall Vert Cross Door
        self.doors.append(Door(1645, 815, 32, wall_type="V", swing_dir=1))  # Maint -> Fin Goods
        self.doors.append(Door(2025, 815, 36, wall_type="V", swing_dir=1))  # Fin Goods -> Dock
        self.doors.append(Door(2153, 815, 40, wall_type="V", swing_dir=-1)) # Dock Right Loading Door

        # ----------------------------------------------------------------------
        # MACHINERY POPULATION (DETAILED CAD SPECIFICATIONS)
        # ----------------------------------------------------------------------
        cnc_start_x = 280
        cnc_start_y = 240
        for r in range(2):
            for c in range(5):
                mx = cnc_start_x + c * 105
                my = cnc_start_y + r * 140
                m_id = f"CNC_A_{r}_{c}"
                m_type = "CNC Machine" if (r + c) % 2 == 0 else ("Milling Machine" if r == 0 else "Lathe Machine")
                self.machines.append(Machine(m_id, f"{m_type} A{r*5+c+1}", m_type, (mx, my, 80, 95)))

        self.machines.append(Machine("TAB_A1", "Work Table 1", "Work Table", (280, 500, 150, 45)))
        self.machines.append(Machine("TAB_A2", "Work Table 2", "Work Table", (460, 500, 150, 45)))
        self.machines.append(Machine("CAB_A1", "Tool Cabinet", "Cabinet", (640, 500, 140, 45)))

        self.machines.append(Machine("ROB_1", "Robotic Arm Cell 1", "Robotic Arm", (860, 260, 110, 110)))
        self.machines.append(Machine("ROB_2", "Robotic Arm Cell 2", "Robotic Arm", (1010, 260, 110, 110)))
        self.machines.append(Machine("CONV_ASSY", "Assembly Conveyor", "Conveyor Belt", (860, 410, 260, 40)))
        self.machines.append(Machine("BENCH_1", "Assembly Bench 1", "Assembly Bench", (860, 480, 120, 50)))
        self.machines.append(Machine("BENCH_2", "Assembly Bench 2", "Assembly Bench", (1000, 480, 120, 50)))

        self.machines.append(Machine("PKG_1", "Auto Packager 1", "Packaging Machine", (1270, 250, 140, 90)))
        self.machines.append(Machine("PKG_2", "Auto Packager 2", "Packaging Machine", (1450, 250, 140, 90)))
        self.machines.append(Machine("CONV_PKG", "Packaging Line", "Conveyor Belt", (1270, 370, 320, 45)))
        self.machines.append(Machine("TAB_PKG1", "Packing Table 1", "Packing Table", (1270, 450, 140, 55)))
        self.machines.append(Machine("TAB_PKG2", "Packing Table 2", "Packing Table", (1450, 450, 140, 55)))

        cnc_b_x = 280
        cnc_b_y = 670
        for r in range(2):
            for c in range(6):
                mx = cnc_b_x + c * 135
                my = cnc_b_y + r * 130
                m_type = "Heavy CNC" if c % 2 == 0 else "Industrial Press"
                self.machines.append(Machine(f"CNC_B_{r}_{c}", f"{m_type} B{r*6+c+1}", m_type, (mx, my, 100, 85)))

        self.machines.append(Machine("TAB_B1", "Heavy Workstation 1", "Workstation", (280, 920, 240, 45)))
        self.machines.append(Machine("TAB_B2", "Heavy Workstation 2", "Workstation", (560, 920, 240, 45)))
        self.machines.append(Machine("INSP_B", "Quality Inspection Station", "Service Table", (840, 920, 240, 45)))

        self.machines.append(Machine("DRILL_M", "Heavy Drill Press", "Drill Press", (1270, 670, 90, 80)))
        self.machines.append(Machine("LATHE_M", "Precision Lathe", "Lathe Machine", (1400, 670, 120, 80)))
        self.machines.append(Machine("BENCH_M1", "Repair Bench 1", "Maintenance Bench", (1270, 780, 120, 60)))
        self.machines.append(Machine("BENCH_M2", "Repair Bench 2", "Maintenance Bench", (1420, 780, 120, 60)))
        self.machines.append(Machine("TOOL_RIG", "Mobile Rig & Diagnostic", "Repair Equipment", (1270, 870, 270, 70)))

        # ----------------------------------------------------------------------
        # STORAGE RACKS POPULATION
        # ----------------------------------------------------------------------
        rack_v_start_x = 1675
        rack_v_spacing = 30
        for i in range(15):
            rx = rack_v_start_x + i * rack_v_spacing
            ry = 240
            rw = 18
            rh = 300
            self.racks.append(StorageRack(f"V_RACK_{i+1}", "Vertical Rack", (rx, ry, rw, rh), orientation="V", shelves=6))

        rack_h_start_y = 665
        rack_h_spacing = 55
        for i in range(5):
            rx = 1665
            ry = rack_h_start_y + i * rack_h_spacing
            rw = 340
            rh = 32
            self.racks.append(StorageRack(f"H_RACK_{i+1}", "Pallet Rack", (rx, ry, rw, rh), orientation="H", shelves=8))

        # ----------------------------------------------------------------------
        # FIRE SAFETY EQUIPMENT POPULATION
        # ----------------------------------------------------------------------
        fire_locations = [
            ('EXT', 200, 150, "Corridor FE"),
            ('EXT', 1180, 150, "Corridor FE"),
            ('EXT', 2200, 150, "Corridor FE"),
            ('FHC', 600, 175, "FHC-1"),
            ('FHC', 1700, 175, "FHC-2"),
            ('EXIT', 1170, 137, "EXIT NORTH"),
            ('ALARM', 400, 175, "FA"),

            ('EXT', 200, 1030, "Corridor FE"),
            ('EXT', 1180, 1030, "Corridor FE"),
            ('EXT', 2200, 1030, "Corridor FE"),
            ('FHC', 800, 1030, "FHC-3"),
            ('FHC', 1800, 1030, "FHC-4"),
            ('EXIT', 1170, 1065, "EXIT SOUTH"),

            ('EXT', 212, 400, "FE"),
            ('EXT', 212, 800, "FE"),
            ('EXIT', 177, 600, "EXIT WEST"),

            ('EXT', 2188, 400, "FE"),
            ('EXT', 2188, 800, "FE"),
            ('EXIT', 2223, 600, "EXIT EAST"),

            ('EXT', 300, 230, "Hall A FE"),
            ('EXT', 900, 230, "Assembly FE"),
            ('EXT', 1300, 230, "Packaging FE"),
            ('EXT', 1700, 230, "Raw Storage FE"),
            ('FHC', 500, 600, "Hall A FHC"),
            ('FHC', 1500, 600, "Pack FHC"),
            ('EXT', 300, 660, "Hall B FE"),
            ('EXT', 1300, 660, "Maint FE"),
            ('EXT', 1700, 660, "Fin Goods FE"),
            ('EXT', 2050, 660, "Dock FE"),
        ]
        for eq_type, x, y, lbl in fire_locations:
            self.fire_equip.append(FireEquipment(eq_type, x, y, lbl))


# ==============================================================================
# PYGAME RENDER ENGINE & INTERACTIVE CAD VIEWER (HIGH RESOLUTION)
# ==============================================================================
class CADViewer:
    def __init__(self):
        pygame.init()
        pygame.font.init()
        
        self.screen_width = 1600
        self.screen_height = 900
        self.screen = pygame.display.set_mode((self.screen_width, self.screen_height), pygame.RESIZABLE)
        pygame.display.set_caption("CAD Industrial Facility Floor Plan - Architectural View (High Resolution)")

        # High Resolution Anti-Aliased Vector Fonts
        self.font_title = pygame.font.SysFont("arial", 22, bold=True)
        self.font_room  = pygame.font.SysFont("arial", 15, bold=True)
        self.font_sub   = pygame.font.SysFont("arial", 12, bold=True)
        self.font_exit  = pygame.font.SysFont("arial", 13, bold=True)
        self.font_hud   = pygame.font.SysFont("consolas", 13, bold=True)

        # Offscreen Native Resolution Canvas Surface (2400x1200 HD)
        self.canvas = pygame.Surface((CANVAS_WIDTH, CANVAS_HEIGHT))

        # Camera / Pan & Zoom Parameters
        self.zoom = 0.68
        self.pan_x = 40.0
        self.pan_y = 20.0
        self.dragging = False
        self.drag_start = (0, 0)
        self.pan_start = (0, 0)

        # Data Model
        self.facility = FacilityLayout()

        # Toggles
        self.show_labels = True
        self.show_exits = True
        self.show_fire = True
        self.show_machines = True
        self.show_hud = True

        self.clock = pygame.time.Clock()

    # --------------------------------------------------------------------------
    # DRAWING FUNCTIONS
    # --------------------------------------------------------------------------
    def draw_background(self):
        self.canvas.fill(COLOR_BG)
        # Subtle CAD Grid Lines
        for x in range(0, CANVAS_WIDTH, 50):
            pygame.draw.line(self.canvas, COLOR_GRID, (x, 0), (x, CANVAS_HEIGHT), 1)
        for y in range(0, CANVAS_HEIGHT, 50):
            pygame.draw.line(self.canvas, COLOR_GRID, (0, y), (CANVAS_WIDTH, y), 1)

    def draw_corridors(self):
        for c in self.facility.corridors:
            pygame.draw.rect(self.canvas, COLOR_CORRIDOR, c)
            pygame.draw.rect(self.canvas, (170, 215, 170), c, 1)

    def draw_rooms(self):
        for r in self.facility.rooms:
            floor_color = COLOR_ROOM_FLOOR if r.category != "shaft" else (220, 225, 230)
            pygame.draw.rect(self.canvas, floor_color, r.rect)

            # Special floor hatching for Shafts
            if r.category == "shaft":
                pygame.draw.line(self.canvas, (170, 175, 180), r.rect.topleft, r.rect.bottomright, 2)
                pygame.draw.line(self.canvas, (170, 175, 180), r.rect.bottomleft, r.rect.topright, 2)

            pygame.draw.rect(self.canvas, COLOR_INT_WALL, r.rect, 1)

    def draw_walls(self):
        ext = self.facility.ext_rect
        exits = self.facility.exits

        # Render Exterior Wall Segments broken at Exit openings
        # North Wall (Y = 20)
        n_cuts = sorted([(ex.x - ex.width//2, ex.x + ex.width//2) for ex in exits if ex.wall_side == 'N'])
        curr_x = ext.left
        for start, end in n_cuts:
            if start > curr_x:
                pygame.draw.line(self.canvas, COLOR_EXT_WALL, (curr_x, ext.top), (start, ext.top), 6)
            curr_x = end
        if curr_x < ext.right:
            pygame.draw.line(self.canvas, COLOR_EXT_WALL, (curr_x, ext.top), (ext.right, ext.top), 6)

        # South Wall (Y = 1180)
        s_cuts = sorted([(ex.x - ex.width//2, ex.x + ex.width//2) for ex in exits if ex.wall_side == 'S'])
        curr_x = ext.left
        for start, end in s_cuts:
            if start > curr_x:
                pygame.draw.line(self.canvas, COLOR_EXT_WALL, (curr_x, ext.bottom), (start, ext.bottom), 6)
            curr_x = end
        if curr_x < ext.right:
            pygame.draw.line(self.canvas, COLOR_EXT_WALL, (curr_x, ext.bottom), (ext.right, ext.bottom), 6)

        # West Wall (X = 40)
        w_cuts = sorted([(ex.y - ex.width//2, ex.y + ex.width//2) for ex in exits if ex.wall_side == 'W'])
        curr_y = ext.top
        for start, end in w_cuts:
            if start > curr_y:
                pygame.draw.line(self.canvas, COLOR_EXT_WALL, (ext.left, curr_y), (ext.left, start), 6)
            curr_y = end
        if curr_y < ext.bottom:
            pygame.draw.line(self.canvas, COLOR_EXT_WALL, (ext.left, curr_y), (ext.left, ext.bottom), 6)

        # East Wall (X = 2360)
        e_cuts = sorted([(ex.y - ex.width//2, ex.y + ex.width//2) for ex in exits if ex.wall_side == 'E'])
        curr_y = ext.top
        for start, end in e_cuts:
            if start > curr_y:
                pygame.draw.line(self.canvas, COLOR_EXT_WALL, (ext.right, curr_y), (ext.right, start), 6)
            curr_y = end
        if curr_y < ext.bottom:
            pygame.draw.line(self.canvas, COLOR_EXT_WALL, (ext.right, curr_y), (ext.right, ext.bottom), 6)

        # Interior Room Walls (2px Thick Dark CAD lines)
        for r in self.facility.rooms:
            pygame.draw.rect(self.canvas, COLOR_INT_WALL, r.rect, 2)

    def draw_exits(self):
        if not self.show_exits:
            return
        for ex in self.facility.exits:
            # Color scheme depending on exit type
            badge_color = COLOR_ENTRY_BLUE if ex.type == 'MAIN_ENTRY' else COLOR_EXIT_GREEN
            
            if ex.wall_side == 'N':
                # Clear wall opening
                gap_rect = pygame.Rect(ex.x - ex.width//2, ex.y - 4, ex.width, 8)
                pygame.draw.rect(self.canvas, COLOR_BG, gap_rect)
                # Door Leaves open outwards
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x - ex.width//2, ex.y), (ex.x - ex.width//2 - 12, ex.y - 14), 4)
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x + ex.width//2, ex.y), (ex.x + ex.width//2 + 12, ex.y - 14), 4)
                # Outward Evacuation Arrow (▲)
                pygame.draw.polygon(self.canvas, COLOR_FIRE_RED, [(ex.x, ex.y - 18), (ex.x - 7, ex.y - 8), (ex.x + 7, ex.y - 8)])
                # Prominent EXIT Badge Box
                badge = pygame.Rect(ex.x - 75, ex.y - 42, 150, 22)
                pygame.draw.rect(self.canvas, COLOR_EXIT_BG, badge, border_radius=4)
                pygame.draw.rect(self.canvas, badge_color, badge, 2, border_radius=4)
                txt = self.font_exit.render(ex.name, True, badge_color)
                self.canvas.blit(txt, txt.get_rect(center=badge.center))

            elif ex.wall_side == 'S':
                gap_rect = pygame.Rect(ex.x - ex.width//2, ex.y - 4, ex.width, 8)
                pygame.draw.rect(self.canvas, COLOR_BG, gap_rect)
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x - ex.width//2, ex.y), (ex.x - ex.width//2 - 12, ex.y + 14), 4)
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x + ex.width//2, ex.y), (ex.x + ex.width//2 + 12, ex.y + 14), 4)
                # Outward Evacuation Arrow (▼)
                pygame.draw.polygon(self.canvas, COLOR_FIRE_RED, [(ex.x, ex.y + 18), (ex.x - 7, ex.y + 8), (ex.x + 7, ex.y + 8)])
                # Badge
                badge = pygame.Rect(ex.x - 75, ex.y + 20, 150, 22)
                pygame.draw.rect(self.canvas, COLOR_EXIT_BG, badge, border_radius=4)
                pygame.draw.rect(self.canvas, badge_color, badge, 2, border_radius=4)
                txt = self.font_exit.render(ex.name, True, badge_color)
                self.canvas.blit(txt, txt.get_rect(center=badge.center))

            elif ex.wall_side == 'W':
                gap_rect = pygame.Rect(ex.x - 4, ex.y - ex.width//2, 8, ex.width)
                pygame.draw.rect(self.canvas, COLOR_BG, gap_rect)
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x, ex.y - ex.width//2), (ex.x - 14, ex.y - ex.width//2 - 12), 4)
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x, ex.y + ex.width//2), (ex.x - 14, ex.y + ex.width//2 + 12), 4)
                # Outward Arrow (◄)
                pygame.draw.polygon(self.canvas, COLOR_FIRE_RED, [(ex.x - 18, ex.y), (ex.x - 8, ex.y - 7), (ex.x - 8, ex.y + 7)])
                # Badge
                badge = pygame.Rect(ex.x - 165, ex.y - 11, 140, 22)
                pygame.draw.rect(self.canvas, COLOR_EXIT_BG, badge, border_radius=4)
                pygame.draw.rect(self.canvas, badge_color, badge, 2, border_radius=4)
                txt = self.font_exit.render(ex.name, True, badge_color)
                self.canvas.blit(txt, txt.get_rect(center=badge.center))

            elif ex.wall_side == 'E':
                gap_rect = pygame.Rect(ex.x - 4, ex.y - ex.width//2, 8, ex.width)
                pygame.draw.rect(self.canvas, COLOR_BG, gap_rect)
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x, ex.y - ex.width//2), (ex.x + 14, ex.y - ex.width//2 - 12), 4)
                pygame.draw.line(self.canvas, COLOR_DOOR, (ex.x, ex.y + ex.width//2), (ex.x + 14, ex.y + ex.width//2 + 12), 4)
                # Outward Arrow (►)
                pygame.draw.polygon(self.canvas, COLOR_FIRE_RED, [(ex.x + 18, ex.y), (ex.x + 8, ex.y - 7), (ex.x + 8, ex.y + 7)])
                # Badge
                badge = pygame.Rect(ex.x + 25, ex.y - 11, 145, 22)
                pygame.draw.rect(self.canvas, COLOR_EXIT_BG, badge, border_radius=4)
                pygame.draw.rect(self.canvas, badge_color, badge, 2, border_radius=4)
                txt = self.font_exit.render(ex.name, True, badge_color)
                self.canvas.blit(txt, txt.get_rect(center=badge.center))

    def draw_stairs(self):
        for rect, label in self.facility.stairs:
            pygame.draw.rect(self.canvas, (230, 232, 235), rect)
            pygame.draw.rect(self.canvas, COLOR_INT_WALL, rect, 2)
            step_count = 10
            dh = rect.height / step_count
            for i in range(1, step_count):
                y = rect.y + i * dh
                pygame.draw.line(self.canvas, (140, 145, 150), (rect.x + 4, y), (rect.right - 4, y), 1)
            pygame.draw.line(self.canvas, COLOR_INT_WALL, (rect.centerx, rect.y), (rect.centerx, rect.bottom), 2)

    def draw_doors(self):
        for d in self.facility.doors:
            if d.wall_type == "H":
                gap_rect = pygame.Rect(d.x - d.width//2, d.y - 3, d.width, 6)
                pygame.draw.rect(self.canvas, COLOR_CORRIDOR, gap_rect)
                leaf_rect = pygame.Rect(d.x - d.width//2, d.y - (18 if d.swing_dir == 1 else -3), 4, 18)
                pygame.draw.rect(self.canvas, COLOR_DOOR, leaf_rect)
                arc_rect = pygame.Rect(d.x - d.width//2, d.y - d.width//2, d.width, d.width)
                try:
                    pygame.draw.arc(self.canvas, COLOR_DOOR_SWING, arc_rect, 0, 1.57, 1)
                except Exception:
                    pass
            else:
                gap_rect = pygame.Rect(d.x - 3, d.y - d.width//2, 6, d.width)
                pygame.draw.rect(self.canvas, COLOR_CORRIDOR, gap_rect)
                leaf_rect = pygame.Rect(d.x - (18 if d.swing_dir == 1 else -3), d.y - d.width//2, 18, 4)
                pygame.draw.rect(self.canvas, COLOR_DOOR, leaf_rect)

    def draw_machinery(self):
        if not self.show_machines:
            return
        for m in self.facility.machines:
            r = m.rect
            pygame.draw.rect(self.canvas, COLOR_MACHINE_BODY, r)
            pygame.draw.rect(self.canvas, COLOR_INT_WALL, r, 2)

            if "CNC" in m.type or "Milling" in m.type or "Lathe" in m.type:
                inner = r.inflate(-12, -12)
                pygame.draw.rect(self.canvas, COLOR_MACHINE_DARK, inner, 2)
                win = pygame.Rect(r.x + 8, r.y + 8, r.width - 16, 18)
                pygame.draw.rect(self.canvas, (180, 220, 240), win)
                pygame.draw.rect(self.canvas, COLOR_INT_WALL, win, 1)
                spindle_center = (r.centerx - 10, r.centery + 10)
                pygame.draw.circle(self.canvas, COLOR_MACHINE_ACC, spindle_center, 12)
                pygame.draw.circle(self.canvas, (30, 30, 30), spindle_center, 12, 2)
                pygame.draw.circle(self.canvas, (240, 240, 240), spindle_center, 4)
                pygame.draw.rect(self.canvas, (40, 40, 40), (r.right - 22, r.bottom - 30, 14, 20))
                pygame.draw.circle(self.canvas, (50, 220, 50), (r.right - 15, r.bottom - 23), 2)
                pygame.draw.circle(self.canvas, (220, 50, 50), (r.right - 15, r.bottom - 15), 2)

            elif "Robotic Arm" in m.type:
                pygame.draw.circle(self.canvas, (140, 145, 150), r.center, r.width // 2 - 4)
                pygame.draw.circle(self.canvas, COLOR_INT_WALL, r.center, r.width // 2 - 4, 2)
                j1 = r.center
                j2 = (r.centerx + 22, r.centery - 18)
                j3 = (r.centerx + 35, r.centery + 10)
                pygame.draw.line(self.canvas, COLOR_MACHINE_ACC, j1, j2, 5)
                pygame.draw.line(self.canvas, (220, 120, 30), j2, j3, 4)
                pygame.draw.circle(self.canvas, (40, 40, 40), j1, 6)
                pygame.draw.circle(self.canvas, (40, 40, 40), j2, 5)
                pygame.draw.circle(self.canvas, (220, 30, 30), j3, 4)
                pygame.draw.circle(self.canvas, (180, 180, 220), r.center, r.width // 2 - 2, 1)

            elif "Conveyor Belt" in m.type:
                pygame.draw.rect(self.canvas, COLOR_MACHINE_DARK, r, 2)
                roller_spacing = 16
                for rx in range(r.x + 8, r.right - 6, roller_spacing):
                    pygame.draw.circle(self.canvas, (130, 135, 140), (rx, r.centery), 6)
                    pygame.draw.circle(self.canvas, (40, 40, 40), (rx, r.centery), 6, 1)

            elif "Packaging Machine" in m.type:
                inner = r.inflate(-10, -10)
                pygame.draw.rect(self.canvas, (160, 175, 190), inner)
                pygame.draw.rect(self.canvas, COLOR_INT_WALL, inner, 2)
                pygame.draw.line(self.canvas, COLOR_MACHINE_ACC, (r.x + 10, r.centery), (r.right - 10, r.centery), 3)

            else:
                pygame.draw.line(self.canvas, COLOR_MACHINE_DARK, r.topleft, r.bottomright, 2)

    def draw_storage(self):
        for rack in self.facility.racks:
            r = rack.rect
            pygame.draw.rect(self.canvas, COLOR_STORAGE_RACK, r)
            pygame.draw.rect(self.canvas, COLOR_INT_WALL, r, 1)

            if rack.orientation == "V":
                shelf_h = r.height / rack.shelves
                for i in range(1, rack.shelves):
                    sy = r.y + i * shelf_h
                    pygame.draw.line(self.canvas, COLOR_RACK_DETAIL, (r.x, sy), (r.right, sy), 1)
                for i in range(rack.shelves):
                    box_rect = pygame.Rect(r.x + 2, r.y + i * shelf_h + 4, r.width - 4, shelf_h - 8)
                    if i % 2 == 0:
                        pygame.draw.rect(self.canvas, COLOR_PALLET_BOX, box_rect)
                        pygame.draw.rect(self.canvas, (140, 100, 60), box_rect, 1)
            else:
                shelf_w = r.width / rack.shelves
                for i in range(1, rack.shelves):
                    sx = r.x + i * shelf_w
                    pygame.draw.line(self.canvas, COLOR_RACK_DETAIL, (sx, r.y), (sx, r.bottom), 1)
                for i in range(rack.shelves):
                    box_rect = pygame.Rect(r.x + i * shelf_w + 4, r.y + 3, shelf_w - 8, r.height - 6)
                    if (i + 1) % 3 != 0:
                        pygame.draw.rect(self.canvas, COLOR_PALLET_BOX, box_rect)
                        pygame.draw.rect(self.canvas, (140, 100, 60), box_rect, 1)

    def draw_fire_equipment(self):
        if not self.show_fire:
            return
        for fe in self.facility.fire_equip:
            if fe.type == 'EXT':
                pygame.draw.circle(self.canvas, COLOR_FIRE_RED, (fe.x, fe.y), 7)
                pygame.draw.circle(self.canvas, (255, 255, 255), (fe.x, fe.y), 3)
            elif fe.type == 'FHC':
                box = pygame.Rect(fe.x - 9, fe.y - 9, 18, 18)
                pygame.draw.rect(self.canvas, COLOR_FIRE_RED, box)
                pygame.draw.rect(self.canvas, (255, 255, 255), box, 1)
            elif fe.type == 'EXIT':
                box = pygame.Rect(fe.x - 14, fe.y - 7, 28, 14)
                pygame.draw.rect(self.canvas, COLOR_EXIT_GREEN, box)
                pygame.draw.rect(self.canvas, (255, 255, 255), box, 1)
            elif fe.type == 'ALARM':
                box = pygame.Rect(fe.x - 6, fe.y - 6, 12, 12)
                pygame.draw.rect(self.canvas, COLOR_FIRE_RED, box)

    def draw_arrows(self):
        for (x, y, dx, dy) in self.facility.arrows:
            length = 18
            end_x = x + dx * length
            end_y = y + dy * length
            pygame.draw.line(self.canvas, COLOR_ARROW, (x, y), (end_x, end_y), 3)
            
            if dx == 1:
                pygame.draw.polygon(self.canvas, COLOR_ARROW, [(end_x, end_y), (end_x - 6, end_y - 5), (end_x - 6, end_y + 5)])
            elif dx == -1:
                pygame.draw.polygon(self.canvas, COLOR_ARROW, [(end_x, end_y), (end_x + 6, end_y - 5), (end_x + 6, end_y + 5)])
            elif dy == 1:
                pygame.draw.polygon(self.canvas, COLOR_ARROW, [(end_x, end_y), (end_x - 5, end_y - 6), (end_x + 5, end_y - 6)])
            elif dy == -1:
                pygame.draw.polygon(self.canvas, COLOR_ARROW, [(end_x, end_y), (end_x - 5, end_y + 6), (end_x + 5, end_y + 6)])

    def draw_labels(self):
        if not self.show_labels:
            return
        # Room Labels with high contrast semi-transparent background pills
        for r in self.facility.rooms:
            words = r.name.split()
            if len(words) > 2:
                line1 = " ".join(words[:len(words)//2])
                line2 = " ".join(words[len(words)//2:])
                txt1 = self.font_room.render(line1, True, COLOR_TEXT)
                txt2 = self.font_room.render(line2, True, COLOR_TEXT)
                
                rect1 = txt1.get_rect(center=(r.rect.centerx, r.rect.centery - 8))
                rect2 = txt2.get_rect(center=(r.rect.centerx, r.rect.centery + 8))
                
                self.canvas.blit(txt1, rect1)
                self.canvas.blit(txt2, rect2)
            else:
                txt = self.font_room.render(r.name, True, COLOR_TEXT)
                self.canvas.blit(txt, txt.get_rect(center=r.rect.center))

        # Machinery Labels
        for m in self.facility.machines:
            if m.rect.width >= 70 and m.rect.height >= 40:
                txt = self.font_sub.render(m.name, True, COLOR_TEXT)
                self.canvas.blit(txt, txt.get_rect(center=(m.rect.centerx, m.rect.centery)))

    # --------------------------------------------------------------------------
    # MASTER RENDER PIPELINE
    # --------------------------------------------------------------------------
    def render_canvas(self):
        # 1. Background Grid
        self.draw_background()

        # 2. Corridors
        self.draw_corridors()

        # 3. Room Floors & Shafts
        self.draw_rooms()

        # 4. Exterior & Interior Walls
        self.draw_walls()

        # 5. Exterior Building Exits & Emergency Door Cutouts
        self.draw_exits()

        # 6. Staircases
        self.draw_stairs()

        # 7. Interior Doors
        self.draw_doors()

        # 8. Machinery
        self.draw_machinery()

        # 9. Storage Racks
        self.draw_storage()

        # 10. Fire Equipment
        self.draw_fire_equipment()

        # 11. Directional Arrows
        self.draw_arrows()

        # 12. Room & Equipment Labels
        self.draw_labels()

    def draw_hud(self):
        if not self.show_hud:
            return
        banner_rect = pygame.Rect(15, 15, 580, 85)
        hud_surf = pygame.Surface((banner_rect.width, banner_rect.height), pygame.SRCALPHA)
        hud_surf.fill(COLOR_HUD_BG)
        self.screen.blit(hud_surf, banner_rect.topleft)
        pygame.draw.rect(self.screen, (70, 130, 180), banner_rect, 2)

        t1 = self.font_title.render("INDUSTRIAL FACILITY CAD PLAN (WITH EXITS)", True, (240, 245, 250))
        t2 = self.font_hud.render("Resolution: 2400x1200 Native HD | 10 Building Exterior Exits", True, (180, 200, 220))
        t3 = self.font_hud.render("[Mouse Wheel] Zoom | [Left Drag] Pan | [S] Save HD PNG | [E] Exits", True, (150, 220, 150))
        
        self.screen.blit(t1, (banner_rect.x + 12, banner_rect.y + 10))
        self.screen.blit(t2, (banner_rect.x + 12, banner_rect.y + 36))
        self.screen.blit(t3, (banner_rect.x + 12, banner_rect.y + 58))

        # Bottom-Right Legend
        leg_rect = pygame.Rect(self.screen_width - 340, self.screen_height - 165, 325, 150)
        leg_surf = pygame.Surface((leg_rect.width, leg_rect.height), pygame.SRCALPHA)
        leg_surf.fill(COLOR_HUD_BG)
        self.screen.blit(leg_surf, leg_rect.topleft)
        pygame.draw.rect(self.screen, (70, 130, 180), leg_rect, 2)

        items = [
            ("Exterior Walls (6px)", COLOR_EXT_WALL),
            ("Building Exterior Exits", COLOR_EXIT_GREEN),
            ("Main Facility Entrance", COLOR_ENTRY_BLUE),
            ("Corridor Loop (70px)", COLOR_CORRIDOR),
            ("CNC / Machinery", COLOR_MACHINE_BODY),
            ("Fire Safety Equipment", COLOR_FIRE_RED),
        ]
        ly = leg_rect.y + 10
        for title, col in items:
            pygame.draw.rect(self.screen, col, (leg_rect.x + 12, ly + 2, 16, 12))
            pygame.draw.rect(self.screen, (255, 255, 255), (leg_rect.x + 12, ly + 2, 16, 12), 1)
            lbl = self.font_hud.render(title, True, (220, 225, 230))
            self.screen.blit(lbl, (leg_rect.x + 36, ly))
            ly += 22

    # --------------------------------------------------------------------------
    # INTERACTIVE MAIN LOOP
    # --------------------------------------------------------------------------
    def run(self):
        running = True
        while running:
            self.clock.tick(60)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False

                elif event.type == pygame.VIDEORESIZE:
                    self.screen_width = event.w
                    self.screen_height = event.h
                    self.screen = pygame.display.set_mode((self.screen_width, self.screen_height), pygame.RESIZABLE)

                elif event.type == pygame.MOUSEBUTTONDOWN:
                    if event.button == 1:
                        self.dragging = True
                        self.drag_start = event.pos
                        self.pan_start = (self.pan_x, self.pan_y)
                    elif event.button == 4:  # Zoom In
                        self.zoom = min(3.5, self.zoom * 1.1)
                    elif event.button == 5:  # Zoom Out
                        self.zoom = max(0.3, self.zoom / 1.1)

                elif event.type == pygame.MOUSEBUTTONUP:
                    if event.button == 1:
                        self.dragging = False

                elif event.type == pygame.MOUSEMOTION:
                    if self.dragging:
                        dx = event.pos[0] - self.drag_start[0]
                        dy = event.pos[1] - self.drag_start[1]
                        self.pan_x = self.pan_start[0] + dx
                        self.pan_y = self.pan_start[1] + dy

                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_s:
                        # Save Native High-Res Screenshot
                        pygame.image.save(self.canvas, "industrial_facility_cad.png")
                        
                        # Also generate an Ultra HD 3600x1800 Super-Sampled Image!
                        ultra_surf = pygame.transform.smoothscale(self.canvas, (3600, 1800))
                        pygame.image.save(ultra_surf, "industrial_facility_cad_4k.png")
                        print("Saved HD screenshot to industrial_facility_cad.png and 4K screenshot to industrial_facility_cad_4k.png")
                    elif event.key == pygame.K_r:
                        self.zoom = 0.68
                        self.pan_x = 40.0
                        self.pan_y = 20.0
                    elif event.key == pygame.K_e:
                        self.show_exits = not self.show_exits
                    elif event.key == pygame.K_l:
                        self.show_labels = not self.show_labels
                    elif event.key == pygame.K_f:
                        self.show_fire = not self.show_fire
                    elif event.key == pygame.K_m:
                        self.show_machines = not self.show_machines
                    elif event.key == pygame.K_h:
                        self.show_hud = not self.show_hud

            # 1. Render complete CAD canvas
            self.render_canvas()

            # 2. Scale & Blit Canvas onto Screen with Smooth Anti-Aliased Scaling
            scaled_w = int(CANVAS_WIDTH * self.zoom)
            scaled_h = int(CANVAS_HEIGHT * self.zoom)
            scaled_surf = pygame.transform.smoothscale(self.canvas, (scaled_w, scaled_h))
            
            self.screen.fill((20, 22, 28))  # Dark CAD background surroundings
            self.screen.blit(scaled_surf, (int(self.pan_x), int(self.pan_y)))

            # 3. Render CAD Overlay HUD
            self.draw_hud()

            pygame.display.flip()

        pygame.quit()
        sys.exit()

# ==============================================================================
# ENTRY POINT
# ==============================================================================
if __name__ == "__main__":
    app = CADViewer()
    app.run()
