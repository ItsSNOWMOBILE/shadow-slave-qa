# import re
# import sqlite3
# import nextcord
# from nextcord.ext import commands

# class LeaderboardProcessor(commands.Cog):
#     def __init__(self, bot):
#         self.bot = bot

#     def extract_username(self, line: str) -> str:
#         """
#         Given a leaderboard entry line, remove formatting and emojis to return the username.
#         """
#         line = line.strip()
#         # Remove known emoji prefixes
#         for prefix in [":first_place:", ":second_place:", ":third_place:"]:
#             if line.startswith(prefix):
#                 return line.replace(prefix, "").strip()
#         # Remove bold rank if present, e.g., "**#4** username"
#         m = re.match(r"^\*\*#\d+\*\*\s+(.*)", line)
#         if m:
#             return m.group(1).strip()
#         return line

#     def extract_value(self, line: str, unit: str):
#         """
#         Extracts the numeric value from a line. It looks for text between backticks and removes
#         commas and the unit (if present). Returns an integer or None.
#         """
#         m = re.search(r'`([^`]+)`', line)
#         if not m:
#             return None
#         value_str = m.group(1)
#         # Assume the value is the first part, e.g., "5,794,845 credits"
#         parts = value_str.split()
#         if not parts:
#             return None
#         number_str = parts[0].replace(",", "")
#         try:
#             return int(number_str)
#         except ValueError:
#             return None

#     def parse_leaderboard_embed(self, embed: nextcord.Embed, guild: nextcord.Guild):
#         """
#         Determines which leaderboard is being processed based on the embed title and parses the
#         embed description to extract a list of entries in the format: (member_id, value).
#         Returns a tuple: (table_name, column_name, list_of_entries)
#         """
#         title = embed.title or ""
#         # Determine which leaderboard this is
#         if "Daily Leaderboard" in title:
#             table, column, unit = "daily", "streak", "days"
#         elif "Balance Leaderboard" in title:
#             table, column, unit = "coins", "balance", "credits"
#         elif "Reputation Leaderboard" in title:
#             table, column, unit = "reputation", "rep", "reputation"
#         else:
#             return None  # Not a recognized leaderboard

#         # Process the embed description.
#         # Remove the "View the [online leaderboard](...)" line and any empty lines.
#         raw_lines = embed.description.split("\n")
#         lines = [line for line in raw_lines if line.strip() and not line.startswith("View the")]
#         entries = []
#         # Process in pairs (username line followed by data line)
#         for i in range(0, len(lines), 2):
#             if i + 1 >= len(lines):
#                 break
#             username_line = lines[i]
#             data_line = lines[i+1]
#             username = self.extract_username(username_line)
#             value = self.extract_value(data_line, unit)
#             if username is None or value is None:
#                 continue
#             # Try to match the username with a member in the guild (case-insensitive)
#             member = next((m for m in guild.members if m.name.lower() == username.lower()), None)
#             if not member:
#                 print(f"Member not found for username: {username}")
#                 continue
#             entries.append((member.id, value))
#         return table, column, entries

#     async def process_leaderboard_embed(self, embed: nextcord.Embed, guild: nextcord.Guild):
#         result = self.parse_leaderboard_embed(embed, guild)
#         if not result:
#             return
#         table, column, entries = result
#         if not entries:
#             return

#         # Update the database with the new values.
#         conn = sqlite3.connect("maki.db")
#         cursor = conn.cursor()
#         for user_id, value in entries:
#             # Using INSERT OR REPLACE assumes the table uses user_id as a primary key.
#             query = f"INSERT OR REPLACE INTO {table} (user_id, {column}) VALUES (?, ?)"
#             cursor.execute(query, (user_id, value))
#         conn.commit()
#         conn.close()
#         print(f"Updated {len(entries)} entries in table '{table}'.")

#     async def process_leaderboard_message(self, message: nextcord.Message):
#         # Only process messages from the specific webhook.
#         if message.author.id == 563434444321587202:
#             if not message.embeds:
#                 return
#             guild = message.guild
#             if guild is None:
#                 return
#             for embed in message.embeds:
#                 title = embed.title or ""
#                 if any(x in title for x in ["Daily Leaderboard", "Balance Leaderboard", "Reputation Leaderboard"]):
#                     await self.process_leaderboard_embed(embed, guild)

#     @commands.Cog.listener()
#     async def on_message(self, message: nextcord.Message):
#         await self.process_leaderboard_message(message)

#     @commands.Cog.listener()
#     async def on_message_edit(self, before: nextcord.Message, after: nextcord.Message):
#         await self.process_leaderboard_message(after)

# def setup(bot):
#     bot.add_cog(LeaderboardProcessor(bot))
