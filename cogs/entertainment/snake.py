import discord
from discord.ext import commands
from discord import ui, Interaction, Embed, ButtonStyle, app_commands
import random
import asyncio

# Correct emojis mapping (ensure IDs match the correct emojis)
emojis = {
    "head_up": 1298853644774412360,
    "head_down": 1298853607931773010,
    "head_left": 1298853609022161006,
    "head_right": 1298853610095902740,
    "body_horizontal": 1298853603418837013,
    "body_vertical": 1298853606627344447,
    "body_topleft": 1298853604421275701,
    "body_topright": 1298853605670912020,
    "body_bottomleft": 1298856517935562826,
    "body_bottomright": 1298856371944558632,
    "tail_up": 1298853650705158187,
    "tail_down": 1298853646515306496,
    "tail_left": 1298853647668613222,
    "tail_right": 1298853649765634141,
}

def get_emoji(bot, emoji_id):
    """Helper function to get an emoji by its ID."""
    return discord.utils.get(bot.emojis, id=emoji_id)

class SnakeGameView(ui.View):
    def __init__(self, bot, snake, food, direction, game_size, user, message):
        super().__init__(timeout=60)
        self.bot = bot
        self.snake = snake
        self.food = food
        self.direction = direction
        self.game_size = game_size
        self.user = user
        self.emojis = emojis
        self.message = message
        self.game_over = False
        self.auto_move_task = asyncio.create_task(self.auto_move())

        # Create movement buttons with callbacks
        up_button = ui.Button(style=ButtonStyle.primary, emoji='⬆️')
        down_button = ui.Button(style=ButtonStyle.primary, emoji='⬇️')
        left_button = ui.Button(style=ButtonStyle.primary, emoji='⬅️')
        right_button = ui.Button(style=ButtonStyle.primary, emoji='➡️')

        up_button.callback = self.move_up
        down_button.callback = self.move_down
        left_button.callback = self.move_left
        right_button.callback = self.move_right

        # Create grey placeholder buttons
        grey_button = lambda: ui.Button(style=ButtonStyle.secondary, label='\u200b', disabled=True)

        # Row 0: Grey, Grey, Up, Grey, Grey
        up_button.row = 0
        self.add_item(grey_button())
        self.add_item(grey_button())
        self.add_item(up_button)
        self.add_item(grey_button())
        self.add_item(grey_button())

        # Row 1: Grey, Left, Grey, Right, Grey
        left_button.row = 1
        right_button.row = 1
        self.add_item(grey_button())
        self.add_item(left_button)
        self.add_item(grey_button())
        self.add_item(right_button)
        self.add_item(grey_button())

        # Row 2: Grey, Grey, Down, Grey, Grey
        down_button.row = 2
        self.add_item(grey_button())
        self.add_item(grey_button())
        self.add_item(down_button)
        self.add_item(grey_button())
        self.add_item(grey_button())


    async def auto_move(self):
        """Automatically move the snake at regular intervals."""
        try:
            while not self.game_over:
                await asyncio.sleep(0.6)  # Move every 1 second
                await self.update_game()
        except asyncio.CancelledError:
            pass  # Task was cancelled because the game ended or view timed out

    async def move_up(self, interaction: Interaction):
        if interaction.user != self.user:
            await interaction.response.send_message("This is not your game!", ephemeral=True)
            return
        if self.direction != 'down':  # Prevent reverse
            self.direction = 'up'
        await interaction.response.defer()

    async def move_down(self, interaction: Interaction):
        if interaction.user != self.user:
            await interaction.response.send_message("This is not your game!", ephemeral=True)
            return
        if self.direction != 'up':  # Prevent reverse
            self.direction = 'down'
        await interaction.response.defer()

    async def move_left(self, interaction: Interaction):
        if interaction.user != self.user:
            await interaction.response.send_message("This is not your game!", ephemeral=True)
            return
        if self.direction != 'right':  # Prevent reverse
            self.direction = 'left'
        await interaction.response.defer()

    async def move_right(self, interaction: Interaction):
        if interaction.user != self.user:
            await interaction.response.send_message("This is not your game!", ephemeral=True)
            return
        if self.direction != 'left':  # Prevent reverse
            self.direction = 'right'
        await interaction.response.defer()

    async def update_game(self):
        # Calculate new head position
        head_x, head_y = self.snake[0]
        if self.direction == 'up':
            new_head = (head_x, head_y - 1)
        elif self.direction == 'down':
            new_head = (head_x, head_y + 1)
        elif self.direction == 'left':
            new_head = (head_x - 1, head_y)
        elif self.direction == 'right':
            new_head = (head_x + 1, head_y)
        else:
            new_head = (head_x, head_y)

        # Check for collisions
        if not (0 <= new_head[0] < self.game_size) or not (0 <= new_head[1] < self.game_size):
            await self.end_game("Game Over! You hit the wall.")
            return
        if new_head in self.snake:
            await self.end_game("Game Over! You ran into yourself.")
            return

        # Move the snake
        self.snake.insert(0, new_head)

        # Check for food consumption
        if new_head == self.food:
            while True:
                self.food = (random.randint(0, self.game_size - 1), random.randint(0, self.game_size - 1))
                if self.food not in self.snake:
                    break
        else:
            self.snake.pop()

        # Update the game board
        board = [['<:grass:1298840763756580984>' for _ in range(self.game_size)] for _ in range(self.game_size)]
        for idx, pos in enumerate(self.snake):
            x, y = pos
            if idx == 0:
                # Head
                emoji_name = f'head_{self.direction}'
                board[y][x] = str(get_emoji(self.bot, self.emojis[emoji_name]))
            elif idx == len(self.snake) - 1:
                # Tail
                tail_direction = self.get_tail_direction()
                emoji_name = f'tail_{tail_direction}'
                board[y][x] = str(get_emoji(self.bot, self.emojis[emoji_name]))
            else:
                # Body
                prev_pos = self.snake[idx - 1]
                curr_pos = pos
                next_pos = self.snake[idx + 1]
                body_emoji = self.get_body_emoji(prev_pos, curr_pos, next_pos)
                board[y][x] = str(get_emoji(self.bot, self.emojis[body_emoji]))

        # Place the food
        fx, fy = self.food
        board[fy][fx] = '<:apple:1298854301283782657>'

        # Convert board to string and update the embed
        board_str = '\n'.join(''.join(row) for row in board)
        embed = Embed(title="Snake Game", description=board_str)
        await self.message.edit(embed=embed, view=self)

    async def end_game(self, message):
        self.game_over = True
        self.auto_move_task.cancel()
        await self.message.edit(content=message, view=None)
        self.stop()

    async def on_timeout(self):
        if not self.game_over:
            self.auto_move_task.cancel()
            await self.message.edit(content="Game Over! Time's up.", view=None)
            self.stop()

    def get_tail_direction(self):
        if len(self.snake) < 2:
            return self.direction  # Default to current direction
        tail = self.snake[-1]
        before_tail = self.snake[-2]
        dx = before_tail[0] - tail[0]
        dy = before_tail[1] - tail[1]
        if dx == 1:
            return 'left'
        elif dx == -1:
            return 'right'
        elif dy == 1:
            return 'up'
        elif dy == -1:
            return 'down'
        return self.direction  # Fallback

    def get_body_emoji(self, prev_pos, curr_pos, next_pos):
        # Calculate movement directions from current to previous and current to next
        dx_prev = prev_pos[0] - curr_pos[0]
        dy_prev = prev_pos[1] - curr_pos[1]
        dx_next = next_pos[0] - curr_pos[0]
        dy_next = next_pos[1] - curr_pos[1]

        # Map deltas to directions
        dir_map = {
            (0, -1): 'up',
            (0, 1): 'down',
            (-1, 0): 'left',
            (1, 0): 'right',
        }

        dir_prev = dir_map.get((dx_prev, dy_prev))
        dir_next = dir_map.get((dx_next, dy_next))

        if dir_prev is None or dir_next is None:
            # Invalid movement, default to horizontal
            return 'body_horizontal'

        # Recognize straight segments even if moving in opposite directions
        if (dir_prev in ['up', 'down'] and dir_next in ['up', 'down']):
            return 'body_vertical'
        elif (dir_prev in ['left', 'right'] and dir_next in ['left', 'right']):
            return 'body_horizontal'

        # Corrected Turn Mapping
        turn_map = {
            ('up', 'right'): 'body_topright',
            ('right', 'up'): 'body_topright',
            ('up', 'left'): 'body_topleft',
            ('left', 'up'): 'body_topleft',
            ('down', 'right'): 'body_bottomright',
            ('right', 'down'): 'body_bottomright',
            ('down', 'left'): 'body_bottomleft',
            ('left', 'down'): 'body_bottomleft',
        }

        emoji_name = turn_map.get((dir_prev, dir_next))
        if emoji_name:
            return emoji_name
        else:
            # If the turn is not in the map, default to horizontal
            return 'body_horizontal'

class SnakeGame(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="snake", description="Play the snake game")
    async def snake(self, interaction: Interaction):
        await interaction.response.defer()

        # Initialize the game
        game_size = 10
        mid_point = game_size // 2
        snake = [(mid_point, mid_point)]
        direction = 'up'
        food = (random.randint(0, game_size - 1), random.randint(0, game_size - 1))
        while food == snake[0]:
            food = (random.randint(0, game_size - 1), random.randint(0, game_size - 1))

        # Create the initial game board
        board = [['<:grass:1298840763756580984>' for _ in range(game_size)] for _ in range(game_size)]
        x, y = snake[0]
        # Note: In initial state snake is just head so head_{direction} is correct
        emoji = emojis[f'head_{direction}']
        # get_emoji might fail if bot not ready or emojis not found, but we cast to str
        # We need to ensure get_emoji returns something valid or handle None
        
        # We need bot instance to get emoji
        
        board[y][x] = str(get_emoji(self.bot, emoji) or "🐍")
        
        fx, fy = food
        board[fy][fx] = '<:apple:1298854301283782657>'
        board_str = '\n'.join(''.join(row) for row in board)
        embed = Embed(title="Snake Game", description=board_str)

        # Send the initial game message
        message = await interaction.followup.send(embed=embed)

        # Start the game with movement buttons and automatic movement
        view = SnakeGameView(self.bot, snake, food, direction, game_size, interaction.user, message)
        await message.edit(view=view)

async def setup(bot):
    await bot.add_cog(SnakeGame(bot))
