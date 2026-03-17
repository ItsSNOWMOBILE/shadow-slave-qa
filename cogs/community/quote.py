import io
import logging
import os
import re
import time

import aiohttp
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont, ImageOps

from helpers import _load_font, BOT_OWNER_ID

logger = logging.getLogger(__name__)

# Helper View for XP Bypass
class ConfirmBypassView(discord.ui.View):
    def __init__(self, cog, user_id, cost, db_path, ref_msg, original_msg):
        super().__init__(timeout=60)
        self.cog = cog
        self.user_id = user_id
        self.cost = cost
        self.db_path = db_path
        self.ref_msg = ref_msg
        self.original_msg = original_msg
        self.children[0].label = f"Pay {cost} XP to Bypass"

    @discord.ui.button(label="Pay XP to Bypass", style=discord.ButtonStyle.blurple, emoji="💎")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your prompt!", ephemeral=True)
            return
            
        await interaction.response.defer()
        
        # Re-check affordability and deduct
        # We need to replicate the check logic briefly or just try update
        # But we must ensure they don't de-level.
        
        def xp_for_level(lvl: int) -> int:
            return 140 * (lvl ** 2) - 100 * lvl

        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT xp, level FROM xp_data WHERE user_id = ?", (self.user_id,))
            row = await cursor.fetchone()
            current_xp = row[0] if row else 0
            current_level = row[1] if row else 1
            
            start_xp = xp_for_level(current_level)
            
            if (current_xp >= self.cost) and ((current_xp - self.cost) >= start_xp):
                # Deduct
                await db.execute("UPDATE xp_data SET xp = xp - ? WHERE user_id = ?", (self.cost, self.user_id))
                # Transfer to Bot Owner
                await db.execute("UPDATE xp_data SET xp = xp + ? WHERE user_id = ?", (self.cost, BOT_OWNER_ID))

                new_expires = time.time() + 3600
                await db.execute("INSERT OR REPLACE INTO quote_cooldowns (user_id, expires_at) VALUES (?, ?)", (self.user_id, new_expires))
                await db.commit()
                success = True
            else:
                success = False

        if success:
            await interaction.edit_original_response(content=f"💎 **Paid {self.cost} XP!** Generating quote...", view=None)
            # Proceed
            await self.cog.generate_and_send_quote(self.original_msg, self.ref_msg)
        else:
            await interaction.edit_original_response(content="❌ Transaction failed. You may not have enough XP or would de-level.", view=None)
        
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.grey)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
         if interaction.user.id != self.user_id:
            return
         await interaction.response.edit_message(content="Cancelled.", view=None)
         self.stop()


class QuoteCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        # Resolve paths relative to this file
        # __file__ is now cogs/community/quote.py — go up two levels to reach project root
        current_dir = os.path.dirname(os.path.abspath(__file__))
        root_dir = os.path.dirname(os.path.dirname(current_dir))
        self.bg_path = os.path.join(root_dir, "assets", "quote_background.png")
        self.font_path = os.path.join(root_dir, "assets", "font.ttf")
        self.quoted_messages = set() # Track message IDs to prevent duplicates
        self.db_path = os.path.join(root_dir, "data", "maki.db")
        
    async def cog_load(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS quotes (
                    id INTEGER PRIMARY KEY,
                    guild_id INTEGER,
                    user_id INTEGER,
                    quoted_user_id INTEGER,
                    image_url TEXT,
                    timestamp REAL
                )
            """)
            await db.commit()
    
    async def download_image(self, url, allow_animation=False):
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(str(url), headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.read()
                        img = Image.open(io.BytesIO(data))
                        if allow_animation and getattr(img, "is_animated", False):
                            return img
                        return img.convert("RGBA")
        except Exception:
            pass
        return None

    async def create_quote_image(self, message: discord.Message) -> io.BytesIO:
        # 1. Prepare Data
        # Flatten newlines to spaces for better wrapping in the quote card
        content = message.content.replace("\n", " ")
        user = message.author
        guild = message.guild
        
        # 2. Settings / Layout
        WIDTH = 1200
        PADDING = 60
        AVATAR_SIZE = 150
        FONT_SIZE_TEXT = 45
        FONT_SIZE_NAME = 50
        LINE_SPACING = 20
        
        # Load Resources
        font_text = _load_font(self.font_path, FONT_SIZE_TEXT)
        font_name = _load_font(self.font_path, FONT_SIZE_NAME)
        font_mention = _load_font(self.font_path, FONT_SIZE_TEXT)
        
        # Regex Setup
        emoji_pattern = re.compile(r'<(a?):([a-zA-Z0-9_]+):(\d+)>')
        mention_pattern = re.compile(r'<@!?(\d+)>')
        channel_pattern = re.compile(r'<#(\d+)>')
        role_pattern = re.compile(r'<@&(\d+)>')

        # Simple Unicode Emoji Regex (Basic Range)
        # Matches most common emoji ranges. Not exhaustive but covers standard sets.
        unicode_emoji_pattern = re.compile(r'[\U00010000-\U0010ffff]')
        
        # 3. Parse Content
        # Check for Embeds (GIF Links / Tenor) FIRST
        embed_image_url = None
        if message.embeds:
            for embed in message.embeds:
                # Priority 1: Check if it's a Tenor/Giphy GIF embed
                # Discord often hides the raw GIF url. We prefer 'image' > 'thumbnail' but check content.
                # If provider is Tenor, we might want the video url or thumbnail proxy?
                # Actually, embed.image.url for Tenor usually works if we avoid the .png proxy?
                
                # Check Image
                if embed.image and embed.image.url:
                    embed_image_url = embed.image.url
                    # If it ends in .gif, strictly prefer it
                    if embed_image_url.endswith(".gif"):
                        break
                
                # Check Thumbnail (fallback)
                if embed.thumbnail and embed.thumbnail.url:
                    # If we don't have a gif yet, take this
                    if not embed_image_url:
                        embed_image_url = embed.thumbnail.url
                    # If this is a gif and current is not, take this
                    elif embed.thumbnail.url.endswith(".gif") and not embed_image_url.endswith(".gif"):
                        embed_image_url = embed.thumbnail.url
                        break
                    
        content_stripped = content.strip()
        # If content matches the embed url (or clean it), hide content
        if embed_image_url and (content_stripped.startswith("http") and " " not in content_stripped):
             # Likely user just posted a link
             content = ""
        
        # Tokenizer
        tokens = []
        def tokenize_text(text):
            sub_tokens = []
            # Split by Unicode Emojis
            parts = unicode_emoji_pattern.split(text)
            matches = unicode_emoji_pattern.findall(text)
            
            # Interleave
            for i, part in enumerate(parts):
                if part:
                    # Further split by spaces for wrapping
                    space_parts = re.split(r'(\s+)', part)
                    for sp in space_parts:
                        if sp: sub_tokens.append({"type": "text", "content": sp})
                
                if i < len(matches):
                    # It's a unicode emoji
                    char = matches[i]
                    # Convert to hex for Twemoji
                    # Handle ZWJ? This regex splits one char at a time, so complex emojis might be split.
                    # It's a limitation without the library. We'll dump single chars.
                    hex_code = "-".join(f"{ord(c):x}" for c in char)
                    url = f"https://cdnjs.cloudflare.com/ajax/libs/twemoji/14.0.2/72x72/{hex_code}.png"
                    sub_tokens.append({"type": "emoji", "url": url, "size": int(FONT_SIZE_TEXT * 1.2)}) # Treat same as custom
            return sub_tokens

        temp_tokens = []
        last_idx = 0
        for match in emoji_pattern.finditer(content):
            start, end = match.span()
            if start > last_idx: temp_tokens.append(content[last_idx:start])
            
            is_animated = match.group(1) == 'a'
            emoji_id = match.group(3)
            ext = 'gif' if is_animated else 'png'
            url = f"https://cdn.discordapp.com/emojis/{emoji_id}.{ext}"
            temp_tokens.append({"type": "emoji", "url": url, "id": emoji_id, "size": int(FONT_SIZE_TEXT * 1.2)})
            last_idx = end
        
        if last_idx < len(content): temp_tokens.append(content[last_idx:])
        final_tokens = []
        for token in temp_tokens:
            if isinstance(token, str):
                # We need to process User, Channel, and Role mentions
                # We can do this by iteratively processing the string for each pattern
                # OR use a regex with groups like (<@!?(\d+)>)|(<#(\d+)>)|(<@&(\d+)>)
                
                # Let's use the iterative approach for simplicity of logic injection
                
                # 1. User Mentions
                # 2. Channel Mentions
                # 3. Role Mentions
                
                # Actually, capturing them all in one pass is safer for order.
                # Regex: <(@!?|#|@&)(\d+)>
                # Group 1: Prefix (@, @!, #, @&)
                # Group 2: ID
                
                combined_pattern = re.compile(r'<(@!?|#|@&)(\d+)>')
                
                inner_last = 0
                for match in combined_pattern.finditer(token):
                    m_start, m_end = match.span()
                    if m_start > inner_last: final_tokens.extend(tokenize_text(token[inner_last:m_start]))
                    
                    prefix = match.group(1)
                    obj_id = int(match.group(2))
                    display_text = f"<{prefix}{obj_id}>" # Fallback
                    
                    if '#' in prefix: # Channel
                         if guild:
                             ch = guild.get_channel(obj_id)
                             if ch: display_text = f"#{ch.name}"
                             else: display_text = "#deleted-channel"
                    elif '&' in prefix: # Role
                         if guild:
                             role = guild.get_role(obj_id)
                             if role: display_text = f"@{role.name}"
                             else: display_text = "@deleted-role"
                    else: # User (@ or @!)
                         user_name = f"@{obj_id}"
                         if guild:
                            member = guild.get_member(obj_id)
                            if member: user_name = f"@{member.display_name}"
                            else:
                                 try:
                                     failed_member = self.bot.get_user(obj_id)
                                     if failed_member: user_name = f"@{failed_member.name}"
                                 except: pass
                         display_text = user_name

                    final_tokens.append({"type": "mention", "content": display_text})
                    inner_last = m_end
                
                if inner_last < len(token): final_tokens.extend(tokenize_text(token[inner_last:]))
            else:
                final_tokens.append(token)
        tokens = final_tokens

        # 4. Layout
        lines = []
        current_line = []
        current_width = 0
        max_text_width = WIDTH - (PADDING * 2)
        
        for token in tokens:
            if token["type"] == "text":
                w_width = font_text.getlength(token["content"])
                if current_width + w_width <= max_text_width:
                    current_line.append({**token, "width": w_width})
                    current_width += w_width
                else:
                    stripped = token["content"].lstrip()
                    w_width = font_text.getlength(stripped)
                    if current_line: lines.append(current_line)
                    current_line = [{**token, "content": stripped, "width": w_width}]
                    current_width = w_width
                        
            elif token["type"] == "emoji":
                emoji_size = token["size"]
                if current_width + emoji_size <= max_text_width:
                    current_line.append(token)
                    current_width += emoji_size
                else:
                     if current_line: lines.append(current_line)
                     current_line = [token]
                     current_width = emoji_size
            
            elif token["type"] == "mention":
                m_width = font_mention.getlength(token["content"])
                if current_width + m_width <= max_text_width:
                    current_line.append({**token, "width": m_width})
                    current_width += m_width
                else:
                    if current_line: lines.append(current_line)
                    current_line = [{**token, "width": m_width}]
                    current_width = m_width 
         
        
        if current_line: lines.append(current_line)

        # 5. Calculate Canvas Height
        header_height = max(AVATAR_SIZE, FONT_SIZE_NAME + 20)
        line_height = int(FONT_SIZE_TEXT * 1.3)
        text_body_height = len(lines) * line_height
        
        # Calculate Height for Image Attachment
        img_attachment_height = 0
        img_object = None 
        
        # We need to find the image URL first
        img_url = None
        if message.attachments:
            for att in message.attachments:
                if att.content_type and att.content_type.startswith("image/"):
                     if att.width and att.height:
                         aspect = att.width / att.height
                         img_url = att.url
                         # Calculate display dims
                         max_img_width = WIDTH - (PADDING * 2)
                         
                         new_w = min(att.width, max_img_width)
                         new_h = int(new_w / aspect)
                         if new_h > 800: new_h = 800
                         
                         img_attachment_height = new_h + 20
                         img_dim = (new_w, new_h)
                         break
        
        # Fallback to Embed Image if no attachment found
        if not img_url and embed_image_url:
             # We might not know dimensions yet... Discord embeds usually have thumbnail width/height
             # We'll just set a default placeholder height or download it now to check?
             # Downloading now is safer for layout.
             temp_img = await self.download_image(embed_image_url)
             if temp_img:
                 img_url = embed_image_url
                 w, h = temp_img.size
                 aspect = w / h
                 max_img_width = WIDTH - (PADDING * 2)
                 new_w = min(w, max_img_width)
                 new_h = int(new_w / aspect)
                 if new_h > 800: new_h = 800
                 
                 img_attachment_height = new_h + 20
                 img_dim = (new_w, new_h)
        
        # Attribution Text
        attribution = f"- {user.display_name}, {message.created_at.year}"
        attr_height = int(FONT_SIZE_TEXT * 1.3)
        
        TOTAL_HEIGHT = PADDING + header_height + 40 + text_body_height + img_attachment_height + attr_height + PADDING
        
        try:
            bg_base = Image.open(self.bg_path).convert("RGBA")
            bg = ImageOps.fit(bg_base, (WIDTH, TOTAL_HEIGHT), method=Image.LANCZOS, centering=(0.5, 0.5))
        except Exception as e:
            logger.warning("Failed to load background image from %s: %s", self.bg_path, e)
            bg = Image.new("RGBA", (WIDTH, TOTAL_HEIGHT), (40, 40, 40, 255))
            
        overlay = Image.new("RGBA", (WIDTH, TOTAL_HEIGHT), (0, 0, 0, 100))
        bg.alpha_composite(overlay)
        
        draw = ImageDraw.Draw(bg)
        
        QUOTE_FONT_SIZE = 120
        font_quote = _load_font(self.font_path, QUOTE_FONT_SIZE)
        quote_color = (255, 255, 255, 80)
        
        quote_open_x = PADDING - 40
        quote_open_y = header_height + 20 
        draw.text((quote_open_x, quote_open_y), "“", font=font_quote, fill=quote_color)
        # 7. Draw Header (User Info)
        avatar_img = await self.download_image(user.display_avatar.url)
        if not avatar_img: avatar_img = Image.new("RGBA", (AVATAR_SIZE, AVATAR_SIZE), (100, 100, 100))
        avatar_img = ImageOps.fit(avatar_img, (AVATAR_SIZE, AVATAR_SIZE), centering=(0.5, 0.5))
        mask = Image.new("L", (AVATAR_SIZE, AVATAR_SIZE), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, AVATAR_SIZE, AVATAR_SIZE), fill=255)
        
        bg.paste(avatar_img, (PADDING, PADDING), mask)
        
        name_x = PADDING + AVATAR_SIZE + 30
        
        # Adjust vertical spacing
        FONT_SIZE_USERNAME = 30
        font_username = _load_font(self.font_path, FONT_SIZE_USERNAME)
        
        # Draw Display Name
        name_y = PADDING + 35
        draw.text((name_x, name_y), user.display_name, font=font_name, fill="white", stroke_width=1, stroke_fill="black")
        
        # Draw Username
        username_y = name_y + FONT_SIZE_NAME + 5
        draw.text((name_x, username_y), f"@{user.name}", font=font_username, fill=(200, 200, 200, 255))
        
        # 8. Draw Quote Body
        text_y = PADDING + header_height + 40
        last_line_end_x = PADDING
        last_line_end_y = text_y
        emoji_cache = {} 
        
        for i, line in enumerate(lines):
            cursor_x = PADDING
            for item in line:
                if item["type"] == "text":
                    draw.text((cursor_x, text_y), item["content"], font=font_text, fill="white", stroke_width=1, stroke_fill="black")
                    cursor_x += item["width"]
                elif item["type"] == "emoji":
                    e_url = item["url"]
                    e_size = item["size"]
                    if e_url not in emoji_cache:
                        e_img_raw = await self.download_image(e_url)
                        if e_img_raw: emoji_cache[e_url] = e_img_raw.resize((e_size, e_size), Image.LANCZOS)
                        else: emoji_cache[e_url] = None
                    e_img = emoji_cache[e_url]
                    if e_img: bg.paste(e_img, (int(cursor_x), int(text_y + (line_height - e_size)//2)), e_img)
                    cursor_x += e_size
                elif item["type"] == "mention":
                    rect_padding = 4
                    rect_coords = [cursor_x - rect_padding, text_y, cursor_x + item["width"] + rect_padding, text_y + line_height]
                    m_overlay = Image.new("RGBA", bg.size, (0,0,0,0))
                    d_overlay = ImageDraw.Draw(m_overlay)
                    d_overlay.rounded_rectangle(rect_coords, radius=8, fill=(88, 101, 242, 100))
                    bg.alpha_composite(m_overlay)
                    draw.text((cursor_x, text_y), item["content"], font=font_mention, fill=(200, 220, 255))
                    cursor_x += item["width"]
            
            if i == len(lines) - 1:
                last_line_end_x = cursor_x
                last_line_end_y = text_y
            text_y += line_height
            
        # 8.5 Draw Image Attachment (if any)

        
        
        # Calculate closing quote position (depends on attachment)
        final_text_y = text_y
        if img_url:
            final_text_y = text_y + 10 + img_dim[1]
            last_line_end_x = (WIDTH - img_dim[0]) // 2 + img_dim[0]
            last_line_end_y = final_text_y
        
        draw.text((last_line_end_x + 10, last_line_end_y + 10), "”", font=font_quote, fill=quote_color)

        # 8.6 Draw Attribution
        attr_y = final_text_y + 20
        attr_width = font_text.getlength(attribution)
        attr_x = WIDTH - PADDING - attr_width
        
        draw.text((attr_x, attr_y), attribution, font=font_text, fill="white", stroke_width=1, stroke_fill="black")

        # --- ANIMATION HANDLING ---
        frames = []
        is_animated = False
        duration = 50 # default
        
        # Download Main Image Attachment/Embed (re-download if needed or use obj)
        att_img_raw = None
        if img_url:
             # We should probably have downloaded this earlier to get dims, 
             # but we can do it here if we haven't stored the object.
             # In previous step we got dims but didn't store obj.
             att_img_raw = await self.download_image(img_url, allow_animation=True)

        if att_img_raw and getattr(att_img_raw, "is_animated", False):
            is_animated = True
            logger.debug("Image is animated. URL: %s", img_url)
            from PIL import ImageSequence
            
            img_x = (WIDTH - img_dim[0]) // 2
            img_y = text_y + 10
            
            for frame in ImageSequence.Iterator(att_img_raw):
                # Prepare frame
                frame = frame.convert("RGBA").resize(img_dim, Image.LANCZOS)
                
                # Copy base
                new_frame = bg.copy()
                # Paste animated frame
                new_frame.paste(frame, (img_x, img_y)) 
                
                # Convert to P mode for GIF compatibility (dithered)
                # We use the first frame's palette or adaptive? Adaptive is better for colors.
                # Alpha composite first ensures no transparency issues if base is opaque.
                frames.append(new_frame.convert("P", palette=Image.ADAPTIVE))
            
            logger.debug("Processed %d frames.", len(frames))
            if 'duration' in att_img_raw.info:
                duration = att_img_raw.info['duration']
            
        else:
             logger.debug("Image is static. URL: %s", img_url)
             if att_img_raw:
                  att_img = att_img_raw.resize(img_dim, Image.LANCZOS)
                  img_x = (WIDTH - img_dim[0]) // 2
                  img_y = text_y + 10
                  bg.paste(att_img, (img_x, img_y), att_img if att_img.mode == 'RGBA' else None)
             
             frames.append(bg)

        out = io.BytesIO()
        if is_animated and len(frames) > 1:
            frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:], duration=duration, loop=0, optimize=False, disposal=2)
            filename = "quote.gif"
        else:
            bg.save(out, format="PNG")
            filename = "quote.png"
            
        out.seek(0)
        return out, filename
    
    async def generate_and_send_quote(self, original_msg: discord.Message, ref_msg: discord.Message):
        """Helper to generate and send the quote, handling typing and errors."""
        
        # Mark as quoted in set
        self.quoted_messages.add(ref_msg.id)
        
        async with original_msg.channel.typing():
            try:
                img_buffer, filename = await self.create_quote_image(ref_msg)
                file = discord.File(fp=img_buffer, filename=filename)
                sent_msg = await original_msg.reply(file=file)
                
                # Save to DB (Filtered by Category)
                EXCLUDED_CATEGORIES = {982571843909201970, 982189036565303346}
                
                should_save = True
                if hasattr(original_msg.channel, "category_id") and original_msg.channel.category_id in EXCLUDED_CATEGORIES:
                    should_save = False
                    
                if should_save and sent_msg.attachments:
                    img_url = sent_msg.attachments[0].url
                    async with aiosqlite.connect(self.db_path) as db:
                        await db.execute(
                            "INSERT INTO quotes (guild_id, user_id, quoted_user_id, image_url, timestamp) VALUES (?, ?, ?, ?, ?)",
                            (original_msg.guild.id if original_msg.guild else 0, 
                             original_msg.author.id, 
                             ref_msg.author.id, 
                             img_url, 
                             time.time())
                        )
                        await db.commit()
                        
            except Exception as e:
                self.quoted_messages.discard(ref_msg.id)
                await original_msg.reply(f"Failed to generate quote: {e}")
                logger.error("Quote generation error", exc_info=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot: return

        is_trigger = "quote" in message.content.lower()
        is_mentioned = self.bot.user in message.mentions
        is_reply = message.reference and message.reference.message_id
        
        if is_mentioned and is_trigger and not is_reply:
            await message.reply("Do you think I'm stupid")
            return

        if is_reply and is_mentioned and is_trigger:
            ref_msg_id = message.reference.message_id
            
            # 1. Dupe Check
            if ref_msg_id in self.quoted_messages: return

            try:
                ref_msg = await message.channel.fetch_message(ref_msg_id)
            except discord.NotFound: return

            # Check 2: Bot check
            # Allow bot owner to quote bots
            if ref_msg.author.bot and message.author.id != BOT_OWNER_ID:
                await message.reply("I cannot quote other bots (or myself).", delete_after=5)
                return
            if not ref_msg.content and not ref_msg.attachments and not ref_msg.embeds:
                await message.reply("There is no text/media content to quote!", delete_after=5)
                return

            # Prevent quoting a quote request (inception prevention)
            if "quote" in ref_msg.content.lower() and self.bot.user in ref_msg.mentions:
                 await message.reply("Nuh uh.")
                 return

            # 3. Cooldown & XP Logic
            # Check for Staff Bypass (Manage Messages)
            if not message.author.guild_permissions.manage_messages:
                XP_COST = 2000
                COOLDOWN_DURATION = 86400 # 24 hours
                
                async with aiosqlite.connect(self.db_path) as db:
                    await db.execute("CREATE TABLE IF NOT EXISTS quote_cooldowns (user_id INTEGER PRIMARY KEY, expires_at REAL)")
                    await db.commit()
                    
                    cursor = await db.execute("SELECT expires_at FROM quote_cooldowns WHERE user_id = ?", (message.author.id,))
                    cd_row = await cursor.fetchone()
                    current_time = time.time()
                    
                    # Check if Cooldown Active
                    if cd_row and cd_row[0] > current_time:
                        expires_at = cd_row[0]
                        mins_left = int((expires_at - current_time) / 60) + 1
                        
                        # Cooldown Active: Check affordability used for Prompt
                        cursor = await db.execute("SELECT xp, level FROM xp_data WHERE user_id = ?", (message.author.id,))
                        row = await cursor.fetchone()
                        current_xp = row[0] if row else 0
                        current_level = row[1] if row else 1
                        
                        def xp_for_level(lvl): return 140 * (lvl ** 2) - 100 * lvl
                        start_xp = xp_for_level(current_level)
                        
                        can_afford = (current_xp >= XP_COST) and ((current_xp - XP_COST) >= start_xp)
                        
                        if can_afford:
                            # Prompt
                            view = ConfirmBypassView(self, message.author.id, XP_COST, self.db_path, ref_msg, message)
                            await message.reply(f"⏳ False Cooldown active ({mins_left}m). **Pay {XP_COST} XP** to bypass?", view=view)
                        else:
                            # Just Cooldown
                            await message.reply(f"⏳ Cooldown active ({mins_left}m). Not enough XP to bypass.", delete_after=10)
                        return

                    # No Cooldown: Apply Cooldown and Proceed
                    new_expires = current_time + COOLDOWN_DURATION
                    await db.execute("INSERT OR REPLACE INTO quote_cooldowns (user_id, expires_at) VALUES (?, ?)", (message.author.id, new_expires))
                    await db.commit()
            
            # Execute
            await self.generate_and_send_quote(message, ref_msg)


    # ────────────────────────────────────────────────────────────────────────
    # Quote Catalogue
    # ────────────────────────────────────────────────────────────────────────

    @app_commands.command(name="quotes", description="View the quote catalogue")
    @app_commands.describe(user="Filter by user")
    async def quotes_command(self, interaction: discord.Interaction, user: discord.User = None):
        await interaction.response.defer(ephemeral=True)
        view = QuoteCatalogueView(self, interaction.user.id, user, self.db_path)
        if await view.load_data():
             await interaction.followup.send(embed=view.get_embed(), view=view, ephemeral=True)
        else:
             await interaction.followup.send("No quotes found!", ephemeral=True)


class QuoteCatalogueView(discord.ui.View):
    def __init__(self, cog, original_interactor_id, filter_user: discord.User, db_path: str):
        super().__init__(timeout=180)
        self.cog = cog
        self.interactor_id = original_interactor_id
        self.filter_user = filter_user
        self.db_path = db_path
        self.current_page = 0
        self.quotes = []
        
        # Helper to remove delete button if not owner
        if self.interactor_id != BOT_OWNER_ID:
            # Remove the query_button (Delete)
            # We need to find it by custom_id or known attribute if we rely on order.
            # Using loop is safest.
            self.remove_item(self.delete_button)

    async def load_data(self):
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            query = "SELECT * FROM quotes"
            params = []
            
            if self.filter_user:
                query += " WHERE quoted_user_id = ?"
                params.append(self.filter_user.id)
            
            query += " ORDER BY id DESC LIMIT 50" # Most recent 50
            
            async with db.execute(query, tuple(params)) as cursor:
                 self.quotes = await cursor.fetchall()
        
        return len(self.quotes) > 0

    def get_embed(self) -> discord.Embed:
        if not self.quotes:
            return discord.Embed(title="Empty", description="No quotes found.")
            
        data = self.quotes[self.current_page]
        
        # Calculate context
        quoter_id = data['user_id']
        quoted_id = data['quoted_user_id']
        timestamp = data['timestamp']
        img_url = data['image_url']
        
        embed = discord.Embed(color=0x2b2d31)
        if self.filter_user:
            embed.title = f"Quotes of {self.filter_user.display_name}"
        else:
            embed.title = "Quote Catalogue"
            
        embed.description = f"**Quoted by:** <@{quoter_id}>\n**Date:** <t:{int(timestamp)}:R>"
        embed.set_image(url=img_url)
        embed.set_footer(text=f"Page {self.current_page + 1}/{len(self.quotes)}")
        
        return embed

    @discord.ui.button(label="<", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.interactor_id: return
        
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.get_embed(), view=self)
        else:
            await interaction.response.defer()

    @discord.ui.button(label="🗑️", style=discord.ButtonStyle.danger)
    async def delete_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != BOT_OWNER_ID: 
            await interaction.response.send_message("You are not the owner.", ephemeral=True)
            return
            
        if not self.quotes: return
        
        # Get ID to delete
        quote_to_delete = self.quotes[self.current_page]
        quote_id = quote_to_delete['id']
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))
            await db.commit()
            
        # Remove from local list
        self.quotes.pop(self.current_page)
        
        # Adjust page if needed
        if self.current_page >= len(self.quotes):
            self.current_page = max(0, len(self.quotes) - 1)
            
        if not self.quotes:
            await interaction.response.edit_message(content="No quotes found.", embed=None, view=None)
        else:
            await interaction.response.edit_message(embed=self.get_embed(), view=self)

    @discord.ui.button(label=">", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.interactor_id: return
        
        if self.current_page < len(self.quotes) - 1:
            self.current_page += 1
            await interaction.response.edit_message(embed=self.get_embed(), view=self)
        else:
            await interaction.response.defer()

async def setup(bot):
    await bot.add_cog(QuoteCog(bot))
