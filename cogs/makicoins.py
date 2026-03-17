import asyncio
import datetime
import random
from typing import Optional, Tuple

import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

ADMIN_USER_ID = 339513008835395587

class CoinBalance(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db_path = "data/maki.db"
        self.db_lock = asyncio.Lock()
        self.db: aiosqlite.Connection = None

    async def cog_load(self):
        await self.init_db()

    async def init_db(self) -> None:
        # Open a shared connection in WAL mode
        self.db = await aiosqlite.connect(self.db_path, timeout=5)
        await self.db.execute("PRAGMA journal_mode=WAL;")
        # Create tables
        await self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS coins (
                user_id INTEGER PRIMARY KEY,
                balance INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        await self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS daily (
                user_id INTEGER PRIMARY KEY,
                last_claimed TEXT,
                streak INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        await self.db.commit()

    async def cog_unload(self):
        if self.db:
            await self.db.close()

    async def get_balance(self, user_id: int) -> int:
        async with self.db_lock:
            async with self.db.execute(
                "SELECT balance FROM coins WHERE user_id = ?", (user_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return row[0] if row else 0

    async def update_balance(self, user_id: int, amount: int) -> None:
        async with self.db_lock:
            await self.db.execute(
                "INSERT INTO coins (user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?",
                (user_id, amount, amount)
            )
            await self.db.commit()

    async def add_to_admin_balance(self, amount: int) -> None:
        if amount > 0:
            await self.update_balance(ADMIN_USER_ID, amount)

    async def apply_interest(self, user_id: int, rate: float = 0.001) -> int:
        balance = await self.get_balance(user_id)
        interest = int(round(balance * rate))
        if interest > 0:
            await self.update_balance(user_id, interest)
        return interest

    async def get_daily_streak(self, user_id: int) -> Tuple[Optional[str], int]:
        async with self.db_lock:
            async with self.db.execute(
                "SELECT last_claimed, streak FROM daily WHERE user_id = ?", (user_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return (row[0], row[1]) if row else (None, 0)

    async def update_daily_streak(self, user_id: int):
        last_claimed, streak = await self.get_daily_streak(user_id)
        now = datetime.datetime.now(datetime.timezone.utc)

        if last_claimed:
            prev = datetime.datetime.fromisoformat(last_claimed).replace(tzinfo=datetime.timezone.utc)
            elapsed = (now - prev).total_seconds()

            if elapsed > 36 * 3600:
                streak = 1
            elif elapsed >= 12 * 3600:
                streak += 1
            else:
                return None, None, None
        else:
            streak = 1

        reward = 400 + (min(streak, 5) - 1) * 80
        interest_earned = await self.apply_interest(user_id)

        # Update daily and coins in one transaction
        async with self.db_lock:
            await self.db.execute(
                "INSERT INTO daily (user_id, last_claimed, streak) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET last_claimed = ?, streak = ?",
                (user_id, now.isoformat(), streak, now.isoformat(), streak)
            )
            await self.db.execute(
                "INSERT INTO coins (user_id, balance) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?",
                (user_id, reward, reward)
            )
            await self.db.commit()

        return reward, streak, interest_earned

    @app_commands.command(name="avatar", description="Display a user's avatar")
    @app_commands.describe(user="The user whose avatar to display")
    async def avatar(self, interaction: discord.Interaction, user: discord.Member = None):
        user = user or interaction.user
        embed = discord.Embed(
            title=f"{user.name}'s Avatar",
            color=0xF21D1D,
            timestamp=discord.utils.utcnow()
        )
        embed.set_image(url=user.display_avatar.with_size(1024).url)
        await interaction.response.send_message(embed=embed)

    # Credits Group
    credits_group = app_commands.Group(name="credits", description="Manage your credits.")

    @credits_group.command(name="daily", description="Claim your credits reward every 12 hours.")
    async def daily(self, interaction: discord.Interaction):
        reward, streak, interest_earned = await self.update_daily_streak(interaction.user.id)
        if reward is None:
            last_claimed, _ = await self.get_daily_streak(interaction.user.id)
            next_time = datetime.datetime.fromisoformat(last_claimed).replace(tzinfo=datetime.timezone.utc) + datetime.timedelta(hours=12)
            await interaction.response.send_message(
                f":hourglass: On cooldown—try again <t:{int(next_time.timestamp())}:R>.",
                ephemeral=True
            )
            return

        displayed = "🔴" * min(streak, 5)
        if streak > 5:
            displayed += f" **(+{streak - 5})**"

        embed = discord.Embed(
            title="Reward Claimed",
            description=f"+{reward:,} credits (Reward)\n+{interest_earned:,} credits (Interest)",
            color=0xF21D1D,
            timestamp=discord.utils.utcnow()
        )
        embed.set_author(name=interaction.user.name, icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="Streak", value=displayed, inline=False)
        await interaction.response.send_message(embed=embed)

    @credits_group.command(name="balance", description="Check your balance or another user's balance.")
    @app_commands.describe(user="The user to check balance for")
    async def balance(self, interaction: discord.Interaction, user: discord.Member = None):
        user = user or interaction.user
        balance = await self.get_balance(user.id)
        embed = discord.Embed(
            title="Balance",
            description=(
                f"You have {balance:,} credits" if user == interaction.user
                else f"{user.name} has {balance:,} credits"
            ),
            color=0xF21D1D,
            timestamp=discord.utils.utcnow()
        )
        embed.set_author(name=user.name, icon_url=user.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    @credits_group.command(name="give", description="Transfer credits to another user.")
    @app_commands.describe(user="The user to transfer credits to", amount="Amount to transfer")
    async def give(self, interaction: discord.Interaction, user: discord.Member, amount: int):
        if amount <= 0:
            return await interaction.response.send_message("Amount must be positive.", ephemeral=True)

        balance = await self.get_balance(interaction.user.id)
        if amount > balance:
            return await interaction.response.send_message("Not enough credits.", ephemeral=True)

        await self.update_balance(interaction.user.id, -amount)
        await self.update_balance(user.id, amount)

        await interaction.response.send_message(
            f":money_with_wings: **| {interaction.user.mention} gave {amount:,} credits to {user.mention}!**"
        )

    # Gamble Group
    gamble_group = app_commands.Group(name="gamble", description="Gamble your credits.")

    @gamble_group.command(name="all", description="Gamble all your credits at once.")
    @app_commands.describe(multiplier="Risk multiplier (must be > 1)")
    async def allin(self, interaction: discord.Interaction, multiplier: float):
        await interaction.response.defer()
        if multiplier <= 1:
            return await interaction.followup.send("Multiplier must be greater than 1.", ephemeral=True)

        balance = await self.get_balance(interaction.user.id)
        if balance <= 0:
            return await interaction.followup.send("You have no credits!", ephemeral=True)

        await self.update_balance(interaction.user.id, -balance)

        if random.random() < 1 / multiplier:
            winnings = int(balance * multiplier)
            await self.update_balance(interaction.user.id, winnings)
            desc = f"🎉 Jackpot!**\n\nYou won {winnings:,} :money_with_wings:!"
        else:
            await self.add_to_admin_balance(balance)
            desc = "😞 You lost everything. :money_with_wings:"

        embed = discord.Embed(
            title="All-in Gamble",
            description=desc,
            color=0xF21D1D,
            timestamp=discord.utils.utcnow()
        )
        embed.set_author(name=interaction.user.name, icon_url=interaction.user.display_avatar.url)
        await interaction.edit_original_response(content="", embed=embed)

    @gamble_group.command(name="coin", description="Flip a coin: heads or tails!")
    @app_commands.describe(choice="Pick heads or tails", bet="Amount to wager")
    @app_commands.choices(choice=[
        app_commands.Choice(name="Heads", value="heads"),
        app_commands.Choice(name="Tails", value="tails")
    ])
    async def coin(self,
                   interaction: discord.Interaction,
                   choice: app_commands.Choice[str],
                   bet: int):
        await interaction.response.defer()
        
        balance = await self.get_balance(interaction.user.id)
        if bet > balance:
            return await interaction.followup.send("Not enough credits.", ephemeral=True)
        if bet < 1:
             return await interaction.followup.send("Bet must be positive.", ephemeral=True)

        await self.update_balance(interaction.user.id, -bet)
        outcome = random.choice(["heads", "tails"])

        if choice.value == outcome:
            winnings = bet * 2
            await self.update_balance(interaction.user.id, winnings)
            desc = f"🎉 You won {winnings:,} credits!"
        else:
            await self.add_to_admin_balance(bet)
            desc = f"😞 You lost your {bet:,} credits."

        embed = discord.Embed(
            title=f"Coin Flip: {outcome.capitalize()}!",
            description=desc,
            color=0xF21D1D,
            timestamp=discord.utils.utcnow()
        )
        embed.set_author(name=interaction.user.name, icon_url=interaction.user.display_avatar.url)
        await interaction.edit_original_response(content="", embed=embed)

async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CoinBalance(bot))
