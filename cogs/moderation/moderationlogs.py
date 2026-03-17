import discord
import aiosqlite
import re
from datetime import datetime, timezone
from discord.ext import commands


class ModerationLogsHistoryCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db_path = "data/moderation_logs.db"

    async def cog_load(self):
        """Initialize the database when the cog loads."""
        await self.setup_database()

    async def setup_database(self):
        """Creates the database table if it doesn't exist."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS moderation_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_type TEXT,
                    user_id TEXT,
                    user_name TEXT,
                    moderator_id TEXT,
                    moderator_name TEXT,
                    length TEXT,
                    reason TEXT,
                    timestamp INTEGER
                )
            """)
            await db.commit()

    @commands.Cog.listener()
    async def on_message(self, message):
        """Listens for new messages and logs moderation actions if applicable."""
        if message.embeds:
            for embed in message.embeds:
                data = await self.parse_embed(embed.to_dict(), message.guild)
                if data:
                    await self.save_to_db(data)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        """Listens for member updates and logs timeouts."""
        if before.timed_out_until == after.timed_out_until:
            return

        case_type = "Timeout" if after.timed_out_until else "Untimeout"
        user_id = str(after.id)
        user_name = after.name
        length = (
            f"<t:{int(after.timed_out_until.timestamp())}:R>"
            if after.timed_out_until else "None"
        )
        reason = "Timeout applied" if after.timed_out_until else "Timeout removed"
        timestamp = int(datetime.now(timezone.utc).timestamp())

        moderator_id = "Unknown"
        moderator_name = "Unknown"
        async for entry in after.guild.audit_logs(action=discord.AuditLogAction.member_update, limit=5):
            if entry.target.id == after.id and entry.user:
                moderator_id = str(entry.user.id)
                moderator_name = entry.user.name
                break

        data = {
            "case_type": case_type,
            "user_id": user_id,
            "user_name": user_name,
            "moderator_id": moderator_id,
            "moderator_name": moderator_name,
            "length": length,
            "reason": reason,
            "timestamp": timestamp,
        }
        await self.save_to_db(data)

        channel = self.bot.get_channel(1184998625055604866)
        if channel:
            embed = discord.Embed(
                title="Member Timeout" if after.timed_out_until else "Member Untimed Out",
                description=(
                    f"🔇 **{user_name}** has been timed out."
                    if after.timed_out_until else
                    f"🔊 **{user_name}**'s timeout has been removed."
                ),
                color=discord.Color.red() if after.timed_out_until else discord.Color.green(),
                timestamp=datetime.now(timezone.utc),
            )
            embed.set_thumbnail(url=after.display_avatar.url)
            embed.add_field(name="User", value=f"{user_name} ({user_id})", inline=True)
            embed.add_field(name="Moderator", value=f"{moderator_name} ({moderator_id})", inline=True)
            embed.add_field(name="Length", value=length, inline=True)
            embed.add_field(name="Reason", value=reason, inline=False)
            await channel.send(embed=embed)

    async def parse_embed(self, embed: dict, guild) -> dict | None:
        """Parse an embed to extract moderation log details."""
        case_type = None
        user_id = None
        user_name = None
        moderator_id = None
        moderator_name = None
        length = None
        reason = None
        timestamp = None

        author_name = embed.get("author", {}).get("name", "")
        fields = embed.get("fields", [])
        iso_timestamp = embed.get("timestamp")

        if iso_timestamp:
            try:
                dt = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
                timestamp = int(dt.timestamp())
            except ValueError:
                timestamp = int(datetime.now(timezone.utc).timestamp())

        if "warn" in author_name.lower():
            case_type = "Warn"
        elif "mute" in author_name.lower():
            case_type = "Mute"
        elif "ban" in author_name.lower():
            case_type = "Ban"
        elif "note" in embed.get("description", "").lower():
            case_type = "Note"

        if case_type in ("Warn", "Mute", "Ban"):
            for field in fields:
                fname = field["name"].lower()
                if fname == "user":
                    match = re.search(r"<@(\d+)>", field["value"])
                    user_id = match.group(1) if match else None
                    user_name = await self.get_user_name(user_id, guild) if user_id else "Unknown"
                elif fname == "moderator":
                    match = re.search(r"<@(\d+)>", field["value"])
                    moderator_id = match.group(1) if match else None
                    moderator_name = await self.get_user_name(moderator_id, guild) if moderator_id else "Unknown"
                elif fname == "length":
                    length = field["value"]
                elif fname == "reason":
                    reason = field["value"]

        elif case_type == "Note":
            description = embed.get("description", "")
            match = re.search(r"user:\s*(\d+)", description)
            user_id = match.group(1) if match else None
            user_name = await self.get_user_name(user_id, guild) if user_id else "Unknown"
            match = re.search(r"text:\s*(.+)", description)
            reason = match.group(1) if match else None
            moderator_name = embed.get("author", {}).get("name", "Unknown")

        if not case_type:
            return None

        return {
            "case_type": case_type,
            "user_id": user_id,
            "user_name": user_name,
            "moderator_id": moderator_id,
            "moderator_name": moderator_name,
            "length": length,
            "reason": reason,
            "timestamp": timestamp,
        }

    async def get_user_name(self, user_id: str, guild) -> str:
        """Fetch a user's name from their Discord ID."""
        try:
            if not guild:
                return "Unknown"
            user = guild.get_member(int(user_id)) or await guild.fetch_member(int(user_id))
            return user.name
        except Exception:
            return "Unknown"

    async def save_to_db(self, data: dict) -> None:
        """Save extracted data to the database."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO moderation_logs
                    (case_type, user_id, user_name, moderator_id, moderator_name, length, reason, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["case_type"], data["user_id"], data["user_name"],
                    data["moderator_id"], data["moderator_name"],
                    data["length"], data["reason"], data["timestamp"],
                ),
            )
            await db.commit()


async def setup(bot):
    await bot.add_cog(ModerationLogsHistoryCog(bot))
