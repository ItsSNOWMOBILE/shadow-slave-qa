import nextcord
from nextcord.ext import commands
from nextcord import Interaction, SlashOption, ButtonStyle
from nextcord.ui import Button, View
import random
import asyncio

# Grid size (rows and columns)
GRID_SIZE = 8

# Custom emoji mappings
EMOJIS = {
    'empty': '⬛',
    'head_down': '<:head_down:1298836769164365874>',
    'head_left': '<:head_left:1298836770162610308>',
    'head_right': '<:head_right:1298836801892646982>',
    'head_up': '<:head_up:1298836700382101505>',
    'body_vertical': '<:body_vertical:1298836767947882506>',
    'body_topright': '<:body_topright:1298836766899572807>',
    'body_topleft': '<:body_topleft:1298836765368516681>',
    'body_horizontal': '<:body_horizontal:1298836764902817864>',
    'body_bottomright': '<:body_bottomright:1298836763464437803>',
    'body_bottomleft': '<:body_bottomleft:1298836761966805055>',
    'tail_up': '<:tail_up:1298836833303658537>',
    'tail_right': '<:tail_right:1298836832057823325>',
    'tail_left': '<:tail_left:1298836835719581736>',
    'tail_down': '<:tail_down:1298836834381463573>',
    'food': '🍎',
}

# Directions (row, col) deltas
DIRECTIONS = {
    'up': (-1, 0),
    'down': (1, 0),
    'left': (0, -1),
    'right': (0, 1)
}

# Snake game class
class SnakeGame:
    def __init__(self, player):
        self.grid = [['⬛' for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]
        self.snake = [(GRID_SIZE // 2, GRID_SIZE // 2)]
        self.grid[self.snake[0][0]][self.snake[0][1]] = EMOJIS['head_right']
        self.direction = 'right'
        self.food = self.spawn_food()
        self.alive = True
        self.player = player
    
    def spawn_food(self):
        while True:
            food_pos = (random.randint(0, GRID_SIZE - 1), random.randint(0, GRID_SIZE - 1))
            if food_pos not in self.snake:
                self.grid[food_pos[0]][food_pos[1]] = EMOJIS['food']
                return food_pos
    
    def move_snake(self):
        if not self.alive:
            return
        
        head = self.snake[0]
        direction_delta = DIRECTIONS[self.direction]
        new_head = (head[0] + direction_delta[0], head[1] + direction_delta[1])
        
        if (not 0 <= new_head[0] < GRID_SIZE or
            not 0 <= new_head[1] < GRID_SIZE or
            new_head in self.snake):
            self.alive = False
            return
        
        self.snake.insert(0, new_head)
        
        if new_head == self.food:
            self.food = self.spawn_food()  # Spawn new food
        else:
            tail = self.snake.pop()  # Remove the tail if no food eaten
            self.grid[tail[0]][tail[1]] = EMOJIS['empty']
        
        self.grid[new_head[0]][new_head[1]] = EMOJIS['head_' + self.direction]
    
    def render(self):
        return '\n'.join(''.join(row) for row in self.grid)


# Button View for controlling snake direction
class SnakeControlView(View):
    def __init__(self, game, message):
        super().__init__(timeout=None)
        self.game = game
        self.message = message

    @nextcord.ui.button(label="⬆️", style=ButtonStyle.primary, row=0)
    async def up_button(self, button: Button, interaction: Interaction):
        self.game.direction = 'up'
        await self.update_game(interaction)

    @nextcord.ui.button(label="⬅️", style=ButtonStyle.primary, row=1)
    async def left_button(self, button: Button, interaction: Interaction):
        self.game.direction = 'left'
        await self.update_game(interaction)

    @nextcord.ui.button(label="➡️", style=ButtonStyle.primary, row=1)
    async def right_button(self, button: Button, interaction: Interaction):
        self.game.direction = 'right'
        await self.update_game(interaction)

    @nextcord.ui.button(label="⬇️", style=ButtonStyle.primary, row=2)
    async def down_button(self, button: Button, interaction: Interaction):
        self.game.direction = 'down'
        await self.update_game(interaction)

    async def update_game(self, interaction):
        self.game.move_snake()
        if self.game.alive:
            await self.message.edit(content=f"{interaction.user.mention}\n{self.game.render()}", view=self)
        else:
            await self.message.edit(content=f"Game Over, {interaction.user.mention}!", view=None)


# Cog for the Snake game
class SnakeGameCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
    
    @nextcord.slash_command(name="snake", description="Start a Snake game")
    async def snake(self, interaction: Interaction):
        player = interaction.user.id
        game = SnakeGame(player)
        
        # Send the initial game grid
        message = await interaction.send(f"{interaction.user.mention}\n{game.render()}", ephemeral=False)
        
        # Attach the control view (buttons) to the message
        view = SnakeControlView(game, message)
        await message.edit(view=view)


# Setup function to add the cog to the bot
def setup(bot):
    bot.add_cog(SnakeGameCog(bot))

