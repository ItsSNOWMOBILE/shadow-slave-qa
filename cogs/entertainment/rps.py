import discord
from discord.ext import commands
from discord.ui import LayoutView, Container, TextDisplay, ActionRow, Button, Section
from discord import ui, Interaction, app_commands, ButtonStyle

class RPSLayout(LayoutView):
    def __init__(self, challenger, opponent, best_of):
        super().__init__(timeout=180)
        self.challenger = challenger
        self.opponent = opponent
        self.best_of = best_of
        self.challenger_score = 0
        self.opponent_score = 0
        self.rounds_played = 0
        self.round_history = []
        
        self.challenger_choice = None
        self.opponent_choice = None
        
        self.winner = None
        
        self.update_content()
        
    def update_content(self):
        self.clear_items()
        
        # Color based on game state (or neutral)
        color = discord.Color.blue()
        if self.winner:
            color = discord.Color.gold()
            
        container = Container(accent_color=color)
        
        # Header
        status = f"Round {self.rounds_played + 1} / {self.best_of}"
        if self.winner:
            status = f"Game Over - {self.winner.display_name} Wins!"
            
        container.add_item(TextDisplay(f"# Rock Paper Scissors\n**{status}**"))
        
        # Scores & Status Buttons
        
        # Challenger
        c_ready = bool(self.challenger_choice)
        c_lbl = "Ready" if c_ready else "Waiting..."
        c_style = ButtonStyle.success if c_ready else ButtonStyle.secondary
        
        if self.winner:
            c_lbl = "Winner" if self.winner == self.challenger else "Loser"
            c_style = ButtonStyle.success if self.winner == self.challenger else ButtonStyle.danger
            
        c_btn = Button(label=c_lbl, style=c_style, disabled=True)
        container.add_item(Section(f"### 🤺 {self.challenger.display_name}\nScore: **{self.challenger_score}**", accessory=c_btn))
        
        # Opponent
        o_ready = bool(self.opponent_choice)
        o_lbl = "Ready" if o_ready else "Waiting..."
        o_style = ButtonStyle.success if o_ready else ButtonStyle.secondary
        
        if self.winner:
             o_lbl = "Winner" if self.winner == self.opponent else "Loser"
             o_style = ButtonStyle.success if self.winner == self.opponent else ButtonStyle.danger
             
        o_btn = Button(label=o_lbl, style=o_style, disabled=True)
        container.add_item(Section(f"### 🛡️ {self.opponent.display_name}\nScore: **{self.opponent_score}**", accessory=o_btn))
        
        # History
        if self.round_history:
            history_text = "\n".join(self.round_history[-3:]) # Last 3
            container.add_item(TextDisplay(f"### 📜 Recent Rounds\n{history_text}"))

        # Controls
        if not self.winner:
            row = ActionRow()
            
            # Rock
            b_rock = Button(label="Rock", style=ButtonStyle.primary, emoji="🪨")
            b_rock.callback = self.make_choice_cb("Rock")
            row.add_item(b_rock)
            
            # Paper
            b_paper = Button(label="Paper", style=ButtonStyle.primary, emoji="📄")
            b_paper.callback = self.make_choice_cb("Paper")
            row.add_item(b_paper)
            
            # Scissors
            b_scissors = Button(label="Scissors", style=ButtonStyle.primary, emoji="✂️")
            b_scissors.callback = self.make_choice_cb("Scissors")
            row.add_item(b_scissors)
            
            container.add_item(row)
            
        self.add_item(container)

    def make_choice_cb(self, choice):
        async def callback(interaction: Interaction):
            if interaction.user == self.challenger:
                self.challenger_choice = choice
            elif interaction.user == self.opponent:
                self.opponent_choice = choice
            else:
                return await interaction.response.send_message("Not your game!", ephemeral=True)
            
            # Check Round
            if self.challenger_choice and self.opponent_choice:
                await self.resolve_round(interaction)
            else:
                self.update_content()
                await interaction.response.edit_message(view=self)
                # Maybe ephemeral confirm?
                await interaction.followup.send(f"You chose {choice}.", ephemeral=True)
                
        return callback

    async def resolve_round(self, interaction: Interaction):
        c_choice = self.challenger_choice
        o_choice = self.opponent_choice
        
        result_str = f"{c_choice} vs {o_choice}: "
        winner_round = None
        
        if c_choice == o_choice:
            result_str += "Draw!"
        elif (c_choice == "Rock" and o_choice == "Scissors") or \
             (c_choice == "Paper" and o_choice == "Rock") or \
             (c_choice == "Scissors" and o_choice == "Paper"):
            self.challenger_score += 1
            result_str += f"{self.challenger.display_name} wins round!"
        else:
            self.opponent_score += 1
            result_str += f"{self.opponent.display_name} wins round!"
            
        self.round_history.append(result_str)
        self.rounds_played += 1
        self.challenger_choice = None
        self.opponent_choice = None
        
        # Check Game Winner
        threshold = self.best_of // 2 + 1
        if self.challenger_score >= threshold:
            self.winner = self.challenger
        elif self.opponent_score >= threshold:
            self.winner = self.opponent
            
        self.update_content()
        await interaction.response.edit_message(view=self)

class RPSCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot


    @app_commands.command(name="suggest", description="Submit a suggestion to the bot developer")
    async def suggest(self, interaction: Interaction, suggestion: str):
        # Get the suggestion channel
        suggestion_channel = self.bot.get_channel(1299530897015439370)
        
        if suggestion_channel is None:
            await interaction.response.send_message("Suggestion channel is not configured properly.", ephemeral=True)
            return

        # Create an embed for the suggestion
        embed = discord.Embed(
            title="New Suggestion",
            description=suggestion,
            color=discord.Color.blue()
        )
        embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)

        # Send the embed to the suggestion channel
        await suggestion_channel.send(embed=embed)
        await interaction.response.send_message("Thank you for your suggestion! It has been submitted.", ephemeral=True)

    @app_commands.command(name="rps", description="Challenge someone to a Rock-Paper-Scissors game")
    @app_commands.describe(opponent="Challenge user", best_of="Rounds (3/5/7)")
    async def rps(
        self,
        interaction: Interaction,
        opponent: discord.Member,
        best_of: int = 3
    ):
        if best_of not in [3, 5, 7]:
             return await interaction.response.send_message("Best of must be 3, 5, or 7.", ephemeral=True)
        
        if opponent == interaction.user:
            await interaction.response.send_message("You cannot challenge yourself!", ephemeral=True)
            return

        if opponent.bot:
            await interaction.response.send_message("You cannot challenge a bot!", ephemeral=True)
            return

        view = RPSLayout(interaction.user, opponent, best_of)
        await interaction.response.send_message(view=view)

async def setup(bot):
    await bot.add_cog(RPSCog(bot))
