import discord
from discord.ext import commands
from discord import ui, Interaction, app_commands

# This class represents a Tic-Tac-Toe game board
class TicTacToe(ui.View):
    def __init__(self, player1, player2):
        super().__init__(timeout=600)
        self.current_turn = player1  # Player1 starts first
        self.player1 = player1
        self.player2 = player2
        self.board = [["" for _ in range(3)] for _ in range(3)]  # 3x3 board
        self.turn_symbol = {player1: "X", player2: "O"}
        self.game_over = False

    # Method to check if there's a win or tie
    def check_win(self):
        # Rows, columns and diagonals to check for a win
        win_conditions = [
            [self.board[0][0], self.board[0][1], self.board[0][2]],
            [self.board[1][0], self.board[1][1], self.board[1][2]],
            [self.board[2][0], self.board[2][1], self.board[2][2]],
            [self.board[0][0], self.board[1][0], self.board[2][0]],
            [self.board[0][1], self.board[1][1], self.board[2][1]],
            [self.board[0][2], self.board[1][2], self.board[2][2]],
            [self.board[0][0], self.board[1][1], self.board[2][2]],
            [self.board[0][2], self.board[1][1], self.board[2][0]],
        ]
        # Check for a win
        for line in win_conditions:
            if line[0] and line[0] == line[1] == line[2]:
                return line[0]
        # Check for a tie
        if all(self.board[i][j] for i in range(3) for j in range(3)):
            return "Tie"
        return None

    # Button press handler for each grid cell
    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=0)
    async def button_0(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 0, 0, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=0)
    async def button_1(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 0, 1, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=0)
    async def button_2(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 0, 2, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=1)
    async def button_3(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 1, 0, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=1)
    async def button_4(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 1, 1, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=1)
    async def button_5(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 1, 2, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=2)
    async def button_6(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 2, 0, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=2)
    async def button_7(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 2, 1, button)

    @ui.button(label="\u200b", style=discord.ButtonStyle.secondary, row=2)
    async def button_8(self, interaction: Interaction, button: ui.Button):
        await self.make_move(interaction, 2, 2, button)

    # Handles each player's move
    async def make_move(self, interaction: Interaction, row: int, col: int, button: ui.Button):
        # Ensure only the two players can make moves
        if interaction.user not in [self.player1, self.player2]:
            await interaction.response.send_message("You are not part of this game!", ephemeral=True)
            return

        # Ensure it's the correct player's turn
        if interaction.user != self.current_turn:
            await interaction.response.send_message(f"It is not your turn!", ephemeral=True)
            return

        # Prevent moves on already marked spaces
        if self.board[row][col]:
            await interaction.response.send_message(f"This spot is already taken!", ephemeral=True)
            return

        # Mark the board and update button
        self.board[row][col] = self.turn_symbol[self.current_turn]
        button.label = self.turn_symbol[self.current_turn]
        button.disabled = True

        # Check if there's a win or a tie
        result = self.check_win()
        if result:
            self.disable_all_buttons()
            if result == "Tie":
                await interaction.response.edit_message(content="It's a tie!", view=self)
            else:
                await interaction.response.edit_message(content=f"{self.current_turn.mention} ({self.turn_symbol[self.current_turn]}) wins!", view=self)
            return

        # Switch turns
        self.current_turn = self.player2 if self.current_turn == self.player1 else self.player1
        await interaction.response.edit_message(content=f"It's {self.current_turn.mention}'s turn ({self.turn_symbol[self.current_turn]})", view=self)

    # Disable all buttons when the game is over
    def disable_all_buttons(self):
        for child in self.children:
            if isinstance(child, ui.Button):
                child.disabled = True

# The bot command to start the Tic-Tac-Toe game
class TicTacToeCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="tto", description="Start a Tic-Tac-Toe game with a friend!")
    async def tic_tac_toe(self, interaction: Interaction, opponent: discord.Member):
        if opponent == interaction.user:
            await interaction.response.send_message("You cannot play against yourself!", ephemeral=True)
            return
        
        if opponent.bot:
            await interaction.response.send_message("You cannot play against a bot!", ephemeral=True)
            return

        view = TicTacToe(interaction.user, opponent)
        await interaction.response.send_message(f"Tic-Tac-Toe! {interaction.user.mention} (X) vs {opponent.mention} (O)\nIt's {interaction.user.mention}'s turn (X).", view=view)

# Load the cog in the main bot file
async def setup(bot):
    await bot.add_cog(TicTacToeCog(bot))
