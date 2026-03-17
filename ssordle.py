import random
import nextcord
from nextcord.ext import commands
from nextcord.ui import View, button
from nextcord import ButtonStyle
from nextcord.ui import Modal, TextInput
from nextcord import Interaction
from data import ITEMS

def choose_item():
    return random.choice(ITEMS)

def check_guess(guess_name, correct_item):
    # Find the guessed item in ITEMS
    guessed_item = next((item for item in ITEMS if item['name'].lower() == guess_name.lower()), None)
    if not guessed_item:
        return None  # Guess not found

    feedback = {}
    attributes = ['type', 'rank', 'origin', 'affinity']
    for attr in attributes:
        if guessed_item[attr] == correct_item[attr]:
            feedback[attr] = '✅'  # Correct
        else:
            feedback[attr] = f'❌ ({guessed_item[attr]})'
    return feedback

class GuessModal(Modal):
    def __init__(self, game_view):
        super().__init__(title="Enter Your Guess")
        self.game_view = game_view

        self.guess_input = TextInput(
            label="Your Guess",
            placeholder="Enter the name of the item",
            required=True,
            max_length=50,
        )
        self.add_item(self.guess_input)

    async def callback(self, interaction: Interaction):
        guess = self.guess_input.value
        game = self.game_view.game

        feedback = check_guess(guess, game['correct_item'])
        if feedback is None:
            await interaction.response.send_message(
                f"❗ Item '{guess}' not found. Please try again.",
                ephemeral=True
            )
            return

        game['attempts'] -= 1
        game['guesses'].append({'name': guess, 'feedback': feedback})

        if guess.lower() == game['correct_item']['name'].lower():
            del self.game_view.active_games[interaction.user.id]
            await interaction.response.edit_message(
                content=f"🎉 **Correct!** The item was **{game['correct_item']['name']}**.",
                view=None
            )
        elif game['attempts'] == 0:
            del self.game_view.active_games[interaction.user.id]
            await interaction.response.edit_message(
                content=f"💀 **Game Over!** The item was **{game['correct_item']['name']}**.",
                view=None
            )
        else:
            await interaction.response.edit_message(
                content=None,
                embed=self.game_view.format_feedback(),
                view=self.game_view
            )


class GameView(View):
    def __init__(self, user_id, game, active_games):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.game = game
        self.active_games = active_games

    @button(label="Make a Guess", style=ButtonStyle.primary)
    async def make_guess(self, button, interaction: Interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This is not your game!", ephemeral=True)
            return
        modal = GuessModal(self)
        await interaction.response.send_modal(modal)

    def format_feedback(self):
        embed = nextcord.Embed(title="Your Guesses")
        for guess in self.game['guesses']:
            description = ''
            for attr, result in guess['feedback'].items():
                description += f"{attr.capitalize()}: {result}\n"
            embed.add_field(name=guess['name'], value=description, inline=False)
        embed.set_footer(text=f"Attempts left: {self.game['attempts']}")
        return embed



class SSordle(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
    @nextcord.slash_command(name='ssordle', description='Start a game of Shadow Slave')
    async def start(self, interaction: Interaction):
        correct_item = choose_item()
        game = {
            'correct_item': correct_item,
            'attempts': 6,
            'guesses': []
        }
        if not hasattr(self.bot, 'active_games'):
            self.bot.active_games = {}
        self.bot.active_games[interaction.user.id] = game

        view = GameView(user_id=interaction.user.id, game=game, active_games=self.bot.active_games)
        await interaction.response.send_message(
            '🕹️ **Game Started!** You have 6 attempts to guess the item.',
            view=view
        )    
    @nextcord.slash_command(name="hint", description="Get a hint for your current game")
    async def hint(self, interaction: Interaction):
        game = self.bot.active_games.get(interaction.user.id)
        if not game:
            await interaction.response.send_message("You don't have an active game. Use `/ssordle` to begin.", ephemeral=True)
            return
        # Provide a hint, e.g., reveal one of the attributes
        hint_attr = random.choice(['type', 'rank', 'origin', 'affinity'])
        hint_value = game['correct_item'][hint_attr]
        await interaction.response.send_message(f"🔍 Hint: The item's **{hint_attr}** is **{hint_value}**.", ephemeral=True)

def setup(bot):
    bot.add_cog(SSordle(bot))