import aiosqlite
import re
import os
import discord
from discord.ext import commands
from discord import app_commands, Interaction

from core.config import config

# ────────────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────────────

DB_PATH = config.get("questions_db_path", "data/questions.db")
TEST_GUILD_ID = config.get("guild_id", 982182985862377522)

# IDs
AUTHOR_ID = config.get("author_id", 482982660990566400)  # Guiltythree
QUESTION_CHANNEL_ID = config.get("question_channel_id", 982239576930258954)
ANSWER_CHANNEL_ID = config.get("answer_channel_id", 1255468209348415519)

# ────────────────────────────────────────────────────────────────────────────────
# Text Helpers
# ────────────────────────────────────────────────────────────────────────────────

def split_text(text: str, max_length: int = 1024) -> list[str]:
    """Split a long string into chunks of `max_length` characters, respecting word boundaries."""
    if not text:
        return []
    chunks = []
    while len(text) > max_length:
        split_index = text.rfind(' ', 0, max_length)
        if split_index == -1:
            split_index = max_length
        chunks.append(text[:split_index])
        text = text[split_index:].strip()
    chunks.append(text)
    return chunks

def clean_text(text: str) -> str:
    """Removes discord markdown and mentions for cleaner search previews."""
    # Remove mentions <@123>
    text = re.sub(r"<@!?&?\d+>", "", text)
    # Remove markdown bold/italic/code blocks
    text = re.sub(r"(\*\*|__|`|~~)", "", text)
    # Remove newlines and excess whitespace
    text = text.replace("\n", " ").strip()
    return text

def smart_truncate(content: str, query: str, max_length: int = 95) -> str:
    """
    Finds the query keywords in the content and returns a snippet 
    surrounding them, rather than just the start of the string.
    """
    clean_content = clean_text(content)
    lower_content = clean_content.lower()
    
    if not query:
        return clean_content[:max_length] + "..." if len(clean_content) > max_length else clean_content

    keywords = query.lower().split()
    start_index = -1
    
    # Find earliest occurrence of any keyword
    for word in keywords:
        idx = lower_content.find(word)
        if idx != -1:
            start_index = idx
            break
    
    if start_index == -1: 
        return clean_content[:max_length] + "..."

    # Context window: start 20 chars before the match
    offset = max(0, start_index - 20)
    snippet = clean_content[offset : offset + max_length]
    
    prefix = "..." if offset > 0 else ""
    suffix = "..." if (offset + max_length) < len(clean_content) else ""
    
    return f"{prefix}{snippet}{suffix}"

# ────────────────────────────────────────────────────────────────────────────────
# Cog Definition
# ────────────────────────────────────────────────────────────────────────────────

class AuthorRepliesCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.last_replied_question_id = None

    async def cog_load(self):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        await self._setup_database()

    def _get_db_path(self):
        return DB_PATH

    async def _setup_database(self):
        async with aiosqlite.connect(self._get_db_path()) as db:
            await db.execute("""
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user TEXT,
                question TEXT,
                reply TEXT,
                question_link TEXT,
                question_image TEXT,
                reply_image TEXT,
                embed_message_id TEXT
            )
            """)
            await db.commit()

    # ────────────────────────────────────────────────────────────────────────────────
    # Event Listeners
    # ────────────────────────────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        # Only listen in the Question Channel
        if message.channel.id == QUESTION_CHANNEL_ID:
            
            # 1. New Question (No Reference, Not from Author)
            if not message.reference and message.author.id != AUTHOR_ID:
                question_link = message.jump_url
                question_image = message.attachments[0].url if message.attachments else None
                
                async with aiosqlite.connect(self._get_db_path()) as db:
                    await db.execute(
                        "INSERT INTO questions (user, question, question_link, question_image) VALUES (?, ?, ?, ?)",
                        (message.author.name, message.content, question_link, question_image)
                    )
                    await db.commit()
            
            # 2. Author Reply (Has Reference, Is Author)
            elif message.reference and message.author.id == AUTHOR_ID:
                try:
                    ref_message = await message.channel.fetch_message(message.reference.message_id)
                except (discord.NotFound, discord.HTTPException):
                    return # Original question deleted or inaccessible

                async with aiosqlite.connect(self._get_db_path()) as db:
                    # Find the question in DB by matching content
                    # Note: Ideally we would match by Message ID, but schema uses content currently.
                    # Upgrading schema to store original_msg_id is recommended for V2.
                    async with db.execute(
                        "SELECT id, user, question, question_link, question_image, embed_message_id FROM questions WHERE question = ?", 
                        (ref_message.content,)
                    ) as cursor:
                         row = await cursor.fetchone()

                    if row:
                        q_id, user, question, q_link, q_img, embed_msg_id = row
                        reply_image = message.attachments[0].url if message.attachments else None
                        
                        await db.execute(
                            "UPDATE questions SET reply = ?, reply_image = ? WHERE id = ?", 
                            (message.content, reply_image, q_id)
                        )
                        await db.commit()

                        # Post/Update the Embed in Answer Channel
                        await self.post_reply(
                            message.guild, user, question, message.content, 
                            q_link, q_img, reply_image, embed_msg_id, q_id
                        )
                        self.last_replied_question_id = q_id

            # 3. Author Follow-up (Double Texting)
            elif message.author.id == AUTHOR_ID:
                if self.last_replied_question_id:
                    async with aiosqlite.connect(self._get_db_path()) as db:
                        async with db.execute(
                            "SELECT embed_message_id, reply FROM questions WHERE id = ?", 
                            (self.last_replied_question_id,)
                        ) as cursor:
                            row = await cursor.fetchone()
                    
                        if row and row[0]:
                            embed_msg_id, current_reply = row
                            
                            # Update DB with appended text so search finds it
                            new_reply_text = f"{current_reply}\n\n{message.content}"
                            await db.execute("UPDATE questions SET reply = ? WHERE id = ?", (new_reply_text, self.last_replied_question_id))
                            await db.commit()

                            # Update Discord Embed
                            answer_channel = message.guild.get_channel(ANSWER_CHANNEL_ID)
                            if answer_channel:
                                try:
                                    embed_msg = await answer_channel.fetch_message(embed_msg_id)
                                    embed = embed_msg.embeds[0]
                                    embed.add_field(name="Follow-Up:", value=message.content[:1024], inline=False)
                                    await embed_msg.edit(embed=embed)
                                except discord.NotFound:
                                    pass

    # ────────────────────────────────────────────────────────────────────────────────
    # Embed Logic
    # ────────────────────────────────────────────────────────────────────────────────

    async def post_reply(self, guild, user, question, reply, q_link, q_img, r_img, embed_msg_id, q_id):
        channel = guild.get_channel(ANSWER_CHANNEL_ID)
        if not channel:
            return

        # View with "Jump" button
        view = discord.ui.View()
        if q_link:
            view.add_item(discord.ui.Button(label="Jump to Question", url=q_link, style=discord.ButtonStyle.link))

        # Check if we need to Edit existing or Create new
        embed_message = None
        if embed_msg_id:
            try:
                # Need to convert ID to int if stored as text
                embed_message = await channel.fetch_message(int(embed_msg_id))
            except (discord.NotFound, ValueError, TypeError):
                embed_msg_id = None # Logic reset: create new if old one is gone

        # --- UPDATE EXISTING ---
        if embed_message:
            embed = embed_message.embeds[0]
            # We append the new reply logic or overwrite depending on preference.
            # Here we overwrite the reply fields to keep it clean if the author edited the message,
            # but for double-texting logic handled in on_message, it adds fields.
            
            # Clear old reply fields (simple heuristic: remove fields starting with Reply)
            embed.clear_fields()
            
            # Re-add Question (since we cleared all)
            q_chunks = split_text(question)
            for i, chunk in enumerate(q_chunks):
                embed.add_field(name="Question:" if i==0 else "\u200b", value=chunk, inline=False)
                
            # Add New Reply
            r_chunks = split_text(reply)
            for i, chunk in enumerate(r_chunks):
                embed.add_field(name="<:g3:1309754883137863760> Guiltythree:" if i==0 else "\u200b", value=chunk, inline=False)

            if r_img:
                embed.set_image(url=r_img)
            
            await embed_message.edit(embed=embed, view=view)

        # --- CREATE NEW ---
        else:
            embed = discord.Embed(title="Author's Reply", color=0x00A2E8)
            embed.set_footer(text=f"Asked by {user} • ID: {q_id}", icon_url=guild.icon.url if guild.icon else None)
            embed.timestamp = discord.utils.utcnow()

            # Question
            q_chunks = split_text(question)
            for i, chunk in enumerate(q_chunks):
                embed.add_field(name="Question:" if i==0 else "\u200b", value=chunk, inline=False)

            # Reply
            r_chunks = split_text(reply)
            for i, chunk in enumerate(r_chunks):
                embed.add_field(name="<:g3:1309754883137863760> Guiltythree:" if i==0 else "\u200b", value=chunk, inline=False)

            # Images
            if q_img:
                embed.add_field(name="Attachments:", value="[Question Image attached below]", inline=False)
                # If reply has image, question goes to thumb, otherwise question is main image
                if r_img:
                    embed.set_thumbnail(url=q_img)
                    embed.set_image(url=r_img)
                else:
                    embed.set_image(url=q_img)
            elif r_img:
                embed.set_image(url=r_img)

            sent_msg = await channel.send(embed=embed, view=view)
            
            # Save the new Embed ID
            async with aiosqlite.connect(self._get_db_path()) as db:
                await db.execute("UPDATE questions SET embed_message_id = ? WHERE id = ?", (sent_msg.id, q_id))
                await db.commit()

    # ────────────────────────────────────────────────────────────────────────────────
    # Search Commands
    # ────────────────────────────────────────────────────────────────────────────────

    qsearch_group = app_commands.Group(name="find", description="Search database", guild_ids=[TEST_GUILD_ID])

    @qsearch_group.command(name="question", description="Search for a specific question")
    @app_commands.describe(query="Search text or select an ID")
    async def search_question(
        self, 
        interaction: Interaction, 
        query: str
    ):
        await interaction.response.defer()
        
        async with aiosqlite.connect(self._get_db_path()) as db:
            # 1. Direct ID Lookup
            if query.isdigit():
                async with db.execute(
                    "SELECT user, question, reply, question_link, question_image, reply_image FROM questions WHERE id = ?", 
                    (query,)
                ) as cursor:
                    row = await cursor.fetchone()
            # 2. Text Search (Fallout)
            else:
                clean_q = f"%{query}%"
                async with db.execute(
                    """SELECT user, question, reply, question_link, question_image, reply_image 
                       FROM questions 
                       WHERE (question LIKE ? OR reply LIKE ?) AND reply IS NOT NULL 
                       LIMIT 1""", 
                    (clean_q, clean_q)
                ) as cursor:
                    row = await cursor.fetchone()

        if not row:
            await interaction.followup.send(f"❌ No results found for: `{query}`.", ephemeral=True)
            return

        user, q_text, reply, q_link, q_img, r_img = row

        # Build Result Embed
        embed = discord.Embed(
            title=f"Search Result: {user}",
            description=f"[Jump to Original Question]({q_link})" if q_link else None,
            color=0x90EE90
        )

        for i, chunk in enumerate(split_text(q_text)):
            embed.add_field(name="Question" if i==0 else "\u200b", value=chunk, inline=False)

        if reply:
            for i, chunk in enumerate(split_text(reply)):
                embed.add_field(name="<:g3:1309754883137863760> Reply" if i==0 else "\u200b", value=chunk, inline=False)
        else:
            embed.add_field(name="Status", value="*No reply recorded yet.*", inline=False)

        if q_img: embed.set_thumbnail(url=q_img)
        if r_img: embed.set_image(url=r_img)

        embed.set_footer(text=f"Search Query: {query}")
        await interaction.followup.send(embed=embed)

    @search_question.autocomplete("query")
    async def autocomplete_question(self, interaction: Interaction, current: str) -> list[app_commands.Choice[str]]:
        async with aiosqlite.connect(self._get_db_path()) as db:
            if not current:
                # Default: Show last 25 answered questions
                async with db.execute("SELECT id, question FROM questions WHERE reply IS NOT NULL ORDER BY id DESC LIMIT 25") as cursor:
                     rows = await cursor.fetchall()
            else:
                # Fetch all answered questions (efficient enough for <10k rows)
                async with db.execute("SELECT id, question FROM questions WHERE reply IS NOT NULL") as cursor:
                    rows = await cursor.fetchall()

        results = []
        keywords = current.lower().split()
        
        count = 0
        for r_id, r_question in rows:
            # Python-side filtering allows for better "contains all words" logic than simple SQL LIKE
            if all(k in r_question.lower() for k in keywords):
                results.append((r_id, r_question))
                count += 1
                if count >= 25: break

        choices = []
        for q_id, q_text in results:
            snippet = smart_truncate(q_text, current)
            label = f"#{q_id}: {snippet}"
            # Discord limit is 100 chars for label
            if len(label) > 100:
                label = label[:97] + "..."
            
            choices.append(app_commands.Choice(name=label, value=str(q_id)))
        
        return choices

async def setup(bot):
    await bot.add_cog(AuthorRepliesCog(bot))