import discord
from discord import ButtonStyle, Interaction
from discord.ui import LayoutView, Container, Section, TextDisplay, Button, ActionRow, Separator
import random
import asyncio
import time
from typing import List, Set

# Futhark Runes Pool (Full 24)
RUNES_FULL = [
    "ᚠ", "ᚢ", "ᚦ", "ᚨ", "ᚱ", "ᚲ", "ᚹ", "ᚺ", 
    "ᚾ", "ᛁ", "ᛃ", "ᛈ", "ᛉ", "ᛊ", "ᛏ", "ᛒ", 
    "ᛖ", "ᛗ", "ᛚ", "ᛜ", "ᛞ", "ᛟ", "ᛝ", "ᛠ"
]

class RuneDecipherGame(LayoutView):
    def __init__(self, user_id: int, on_win_callback, on_loss_callback, db_path: str, mode: str = "Ranked"):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.on_win = on_win_callback
        self.on_loss = on_loss_callback
        self.db_path = db_path
        self.mode = mode
        self.message_id = None
        
        # Difficulty: Hard (6 Slots, 12 Rune Pool)
        self.pool = random.sample(RUNES_FULL, 12)
        
        # Identity Coloring
        colors = [31, 32, 33, 34, 35, 36]
        self.rune_colors = {}
        for i, rune in enumerate(self.pool):
            c_code = colors[i % len(colors)]
            self.rune_colors[rune] = c_code

        self.code_len = 6
        # Allow Repeats (True Nightmare Difficulty)
        self.secret = [random.choice(self.pool) for _ in range(self.code_len)]
        
        self.attempts = 10
        self.history = []
        self.current_guess = []
        self.eliminated_runes: Set[str] = set()
        
        self.finished = False
        self.result_message = ""
        self._lock = asyncio.Lock()
        self.last_interaction_time = 0
        
        self.update_content()

    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)

    def build_container(self) -> Container:
        # Custom Emojis
        EMOJI_SUCCESS = "<:success:1364819193203261450>"
        EMOJI_WARN = "<:warn:1310784890870169651>"

        # Accent Color
        color = 0x2b2d31 # Dark
        if self.finished:
             if "Conquered" in self.result_message or "Complete" in self.result_message: color = 0xD4AF37
             else: color = 0x992d22
        elif self.mode == "Practice":
             color = 0x95a5a6 # Greyish

        container = Container(accent_color=discord.Color(color))
        
        # HEADER
        base_title = "Nightmare Challenge: Rune Decipher"
        if self.mode == "Practice":
             base_title = "Nightmare Simulation: Training Mode"
             
        title = self.result_message if self.result_message else base_title
        header_text = f"## {title}\n"
        header_text += f"> **Attempts Remaining:** {self.attempts}\n"
        container.add_item(TextDisplay(header_text))

        # HISTORY (Large Text #)
        if self.history:
            hist_str = ""
            for idx, entry in enumerate(self.history):
                # Backticks for runes
                runes_str = " ".join([f"`{r}`" for r in entry['runes']])
                exact = entry['exact']
                misplaced = entry['misplaced']
                # Format: # A B C D ...  -> Emoji
                hist_str += f"# {runes_str}  →  {EMOJI_SUCCESS} {exact}  {EMOJI_WARN} {misplaced}\n"
            container.add_item(TextDisplay(f"### Touchstones\n{hist_str}"))
        else:
            container.add_item(TextDisplay("*The tablet is blank...*"))

        # CURRENT INPUT (ANSI BLUE)
        seq_str = " .   .   .   .   .   ."
        if self.current_guess:
            disp = self.current_guess[:]
            while len(disp) < self.code_len: disp.append("·")
            raw_seq = "   ".join(disp)
            # Blue ANSI with Escape Codes
            seq_str = f"\u001b[0;34m{raw_seq}\u001b[0m"
        else:
             seq_str = f"\u001b[0;34m{seq_str}\u001b[0m"
        
        container.add_item(TextDisplay(f"**Current Sequence**\n```ansi\n{seq_str}\n```"))

        # LEGEND
        if not self.finished:
             container.add_item(TextDisplay(f"{EMOJI_SUCCESS} Matches | {EMOJI_WARN} Position | 🟦 Active | ⬛ Eliminated"))

        # KEYPAD (Rows of 4)
        # Pool is 12 items.
        # Row 0: 0-3
        # Row 1: 4-7
        # Row 2: 8-11
        chunked_pool = [self.pool[i:i + 4] for i in range(0, len(self.pool), 4)]
        
        # We need unique row indices for LayoutView items if passing row=... but with Container manual ActionRows are better
        # Actually LayoutView Container handles ActionRows automatically if we add items to rows then add rows to container.
        
        for i, chunk in enumerate(chunked_pool):
            row = ActionRow()
            for j, rune in enumerate(chunk):
                global_idx = i * 4 + j
                style = ButtonStyle.primary
                if rune in self.eliminated_runes:
                    style = ButtonStyle.secondary 
                
                btn = Button(label=rune, style=style, custom_id=f"rune_{global_idx}")
                btn.callback = self.rune_callback
                btn.disabled = self.finished
                row.add_item(btn)
            container.add_item(row)
            
        # CONTROLS (Row 4 effectively)
        ctrl_row = ActionRow()
        
        btn_back = Button(label="BACK", style=ButtonStyle.danger, custom_id="back", emoji="⬅️")
        btn_back.callback = self.back_callback
        btn_back.disabled = self.finished
        ctrl_row.add_item(btn_back)
        
        btn_submit = Button(label="UNLOCK", style=ButtonStyle.success, custom_id="submit")
        btn_submit.callback = self.submit_callback
        btn_submit.disabled = self.finished
        ctrl_row.add_item(btn_submit)
        
        container.add_item(ctrl_row)
        
        return container

    async def _safe_update(self, interaction: Interaction):
        # Debounce
        now = time.time()
        if now - self.last_interaction_time < 0.2:
             try:
                 if not interaction.response.is_done():
                     await interaction.response.send_message("You are going too fast!", ephemeral=True)
             except: pass
             return
        self.last_interaction_time = now

        # Always defer first for LayoutView stability to avoid interaction dead ends
        if not interaction.response.is_done():
            try:
                await interaction.response.defer() 
            except: 
                pass

        # Save State
        await self.save_state()

        try:
            self.update_content()
            # USE VIEW UPDATE (V2) - View replaces content with itself
            await interaction.edit_original_response(view=self)
        except discord.NotFound:
            pass 
        except Exception as e:
            pass

    async def save_state(self):
        try:
            import json, aiosqlite
            state = {
                "secret": self.secret,
                "pool": self.pool,
                "attempts": self.attempts,
                "history": self.history,
                "eliminated": list(self.eliminated_runes),
                "current_guess": self.current_guess,
                "finished": self.finished,
                "rune_colors": self.rune_colors,
                "mode": self.mode
            }
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE nightmare_games SET state_data = ? WHERE user_id = ?",
                    (json.dumps(state), self.user_id)
                )
                await db.commit()
        except Exception as e:
            print(f"Failed to save game state: {e}")

    def load_state(self, state: dict):
        self.secret = state.get("secret", self.secret)
        self.pool = state.get("pool", self.pool)
        self.attempts = state.get("attempts", self.attempts)
        self.history = state.get("history", self.history)
        self.eliminated_runes = set(state.get("eliminated", []))
        self.current_guess = state.get("current_guess", [])
        self.finished = state.get("finished", False)
        self.rune_colors = state.get("rune_colors", {}) # Load colors too
        self.mode = state.get("mode", self.mode)
        
        # If older save without colors, regen (fallback)
        if not self.rune_colors:
             colors = [31, 32, 33, 34, 35, 36]
             for i, rune in enumerate(self.pool):
                 self.rune_colors[rune] = colors[i % len(colors)]

        self.update_content()

    async def rune_callback(self, interaction: Interaction):
        if interaction.user.id != self.user_id: 
            return await interaction.response.send_message("This is not your Nightmare.", ephemeral=True)
        
        if self._lock.locked():
            return await interaction.response.send_message("You are going too fast!", ephemeral=True)

        async with self._lock:
            if len(self.current_guess) >= self.code_len:
                return await interaction.response.send_message(f"Max length ({self.code_len}) reached.", ephemeral=True)
                
            try:
                idx = int(interaction.data["custom_id"].split("_")[1])
                rune = self.pool[idx]
                self.current_guess.append(rune)
                await self._safe_update(interaction)
            except:
                pass

    async def back_callback(self, interaction: Interaction):
        if interaction.user.id != self.user_id: return
        
        if self._lock.locked(): 
             # Just ignore silently or warn
             return 

        async with self._lock:
            if self.current_guess:
                self.current_guess.pop()
            await self._safe_update(interaction)

    async def submit_callback(self, interaction: Interaction):
        if interaction.user.id != self.user_id: return
        if self._lock.locked(): return

        async with self._lock:
            if self.finished: return
            
            if len(self.current_guess) != self.code_len:
                return await interaction.response.send_message(f"Sequence incomplete. Enter {self.code_len} runes.", ephemeral=True)
                
            guess = self.current_guess
            # Mastermind Logic
            exact = 0
            misplaced = 0
            secret_copy = self.secret[:]
            guess_copy = guess[:]
            
            # Exact
            for i in range(self.code_len):
                if guess[i] == self.secret[i]:
                    exact += 1
                    secret_copy[i] = None
                    guess_copy[i] = "MATCHED"

            # Misplaced
            for i in range(self.code_len):
                if guess_copy[i] == "MATCHED": continue
                if guess_copy[i] in secret_copy:
                    misplaced += 1
                    secret_copy[secret_copy.index(guess_copy[i])] = None

            # Elimination
            if exact + misplaced == 0:
                for r in guess:
                    self.eliminated_runes.add(r)
            
            # Append Structured Data to History instead of string
            self.history.append({
                "runes": guess,
                "exact": exact,
                "misplaced": misplaced
            })
            
            self.current_guess = []
            self.attempts -= 1
            
            if exact == self.code_len:
                self.finished = True
                self.result_message = "Nightmare Conquered!"
                await self._safe_update(interaction)
                await self.on_win(interaction)
                self.stop()
                return

            if self.attempts <= 0:
                self.finished = True
                self.result_message = "Nightmare Failed"
                await self._safe_update(interaction)
                await self.on_loss(interaction, self.secret)
                self.stop()
                return
                
            await self._safe_update(interaction)
