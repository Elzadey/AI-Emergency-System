"""
Main Entry Point for Honeywell Industrial Digital Twin Simulation.
"""
import os
import sys
import pygame

# Add project root directory to path
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from factory_simulator.settings import WINDOW_WIDTH, WINDOW_HEIGHT, WINDOW_TITLE, FPS
from factory_simulator.loader import ConfigLoader
from factory_simulator.camera import Camera
from factory_simulator.world import World
from factory_simulator.simulation import SimulationManager
from factory_simulator.renderer import Renderer
from factory_simulator.ui.inspector import Inspector
from factory_simulator.ui.toolbar import Toolbar
from factory_simulator.ui.minimap import Minimap
from factory_simulator.ui.debug_overlay import DebugOverlay
from factory_simulator.ui.tooltip import HoverTooltip
from factory_simulator.iot.firebase_client import FirebaseIoTClient

def main():
    pygame.init()
    pygame.font.init()
    
    info = pygame.display.Info()
    scr_w = info.current_w if info.current_w > 0 else 1400
    scr_h = info.current_h if info.current_h > 0 else 900
    
    surface = pygame.display.set_mode((scr_w, scr_h), pygame.FULLSCREEN | pygame.RESIZABLE)
    pygame.display.set_caption(WINDOW_TITLE)
    clock = pygame.time.Clock()

    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    print(f"[Digital Twin] Loading facility configuration from: {data_dir}")
    
    layout_data = ConfigLoader.load_factory(data_dir)
    
    camera = Camera(world_width=5000, world_height=3000, window_width=scr_w, window_height=scr_h)
    world = World(layout_data, world_width=5000, world_height=3000)
    sim_manager = SimulationManager(world)
    renderer = Renderer(surface)

    # Start Python Telemetry API Server thread for React Command Center UI
    try:
        from api import start_api_server
        start_api_server(world, sim_manager, port=8000)
    except Exception as e:
        print(f"[Python API] Server startup notice: {e}")

    # Initialize Firebase Realtime Database IoT Listener
    fb_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "firebase_config.json")
    fb_url = "https://honeywell-hackathon-default-rtdb.firebaseio.com"
    if os.path.exists(fb_config_path):
        try:
            with open(fb_config_path, 'r') as f:
                cfg = json.load(f)
                fb_url = cfg.get("firebase_url", fb_url)
        except Exception:
            pass

    firebase_client = FirebaseIoTClient(database_url=fb_url, world=world)
    firebase_client.start()
    print(f"[IoT Bridge] Firebase Realtime Database Client active: {fb_url}")
    
    inspector = Inspector()
    tooltip = HoverTooltip()

    running = True

    def do_quit():
        nonlocal running
        running = False

    def do_full_reset():
        fresh_data = ConfigLoader.load_factory(data_dir)
        world.reset(fresh_data)
        sim_manager.reset()
        camera.reset()
        inspector.clear()
        renderer.set_active_tool(None)
        print("[Digital Twin] Full simulation state reset complete.")

    toolbar = Toolbar(sim_manager, world, camera, renderer, reset_callback=do_full_reset, quit_callback=do_quit)
    minimap = Minimap()
    debug_overlay = DebugOverlay()

    font = pygame.font.SysFont("Consolas", 13)
    title_font = pygame.font.SysFont("Trebuchet MS", 16, bold=True)

    print("[Digital Twin] Engine initialized successfully in Fullscreen mode. Click EXIT or press ESC to quit.")

    while running:
        dt = clock.tick(FPS) / 1000.0
        keys = pygame.key.get_pressed()

        # Handle Camera WASD smooth movement
        camera.update(dt, keys)

        # Handle Pygame Event Loop
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.VIDEORESIZE:
                scr_w, scr_h = event.w, event.h
                camera.update_window_size(scr_w, scr_h)
                toolbar.update_window_size(scr_w, scr_h)

            # UI Toolbar handles click events first
            if toolbar.handle_event(event):
                continue

            # Completely block mouse clicks on UI panels (Inspector / Minimap / Top Bar) from reaching map
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                if event.pos[1] <= 60 or (inspector.selected_obj and inspector.rect.collidepoint(event.pos)) or minimap.rect.collidepoint(event.pos):
                    continue

            # Camera handles pan/zoom mouse events
            camera.handle_event(event)

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    sim_manager.toggle_pause()
                elif event.key == pygame.K_f:
                    renderer.set_active_tool("fire" if renderer.active_tool != "fire" else None)
                elif event.key == pygame.K_s:
                    renderer.set_active_tool("smoke" if renderer.active_tool != "smoke" else None)
                elif event.key == pygame.K_e:
                    world.trigger_emergency_evacuation()
                elif event.key == pygame.K_g:
                    renderer.toggle_graph()
                elif event.key == pygame.K_d:
                    debug_overlay.toggle()
                elif event.key in (pygame.K_r, pygame.K_HOME):
                    do_full_reset()

            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                # Left Mouse Released: Only select/spawn if user did NOT drag-pan the map
                if not getattr(camera, 'has_dragged', False):
                    world_pos = camera.screen_to_world(event.pos)
                    
                    if renderer.active_tool == "fire":
                        world.spawn_fire(world_pos)
                    elif renderer.active_tool == "smoke":
                        world.spawn_smoke(world_pos)
                    else:
                        # Select Object for Inspector
                        obj_type, obj = world.get_entity_at(world_pos[0], world_pos[1])
                        if obj:
                            inspector.select(obj_type, obj)
                        else:
                            inspector.clear()

        # Step Simulation
        sim_manager.update(dt)

        # Real-time IPC file bridge sync with React Command Center API
        try:
            from api import sync_pygame_with_telemetry
            sync_pygame_with_telemetry(world, do_full_reset)
        except Exception:
            pass

        # Update Hover Tooltip
        tooltip.update(dt, world, camera)

        # Render World State
        renderer.render(world, camera, debug_overlay)

        # Draw UI Overlays
        toolbar.draw(surface, title_font)
        inspector.draw(surface, font, title_font)
        minimap.draw(surface, world, camera)
        debug_overlay.draw(surface, clock, world, sim_manager, font)

        # Draw Hover Tooltip on Top
        tooltip.draw(surface, font, title_font)

        pygame.display.flip()

    firebase_client.stop()
    pygame.quit()
    sys.path.remove(PROJECT_DIR)

if __name__ == "__main__":
    main()
