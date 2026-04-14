# cogs/community/reddit_mirror/cog.py
"""Reddit Mirror cog — mirrors a subreddit into a Discord Forum Channel."""

import logging
import time

import aiohttp
import discord
from discord import app_commands, Interaction, ButtonStyle
from discord.ext import commands, tasks
from discord.ui import LayoutView, Container, TextDisplay, ActionRow, Button

from core.config import config
from core.guild_settings import GuildSettings
from helpers import is_staff

from .config import (
    POST_POLL_INTERVAL, COMMENT_POLL_INTERVAL, MODMAIL_POLL_INTERVAL,
    ACTIVE_THREAD_WINDOW_H, EMBED_COLOR, MAX_EMBED_DESC, MAX_CONTENT,
)
from .db import MirrorDB
from .reddit_client import RedditClient

logger = logging.getLogger(__name__)


# ── Mod Action View (Components V2, persistent) ─────────────────────────────

class ModActionView(LayoutView):
    """Persistent Approve / Remove buttons attached to each mirrored post."""

    def __init__(self, cog: "RedditMirrorCog", reddit_post_id: str):
        super().__init__(timeout=None)
        self.cog = cog
        self.reddit_post_id = reddit_post_id
        self._build()

    def _build(self):
        self.clear_items()
        container = Container(accent_color=discord.Color(EMBED_COLOR))
        row = ActionRow()
        approve_btn = Button(
            label="Approve", style=ButtonStyle.success,
            custom_id=f"mirror:approve:{self.reddit_post_id}",
        )
        approve_btn.callback = self._approve
        row.add_item(approve_btn)
        remove_btn = Button(
            label="Remove", style=ButtonStyle.danger,
            custom_id=f"mirror:remove:{self.reddit_post_id}",
        )
        remove_btn.callback = self._remove
        row.add_item(remove_btn)
        container.add_item(row)
        self.add_item(container)

    async def interaction_check(self, interaction: Interaction) -> bool:
        return await is_staff(interaction, quiet=True)

    async def _approve(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            await self.cog.reddit.approve_post(self.reddit_post_id)
            await interaction.followup.send(
                f"Approved post `{self.reddit_post_id}` on Reddit.", ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Failed to approve: {e}", ephemeral=True)

    async def _remove(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            await self.cog.reddit.remove_post(self.reddit_post_id)
            await interaction.followup.send(
                f"Removed post `{self.reddit_post_id}` on Reddit.", ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Failed to remove: {e}", ephemeral=True)


# ── Helper: send via webhook ─────────────────────────────────────────────────

async def _webhook_send(webhook_url: str, *, username: str, avatar_url: str | None = None,
                        content: str | None = None, embed: discord.Embed | None = None,
                        thread: discord.Thread | None = None,
                        thread_name: str | None = None,
                        wait: bool = True) -> discord.WebhookMessage | None:
    """Send a message via a Discord webhook. Returns the message if wait=True."""
    async with aiohttp.ClientSession() as session:
        wh = discord.Webhook.from_url(webhook_url, session=session)
        kwargs = {"username": username[:80], "wait": wait}
        if avatar_url:
            kwargs["avatar_url"] = avatar_url
        if content:
            kwargs["content"] = content[:MAX_CONTENT]
        if embed:
            kwargs["embed"] = embed
        if thread:
            kwargs["thread"] = thread
        if thread_name:
            kwargs["thread_name"] = thread_name[:100]
        try:
            return await wh.send(**kwargs)
        except Exception:
            logger.exception("Webhook send failed")
            return None


# ── The Cog ──────────────────────────────────────────────────────────────────

class RedditMirrorCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = MirrorDB()
        self.reddit = RedditClient()
        self._webhook_url: str = config.get("reddit_webhook_url", "")
        self._stats = {"posts": 0, "comments": 0, "modmail": 0, "errors": 0}
        self._last_sync: float = 0

    async def cog_load(self):
        await self.db.connect()
        await self.reddit.start()
        self.poll_posts.start()
        self.poll_comments.start()
        self.poll_modmail.start()
        logger.info("RedditMirrorCog loaded — polling started")

    # ── Persistent mod-action handler ────────────────────────────────────────
    # ModActionView uses dynamic custom_ids (mirror:approve:<post_id>), so a
    # single add_view(__persist__) won't match real IDs after restart.  Instead
    # we listen for all component interactions and dispatch matching ones here.

    @commands.Cog.listener("on_interaction")
    async def _on_mod_action(self, interaction: Interaction):
        if interaction.type != discord.InteractionType.component:
            return
        cid = interaction.data.get("custom_id", "")
        if not cid.startswith("mirror:"):
            return

        parts = cid.split(":", 2)  # ["mirror", "approve"/"remove", "<post_id>"]
        if len(parts) != 3:
            return
        action, post_id = parts[1], parts[2]
        if action not in ("approve", "remove"):
            return

        if not await is_staff(interaction, quiet=True):
            return

        await interaction.response.defer(ephemeral=True)
        try:
            if action == "approve":
                await self.reddit.approve_post(post_id)
                await interaction.followup.send(
                    f"Approved post `{post_id}` on Reddit.", ephemeral=True,
                )
            else:
                await self.reddit.remove_post(post_id)
                await interaction.followup.send(
                    f"Removed post `{post_id}` on Reddit.", ephemeral=True,
                )
        except Exception as e:
            await interaction.followup.send(f"Failed to {action}: {e}", ephemeral=True)

    async def cog_unload(self):
        self.poll_posts.cancel()
        self.poll_comments.cancel()
        self.poll_modmail.cancel()
        await self.reddit.close()
        await self.db.close()

    # ── Channel helpers ──────────────────────────────────────────────────────

    async def _forum_channel(self) -> discord.ForumChannel | None:
        guild = self.bot.guilds[0] if self.bot.guilds else None
        if not guild:
            return None
        gid = config.get("guild_id", guild.id)
        ch_id = await GuildSettings.get_channel(gid, "reddit_forum")
        if not ch_id:
            return None
        ch = self.bot.get_channel(ch_id)
        return ch if isinstance(ch, discord.ForumChannel) else None

    async def _modmail_channel(self) -> discord.TextChannel | None:
        guild = self.bot.guilds[0] if self.bot.guilds else None
        if not guild:
            return None
        gid = config.get("guild_id", guild.id)
        ch_id = await GuildSettings.get_channel(gid, "reddit_modmail")
        if not ch_id:
            return None
        ch = self.bot.get_channel(ch_id)
        return ch if isinstance(ch, discord.TextChannel) else None

    # ── Post Polling ─────────────────────────────────────────────────────────

    @tasks.loop(seconds=POST_POLL_INTERVAL)
    async def poll_posts(self):
        try:
            forum = await self._forum_channel()
            if not forum or not self._webhook_url:
                return

            posts = await self.reddit.fetch_new_posts()
            for post in reversed(posts):  # oldest first
                if await self.db.has_post(post["id"]):
                    continue

                # Build embed
                desc = post["selftext"][:MAX_EMBED_DESC] if post["selftext"] else ""
                if post["link_url"]:
                    desc = f"[Link]({post['link_url']})\n\n{desc}"

                embed = discord.Embed(
                    title=post["title"][:256],
                    url=post["url"],
                    description=desc or None,
                    color=EMBED_COLOR,
                )
                if post["flair"]:
                    embed.add_field(name="Flair", value=post["flair"], inline=True)
                embed.add_field(name="Score", value=str(post["score"]), inline=True)
                embed.set_footer(text=f"r/{config.get('reddit_subreddit', '')} • u/{post['author']}")

                # Get author avatar
                avatar = await self.reddit.get_author_icon(post["author"]) if post["author"] != "[deleted]" else None

                # Create forum thread via webhook
                thread_name = post["title"][:100]
                msg = await _webhook_send(
                    self._webhook_url,
                    username=f"u/{post['author']}",
                    avatar_url=avatar,
                    embed=embed,
                    thread_name=thread_name,
                    wait=True,
                )
                if not msg:
                    self._stats["errors"] += 1
                    continue

                thread = msg.thread or self.bot.get_channel(msg.channel.id)

                # Send mod action buttons in the thread
                if thread and isinstance(thread, discord.Thread):
                    view = ModActionView(self, post["id"])
                    try:
                        await thread.send(view=view)
                    except Exception:
                        logger.exception("Failed to send mod action view in thread")

                await self.db.add_post(
                    post["id"], msg.channel.id, msg.id,
                    post["author"], post["created_utc"],
                )
                self._stats["posts"] += 1

            self._last_sync = time.time()

        except Exception:
            self._stats["errors"] += 1
            logger.exception("poll_posts failed")

    @poll_posts.before_loop
    async def _before_posts(self):
        await self.bot.wait_until_ready()

    # ── Comment Polling ──────────────────────────────────────────────────────

    @tasks.loop(seconds=COMMENT_POLL_INTERVAL)
    async def poll_comments(self):
        try:
            if not self._webhook_url:
                return

            cutoff = time.time() - (ACTIVE_THREAD_WINDOW_H * 3600)
            recent_posts = await self.db.get_recent_posts(cutoff)

            for post_row in recent_posts:
                comments = await self.reddit.fetch_comments(post_row["reddit_id"])
                thread = self.bot.get_channel(post_row["discord_thread_id"])
                if not thread or not isinstance(thread, discord.Thread):
                    continue

                for comment in comments:
                    if await self.db.has_comment(comment["id"]):
                        continue

                    body = comment["body"][:MAX_CONTENT]
                    if comment["parent_author"]:
                        body = f"> replying to u/{comment['parent_author']}\n\n{body}"

                    avatar = await self.reddit.get_author_icon(comment["author"]) if comment["author"] != "[deleted]" else None

                    msg = await _webhook_send(
                        self._webhook_url,
                        username=f"u/{comment['author']}",
                        avatar_url=avatar,
                        content=body,
                        thread=thread,
                        wait=True,
                    )
                    if msg:
                        await self.db.add_comment(
                            comment["id"], post_row["reddit_id"], msg.id, comment["author"],
                        )
                        self._stats["comments"] += 1

        except Exception:
            self._stats["errors"] += 1
            logger.exception("poll_comments failed")

    @poll_comments.before_loop
    async def _before_comments(self):
        await self.bot.wait_until_ready()

    # ── Modmail Polling ──────────────────────────────────────────────────────

    @tasks.loop(seconds=MODMAIL_POLL_INTERVAL)
    async def poll_modmail(self):
        try:
            modmail_ch = await self._modmail_channel()
            if not modmail_ch:
                return

            conversations = await self.reddit.fetch_modmail()
            for convo in conversations:
                existing = await self.db.get_modmail(convo["id"])

                if not existing:
                    # Create a new thread
                    thread = await modmail_ch.create_thread(
                        name=f"[Modmail] {convo['subject'][:90]}",
                        type=discord.ChannelType.private_thread,
                    )
                    last_msg_id = None
                else:
                    thread = self.bot.get_channel(existing["discord_thread_id"])
                    last_msg_id = existing["last_message_id"]
                    if not thread:
                        continue

                # Post new messages
                new_last_id = last_msg_id
                for msg in convo["messages"]:
                    if last_msg_id and msg["id"] <= last_msg_id:
                        continue
                    content = f"**u/{msg['author']}**:\n{msg['body'][:MAX_CONTENT]}"
                    try:
                        await thread.send(content=content)
                        new_last_id = msg["id"]
                    except Exception:
                        logger.exception("Failed to send modmail message in thread")
                        break  # stop here; retry this message next poll cycle

                if new_last_id:
                    await self.db.upsert_modmail(convo["id"], thread.id, convo["subject"], new_last_id)
                    self._stats["modmail"] += 1

        except Exception:
            self._stats["errors"] += 1
            logger.exception("poll_modmail failed")

    @poll_modmail.before_loop
    async def _before_modmail(self):
        await self.bot.wait_until_ready()

    # ── Slash Commands ───────────────────────────────────────────────────────

    mirror = app_commands.Group(name="mirror", description="Reddit Mirror commands")

    @mirror.command(name="status", description="Show Reddit Mirror polling stats")
    async def mirror_status(self, interaction: Interaction):
        last = f"<t:{int(self._last_sync)}:R>" if self._last_sync else "Never"
        view = LayoutView()
        container = Container(accent_color=discord.Color(EMBED_COLOR))
        container.add_item(TextDisplay("# Reddit Mirror Status"))
        container.add_item(TextDisplay(
            f"**Last sync:** {last}\n"
            f"**Posts mirrored:** {self._stats['posts']}\n"
            f"**Comments mirrored:** {self._stats['comments']}\n"
            f"**Modmail threads:** {self._stats['modmail']}\n"
            f"**Errors:** {self._stats['errors']}\n\n"
            f"**Polling:** posts ({POST_POLL_INTERVAL}s) | "
            f"comments ({COMMENT_POLL_INTERVAL}s) | "
            f"modmail ({MODMAIL_POLL_INTERVAL}s)"
        ))
        view.add_item(container)
        await interaction.response.send_message(view=view, ephemeral=True)

    @mirror.command(name="sync", description="Force an immediate sync cycle")
    @app_commands.check(is_staff)
    async def mirror_sync(self, interaction: Interaction):
        await interaction.response.defer(ephemeral=True)
        # Manually invoke all three loops
        await self.poll_posts()
        await self.poll_comments()
        await self.poll_modmail()
        await interaction.followup.send("Sync complete.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(RedditMirrorCog(bot))
