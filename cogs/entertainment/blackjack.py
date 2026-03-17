import discord
from discord.ext import commands
import aiosqlite
import random
import asyncio
import datetime
from typing import Optional, Dict, List, Tuple, Any
from discord import app_commands, ButtonStyle, Interaction
from discord.ui import LayoutView, Container, Section, TextDisplay, ActionRow, Button

from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

ADMIN_USER_ID = config.get("owner_id", 339513008835395587)
DB_PATH = config.get("economy_db_path", "data/maki.db")
CARD_BACK = "<:cardback:1363998911534207066>"

# Card Emojis
CARDS = {
    "hearts": {
        "2": "<:hearts2:1342869203841056840>", "3": "<:hearts3:1342869205154005002>", "4": "<:hearts4:1342869206093267026>",
        "5": "<:hearts5:1342869207141978132>", "6": "<:hearts6:1342869208026976338>", "7": "<:hearts7:1342869208723226756>",
        "8": "<:hearts8:1342869210279444612>", "9": "<:hearts9:1342869211390808064>", "10": "<:hearts10:1342869212506488903>",
        "J": "<:heartsj:1342869213513252935>", "Q": "<:heartsq:1342869214272421890>", "K": "<:heartsk:1342869215438176339>",
        "A": "<:heartsa:1342869216042418187>", "S": "<:heartss:1342869217472417802>"
    },
    "diamonds": {
        "2": "<:diamonds2:1342869382484983889>", "3": "<:diamonds3:1342869383990480948>", "4": "<:diamonds4:1342869385244577885>",
        "5": "<:diamonds5:1342869386427371651>", "6": "<:diamonds6:1342869387652235274>", "7": "<:diamonds7:1342869388474323080>",
        "8": "<:diamonds8:1342869390105772102>", "9": "<:diamonds9:1342869391586492517>", "10": "<:diamonds10:1342869392836399166>",
        "J": "<:diamondsj:1342869394199679076>", "Q": "<:diamondsq:1342869395373822074>", "K": "<:diamondsk:1342869396531581010>",
        "A": "<:diamondsa:1342869398293053450>", "S": "<:diamondss:1342869399660527646>"
    },
    "clubs": {
        "2": "<:clubs2:1342869480090632204>", "3": "<:clubs3:1342869482212954162>", "4": "<:clubs4:1342869483538354176>",
        "5": "<:clubs5:1342869485756878908>", "6": "<:clubs6:1342869486923157580>", "7": "<:clubs7:1342869488860790785>",
        "8": "<:clubs8:1342869490471534602>", "9": "<:clubs9:1342869491914117172>", "10": "<:clubs10:1342869492946047159>",
        "J": "<:clubsj:1342869494564913185>", "Q": "<:clubsq:1342869496242765855>", "K": "<:clubsk:1342869497496735794>",
        "A": "<:clubsa:1342869498746638427>", "S": "<:clubss:1342869499900199004>"
    },
    "spades": {
        "2": "<:spades2:1342869710890336266>", "3": "<:spades3:1342869712190701668>", "4": "<:spades4:1342869713457250396>",
        "5": "<:spades5:1342869715147817013>", "6": "<:spades6:1342869716393394201>", "7": "<:spades7:1342869717378924680>",
        "8": "<:spades8:1342869719136342066>", "9": "<:spades9:1342869720407212125>", "10": "<:spades10:1342869721627758722>",
        "J": "<:spadesj:1342869723167326248>", "Q": "<:spadesq:1342869724618293268>", "K": "<:spadesk:1342869726266654720>",
        "A": "<:spadesa:1342869727684595795>", "S": "<:spadess:1342869729500725330>"
    }
}

# ────────────────────────────────────────────────────────────────────────────────
# Game Logic Helpers
# ────────────────────────────────────────────────────────────────────────────────

def create_deck() -> List[Tuple[str, str]]:
    ranks = ["A", "K", "Q", "J", "10", "9", "8", "7", "6", "5", "4", "3", "2"]
    suits = ["hearts", "diamonds", "clubs", "spades"]
    deck = [(s, r) for s in suits for r in ranks]
    random.shuffle(deck)
    return deck

def calculate_hand_value(hand: List[Tuple[str, str]]) -> int:
    total = 0
    aces = 0
    for suit, rank in hand:
        if rank.isdigit():
            total += int(rank)
        elif rank in ["K", "Q", "J"]:
            total += 10
        elif rank == "A":
            aces += 1
            total += 11
    while total > 21 and aces > 0:
        total -= 10
        aces -= 1
    return total

def check_perfect_pair(hand: List[Tuple[str, str]]) -> Optional[str]:
    if len(hand) < 2: return None
    (suit1, rank1), (suit2, rank2) = hand[0], hand[1]
    
    if rank1 != rank2: return None
    if suit1 == suit2: return "perfect"
    
    color1 = "red" if suit1 in ["hearts", "diamonds"] else "black"
    color2 = "red" if suit2 in ["hearts", "diamonds"] else "black"
    return "colored" if color1 == color2 else "mixed"

def format_card(card: Tuple[str, str]) -> str:
    suit, rank = card
    return CARDS[suit][rank]

# ────────────────────────────────────────────────────────────────────────────────
# UI & Views
# ────────────────────────────────────────────────────────────────────────────────

class BlackjackLayout(LayoutView):
    def __init__(self, cog, user_id: int, channel_id: int, game_data: Dict):
        super().__init__(timeout=180)
        self.cog = cog
        self.user_id = user_id
        self.channel_id = channel_id
        self.game_key = f"{user_id}_{channel_id}"
        self.game_data = game_data
        
        self.update_content()
        
    def update_content(self):
        self.clear_items()
        
        # Determine Color based on state
        color = discord.Color.gold()
        if self.game_data.get("finished"):
            net = self.game_data.get("net", 0)
            if net > 0: color = discord.Color.green()
            elif net < 0: color = discord.Color.red()
            else: color = discord.Color.light_grey()
            
        container = Container(accent_color=color)
        
        # Header
        user_mention = f"<@{self.user_id}>"
        # We can't access interaction.user easily to get name/avatar so we use mention
        container.add_item(TextDisplay(f"# ♠️ Blackjack\nPlayer: {user_mention}"))
        
        # Dealer Section
        d_hand = self.game_data["dealer_hand"]
        finished = self.game_data.get("finished", False)
        
        if finished:
             d_text = " ".join(format_card(c) for c in d_hand)
             d_score = calculate_hand_value(d_hand)
             d_title = f"Dealer ({d_score})"
        else:
             # Hide second card
             d_text = format_card(d_hand[0]) + f" {CARD_BACK}"
             val1 = calculate_hand_value([d_hand[0]])
             d_title = f"Dealer ({val1}+?)"
             
        container.add_item(TextDisplay(f"### 🎩 {d_title}\n{d_text}"))
        
        # User Section
        p_hand = self.game_data["player_hand"]
        p_score = calculate_hand_value(p_hand)
        p_text = " ".join(format_card(c) for c in p_hand)
        
        status_text = ""
        if p_score > 21: status_text = " (BUST)"
        elif p_score == 21: status_text = " (21)"
        
        container.add_item(TextDisplay(f"### 🃏 Your Hand ({p_score}){status_text}\n{p_text}"))
        
        # Financials / Wagers
        bet = self.game_data["bet"]
        d_bust = self.game_data["dealer_bust"]
        p_pair = self.game_data["perfect_pair"]
        
        wager_str = f"**Main Bet:** {bet}"
        if d_bust > 0: wager_str += f" | **Dealer Bust:** {d_bust}"
        if p_pair > 0: wager_str += f" | **Perf. Pair:** {p_pair}"
        
        result_subtext = ""
        if finished and self.game_data.get("net_processed"):
            net = self.game_data["net"]
            if net > 0: result_subtext = f"\n\n🎉 **You Won {net} credits!**"
            elif net < 0: result_subtext = f"\n\n📉 **You Lost {abs(net)} credits.**"
            else: result_subtext = "\n\n⚖️ **Push** (Credits returned)"
            
        container.add_item(TextDisplay(f"### 💰 Wagers & Results\n{wager_str}{result_subtext}"))
        
        self.add_item(container)
        
        # Controls (ActionRow)
        row = ActionRow()
        
        if not finished:
            b_hit = Button(label="Hit", style=ButtonStyle.success, emoji="👊", custom_id="hit")
            b_hit.callback = self.hit_cb
            row.add_item(b_hit)
            
            b_stand = Button(label="Stand", style=ButtonStyle.danger, emoji="✋", custom_id="stand")
            b_stand.callback = self.stand_cb
            row.add_item(b_stand)
            
            # Double check: only first 2 cards + enough balance handled in callback
            if len(p_hand) == 2:
                 b_dbl = Button(label="Double", style=ButtonStyle.primary, emoji="💰", custom_id="double")
                 b_dbl.callback = self.double_cb
                 row.add_item(b_dbl)
        else:
            # Replay
            b_again = Button(label="Play Again", style=ButtonStyle.success, emoji="🔄")
            b_again.callback = self.play_again_cb
            row.add_item(b_again)
            
        self.add_item(row)

    async def interaction_check(self, interaction: Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Not your game!", ephemeral=True)
            return False
        return True
        
    async def on_timeout(self):
        if self.game_data.get("finished"): return
        self.game_data["finished"] = True
        self.game_data["timeout"] = True
        
        loss = self.game_data["bet"] + self.game_data["dealer_bust"] + self.game_data["perfect_pair"]
        self.game_data["net"] = -loss
        self.game_data["net_processed"] = True # handled manually below
        
        await self.cog.process_timeout_loss(self.user_id, loss)
        self.cog.cleanup_game(self.game_key, self.game_data)
        
        self.update_content()
        # Need to edit message. We typically don't have self.message ref in LayoutView unless we store it.
        # But LayoutView often manages edits via interaction response. Here timeout is background.
        # We need self.message to be set.
        if hasattr(self, 'message') and self.message:
            try: await self.message.edit(view=self)
            except discord.HTTPException: pass
            
    # Callbacks
    async def hit_cb(self, interaction: Interaction):
        await interaction.response.defer()
        self.game_data["player_hand"].append(self.game_data["deck"].pop())
        val = calculate_hand_value(self.game_data["player_hand"])
        
        if val > 21:
            self.game_data["finished"] = True
            await self.cog.finalize_blackjack(interaction, self.game_data)
        
        self.update_content()
        await interaction.edit_original_response(view=self)
        
    async def stand_cb(self, interaction: Interaction):
        await interaction.response.defer()
        self.game_data["finished"] = True
        
        # Dealer plays
        while calculate_hand_value(self.game_data["dealer_hand"]) < 17:
            self.game_data["dealer_hand"].append(self.game_data["deck"].pop())
            
        await self.cog.finalize_blackjack(interaction, self.game_data)
        self.update_content()
        await interaction.edit_original_response(view=self)
        
    async def double_cb(self, interaction: Interaction):
        # Balance check
        needed = self.game_data["bet"]
        async with aiosqlite.connect(DB_PATH) as conn:
            async with conn.execute("SELECT balance FROM coins WHERE user_id = ?", (self.user_id,)) as c:
                row = await c.fetchone()
                bal = row[0] if row else 0
        
        if bal < needed:
            return await interaction.response.send_message("Insufficient funds to double!", ephemeral=True)
        
        # Defer AFTER balance check since that is fast and we might want ephemeral error above.
        # Actually balance check involves DB, safe to defer?
        # If we defer, we can't send ephemeral error easily unless we use followup context, but interaction.response is used.
        # But if double_cb is slow, it dies.
        # Let's defer only if we proceed. If DB is slow, we might still die.
        # Better: check balance -> if fail, return. If success -> defer -> deduct -> continue.
        
        # Deduct
        async with aiosqlite.connect(DB_PATH) as conn:
            await conn.execute("UPDATE coins SET balance = balance - ? WHERE user_id = ?", (needed, self.user_id))
            await conn.commit()
            
        # We must defer before heavy logic if we haven't already.
        # Since we didn't defer at start for ephemeral error, we do it now.
        try:
            await interaction.response.defer()
        except discord.InteractionResponded:
            pass
            
        self.game_data["bet"] += needed
        self.game_data["doubled"] = True
        
        # 1 Card only
        self.game_data["player_hand"].append(self.game_data["deck"].pop())
        self.game_data["finished"] = True
        
        # Dealer plays if not bust (doubling on 21? unlikely but logic holds)
        if calculate_hand_value(self.game_data["player_hand"]) <= 21:
             while calculate_hand_value(self.game_data["dealer_hand"]) < 17:
                self.game_data["dealer_hand"].append(self.game_data["deck"].pop())
        
        await self.cog.finalize_blackjack(interaction, self.game_data)
        self.update_content()
        await interaction.edit_original_response(view=self)
        
    async def play_again_cb(self, interaction: Interaction):
        # Quick replay logic
        bet = self.game_data["bet"]
        if self.game_data.get("doubled"): bet //= 2
        d_bust = self.game_data["dealer_bust"]
        p_pair = self.game_data["perfect_pair"]
        
        total = bet + d_bust + p_pair
        async with aiosqlite.connect(DB_PATH) as conn:
            async with conn.execute("SELECT balance FROM coins WHERE user_id = ?", (self.user_id,)) as c:
               r = await c.fetchone()
               bal = r[0] if r else 0
        
        if bal < total:
             return await interaction.response.send_message(f"Insufficient funds ({bal} < {total}).", ephemeral=True)
        
        # We proceed to start_game
        # start_game handles its own responses.
        # But start_game starts with "if interaction.response.is_done(): followup...".
        # So we can defer here safely.
        await interaction.response.defer()
        
        await self.cog.start_game(interaction, bet, d_bust, p_pair)

# ────────────────────────────────────────────────────────────────────────────────
# Main Cog
# ────────────────────────────────────────────────────────────────────────────────

class Blackjack(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.active_games: Dict[str, Dict] = {}
        self.completed_games: Dict[str, Dict] = {}

    async def cog_load(self):
        async with aiosqlite.connect(DB_PATH) as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS blackjack_stats (
                    user_id INTEGER PRIMARY KEY,
                    games_played INTEGER DEFAULT 0,
                    games_won INTEGER DEFAULT 0,
                    games_lost INTEGER DEFAULT 0,
                    games_tied INTEGER DEFAULT 0,
                    total_wagered INTEGER DEFAULT 0,
                    total_won INTEGER DEFAULT 0,
                    total_lost INTEGER DEFAULT 0,
                    blackjacks INTEGER DEFAULT 0,
                    largest_win INTEGER DEFAULT 0,
                    largest_loss INTEGER DEFAULT 0,
                    last_played TEXT
                )
            """)
            await conn.commit()

    # ────────────────────────────────────────────────────────────────────────
    # Core Game Logic
    # ────────────────────────────────────────────────────────────────────────

    async def start_game(self, interaction: discord.Interaction, bet: int, dealer_bust: int, perfect_pair: int):
        user_id = interaction.user.id
        channel_id = interaction.channel.id
        game_key = f"{user_id}_{channel_id}"

        if game_key in self.active_games:
            return await interaction.response.send_message("You have an active game here!", ephemeral=True)

        # Deduct Entry Fee
        total_entry = bet + dealer_bust + perfect_pair
        async with aiosqlite.connect(DB_PATH) as conn:
            await conn.execute("UPDATE coins SET balance = balance - ? WHERE user_id = ?", (total_entry, user_id))
            await conn.commit()

        # Setup Game Data
        deck = create_deck()
        game_data = {
            "user_id": user_id, "channel_id": channel_id,
            "bet": bet, "dealer_bust": dealer_bust, "perfect_pair": perfect_pair,
            "deck": deck,
            "player_hand": [deck.pop(), deck.pop()],
            "dealer_hand": [deck.pop(), deck.pop()],
            "finished": False, "net": 0, "timeout": False, "doubled": False,
            "net_processed": False
        }
        self.active_games[game_key] = game_data

        # Check Naturals
        p_val = calculate_hand_value(game_data["player_hand"])
        d_val = calculate_hand_value(game_data["dealer_hand"])

        view = BlackjackLayout(self, user_id, channel_id, game_data)

        if p_val == 21:
            game_data["finished"] = True
            # Update data for natural
            if d_val == 21:
                 # Push
                 pass 
            else:
                 # BJ
                 pass
            
            await self.finalize_blackjack(interaction, game_data)
            view.update_content() # Refreshes with final state
            
            if interaction.response.is_done():
                 view.message = await interaction.followup.send(view=view)
            else:
                 await interaction.response.send_message(view=view)
                 view.message = await interaction.original_response()
            
            self.cleanup_game(game_key, game_data)
            return

        # Normal Start
        if interaction.response.is_done():
            view.message = await interaction.followup.send(view=view)
        else:
            await interaction.response.send_message(view=view)
            view.message = await interaction.original_response()

    async def finalize_blackjack(self, interaction, game_data):
        if game_data["net_processed"]: return
        
        p_hand = game_data["player_hand"]
        d_hand = game_data["dealer_hand"]
        p_val = calculate_hand_value(p_hand)
        d_val = calculate_hand_value(d_hand)
        
        bet = game_data["bet"]
        total_payout = 0

        # 1. Main Bet Logic
        if p_val > 21:
            pass # Loss
        elif p_val == 21 and len(p_hand) == 2:
             # Blackjack
            if d_val == 21 and len(d_hand) == 2:
                total_payout += bet # Push
            else:
                total_payout += int(bet * 2.5) # 3:2 payout + original bet returned
        elif d_val > 21:
            total_payout += bet * 2 # Win
        elif p_val > d_val:
            total_payout += bet * 2 # Win
        elif p_val == d_val:
            total_payout += bet # Push

        # 2. Side Bets
        # Dealer Bust
        if game_data["dealer_bust"] > 0:
            if d_val > 21: total_payout += game_data["dealer_bust"] * 2

        # Perfect Pair
        if game_data["perfect_pair"] > 0:
            pp = check_perfect_pair(p_hand)
            mult = 26 if pp == "perfect" else 13 if pp == "colored" else 7 if pp == "mixed" else 0
            # Note: Multipliers above include returning the original bet (e.g., 25:1 means you get 26 back)
            if mult > 0:
                total_payout += game_data["perfect_pair"] * mult

        # 3. Calculate Net
        initial_investment = bet + game_data["dealer_bust"] + game_data["perfect_pair"]
        # If doubled, add the original bet amount to investment for calculation
        if game_data.get("doubled"):
            initial_investment += (bet // 2)

        net = total_payout - initial_investment
        game_data["net"] = net
        game_data["net_processed"] = True

        # 4. DB Updates
        user_id = game_data["user_id"]
        loss_amount = 0
        
        async with aiosqlite.connect(DB_PATH) as conn:
            # Player Payout
            if total_payout > 0:
                await conn.execute("UPDATE coins SET balance = balance + ? WHERE user_id = ?", (total_payout, user_id))
            
            # Admin Tax (Losses)
            if net < 0:
                loss_amount = abs(net)
                await conn.execute("""
                    INSERT INTO coins (user_id, balance) VALUES (?, ?) 
                    ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?
                """, (ADMIN_USER_ID, loss_amount, loss_amount))
            
            # Stats Update
            is_win = net > 0
            is_loss = net < 0
            is_bj = (p_val == 21 and len(p_hand) == 2)
            now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

            await conn.execute("""
                INSERT INTO blackjack_stats (user_id, games_played, games_won, games_lost, games_tied, total_wagered, total_won, total_lost, blackjacks, largest_win, largest_loss, last_played)
                VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    games_played = games_played + 1,
                    games_won = games_won + excluded.games_won,
                    games_lost = games_lost + excluded.games_lost,
                    games_tied = games_tied + excluded.games_tied,
                    total_wagered = total_wagered + excluded.total_wagered,
                    total_won = total_won + excluded.total_won,
                    total_lost = total_lost + excluded.total_lost,
                    blackjacks = blackjacks + excluded.blackjacks,
                    largest_win = MAX(largest_win, excluded.largest_win),
                    largest_loss = MAX(largest_loss, excluded.largest_loss),
                    last_played = excluded.last_played
            """, (
                user_id, 
                1 if is_win else 0, 1 if is_loss else 0, 1 if net == 0 else 0,
                initial_investment, max(0, net), max(0, -net),
                1 if is_bj else 0, max(0, net), max(0, -net), now
            ))
            await conn.commit()

        self.cleanup_game(f"{user_id}_{game_data['channel_id']}", game_data)

    async def process_timeout_loss(self, user_id, amount_lost):
        """Specifically handles money movement for timeouts."""
        loss = abs(amount_lost)
        async with aiosqlite.connect(DB_PATH) as conn:
            # Money was already deducted at start, so we just give the loss to admin
            await conn.execute("""
                INSERT INTO coins (user_id, balance) VALUES (?, ?) 
                ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?
            """, (ADMIN_USER_ID, loss, loss))
            await conn.commit()

    def cleanup_game(self, key, data):
        if key in self.active_games:
            del self.active_games[key]
        self.completed_games[key] = data
        asyncio.create_task(self._expire_game(key))

    async def _expire_game(self, key):
        await asyncio.sleep(600)
        if key in self.completed_games:
            del self.completed_games[key]



    # ────────────────────────────────────────────────────────────────────────
    # Commands
    # ────────────────────────────────────────────────────────────────────────

    # Standalone command removed to avoid conflict with blackjack_group


    # Note: discord.py doesn't support subcommands on bare @app_commands.command easily without Groups.
    # We should switch to Group for blackjack.
    blackjack_group = app_commands.Group(name="blackjack", description="Blackjack commands")

    @blackjack_group.command(name="play", description="Start a game.")
    @app_commands.describe(bet="Amount to bet (min 10)", dealer_bust="Side bet: Dealer Bust (pays 2:1)", perfect_pair="Side bet: Perfect Pair")
    async def play(self, interaction: discord.Interaction, 
                   bet: int = 100,
                   dealer_bust: int = 0,
                   perfect_pair: int = 0):
        
        if bet < 10:
            return await interaction.response.send_message("Minimum bet is 10.", ephemeral=True)

        total_needed = bet + dealer_bust + perfect_pair
        
        async with aiosqlite.connect(DB_PATH) as conn:
            async with conn.execute("SELECT balance FROM coins WHERE user_id = ?", (interaction.user.id,)) as cursor:
                row = await cursor.fetchone()
                bal = row[0] if row else 0
        
        if bal < total_needed:
            return await interaction.response.send_message(f"Insufficient funds. You need {total_needed} but have {bal}.", ephemeral=True)

        await self.start_game(interaction, bet, dealer_bust, perfect_pair)

    @blackjack_group.command(name="stats", description="View your blackjack stats.")
    async def stats(self, interaction: discord.Interaction):
        async with aiosqlite.connect(DB_PATH) as conn:
            async with conn.execute("SELECT * FROM blackjack_stats WHERE user_id = ?", (interaction.user.id,)) as cursor:
                row = await cursor.fetchone()

        if not row:
            return await interaction.response.send_message("No stats found. Play a game first!", ephemeral=True)

        # Unpack
        _, played, won, lost, tied, wagered, total_won, total_lost, bjs, max_win, max_loss, _ = row
        net = total_won - total_lost
        
        embed = discord.Embed(title="📊 Blackjack Stats", color=0xF1C40F)
        embed.set_author(name=interaction.user.name, icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="Record", value=f"Won: {won}\nLost: {lost}\nTied: {tied}\nBJ: {bjs}", inline=True)
        embed.add_field(name="Financials", value=f"Wagered: {wagered}\nNet: {net}\nMax Win: {max_win}", inline=True)
        
        await interaction.response.send_message(embed=embed)

async def setup(bot):
    await bot.add_cog(Blackjack(bot))