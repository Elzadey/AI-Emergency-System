import pygame
import config


def main():
    pygame.init()
    screen = pygame.display.set_mode((config.WINDOW_WIDTH, config.WINDOW_HEIGHT))
    pygame.display.set_caption(config.TITLE)
    clock = pygame.time.Clock()

    from states.menu_state import MenuState

    class GameContext:
        def __init__(self):
            self.screen = screen
            self.state = None
            self.running = True

        def set_state(self, state):
            self.state = state

    game = GameContext()
    game.set_state(MenuState(game))

    while game.running:
        dt = clock.tick(config.FPS) / 1000.0
        events = pygame.event.get()
        for event in events:
            if event.type == pygame.QUIT:
                game.running = False
        game.state.handle_events(events)
        game.state.update(dt)
        game.state.draw(screen)
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
