import nextcord
from nextcord.ext import commands
import sqlite3

# Replace these constants with your specific setup
AUTHOR_ID = 482982660990566400  # Author's ID
QUESTION_CHANNEL_ID = 982239576930258954  # Channel ID to scan for questions and answers
DATABASE_FILE = "questions.db"

class HistoryImporter(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.conn = sqlite3.connect(DATABASE_FILE)
        self.c = self.conn.cursor()
        self.setup_database()

    def setup_database(self):
        """Ensure the database is ready to receive data."""
        self.c.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user TEXT,
            question TEXT,
            reply TEXT,
            question_link TEXT,
            question_image TEXT,
            reply_image TEXT,
            embed_message_id TEXT,
            answer_link TEXT
        )
        """)
        self.conn.commit()

    # @commands.command(name="import_history", description="Import historical messages into the database.")
    # async def import_history(self, ctx):
    #     """Command to import historical messages into the database."""
    #     channel = self.bot.get_channel(QUESTION_CHANNEL_ID)

    #     if not channel:
    #         await ctx.send("Specified channel not found!")
    #         return

    #     await ctx.send("Starting to import messages... This may take a while.")

    #     total_messages = 0
    #     questions_added = 0
    #     replies_added = 0
    #     updates_made = 0

    #     # Dictionary to track last processed question-reply association
    #     last_question_by_id = {}

    #     async for message in channel.history(limit=None, oldest_first=True):  # Process in chronological order
    #         total_messages += 1

    #         if message.author.bot:
    #             continue

    #         if message.author.id != AUTHOR_ID and not message.reference:  # Identify as a question
    #             question_link = f"https://discord.com/channels/{message.guild.id}/{message.channel.id}/{message.id}"
    #             question_image = message.attachments[0].url if message.attachments else None

    #             # Check if the question already exists in the database
    #             self.c.execute("SELECT id FROM questions WHERE question = ?", (message.content,))
    #             existing_question = self.c.fetchone()

    #             if not existing_question:  # Insert new question if it doesn't exist
    #                 self.c.execute(
    #                     "INSERT INTO questions (user, question, question_link, question_image) VALUES (?, ?, ?, ?)",
    #                     (message.author.name, message.content, question_link, question_image)
    #                 )
    #                 self.conn.commit()
    #                 question_id = self.c.lastrowid
    #                 questions_added += 1
    #             else:  # Get the existing question ID
    #                 question_id = existing_question[0]
    #                 updates_made += 1

    #             # Track the question for replies
    #             last_question_by_id[message.id] = question_id

    #         elif message.author.id == AUTHOR_ID:  # Author's message
    #             if message.reference:  # This is a reply to a question
    #                 ref_message_id = message.reference.message_id
    #                 question_id = last_question_by_id.get(ref_message_id)

    #                 if question_id:
    #                     reply_image = message.attachments[0].url if message.attachments else None
    #                     answer_link = f"https://discord.com/channels/{message.guild.id}/{message.channel.id}/{message.id}"

    #                     # Update the question with the reply and answer link
    #                     self.c.execute("""
    #                         UPDATE questions 
    #                         SET reply = ?, reply_image = ?, answer_link = ? 
    #                         WHERE id = ?
    #                     """, (message.content, reply_image, answer_link, question_id))
    #                     self.conn.commit()
    #                     replies_added += 1

    #                     # Track this question-reply association for follow-ups
    #                     last_question_by_id[message.id] = question_id

    #             elif message.id in last_question_by_id:  # Follow-up to a reply
    #                 question_id = last_question_by_id[message.id]

    #                 self.c.execute("SELECT reply FROM questions WHERE id = ?", (question_id,))
    #                 current_reply = self.c.fetchone()[0]

    #                 # Append the follow-up content to the existing reply
    #                 updated_reply = f"{current_reply}\n\n{message.content}"
    #                 followup_image = message.attachments[0].url if message.attachments else None

    #                 # Update the database with the follow-up content and image if provided
    #                 self.c.execute("""
    #                     UPDATE questions 
    #                     SET reply = ?, reply_image = ? 
    #                     WHERE id = ?
    #                 """, (updated_reply, followup_image or current_reply, question_id))
    #                 self.conn.commit()
    #                 replies_added += 1

    #         # Send progress updates every 1000 messages
    #         if total_messages % 1000 == 0:
    #             await ctx.send(
    #                 f"Processed {total_messages} messages so far. "
    #                 f"Questions added: {questions_added}, Replies added: {replies_added}, Updates made: {updates_made}."
    #             )

    #     await ctx.send(
    #         f"Message import completed! Total messages processed: {total_messages}. "
    #         f"Questions added: {questions_added}, Replies added: {replies_added}, Updates made: {updates_made}."
    #     )

# Add the Cog to the bot
def setup(bot):
    bot.add_cog(HistoryImporter(bot))
