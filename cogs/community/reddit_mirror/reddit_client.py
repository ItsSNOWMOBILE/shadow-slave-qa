# cogs/community/reddit_mirror/reddit_client.py
"""Async Reddit API wrapper using asyncpraw."""

import logging
from typing import Optional

import asyncpraw
import asyncpraw.models

from core.config import config

logger = logging.getLogger(__name__)


class RedditClient:
    """Thin async wrapper around asyncpraw for the mirror cog."""

    def __init__(self):
        self._reddit: Optional[asyncpraw.Reddit] = None
        self._subreddit_name: str = config.get("reddit_subreddit", "")

    async def start(self):
        """Initialize the asyncpraw session."""
        self._reddit = asyncpraw.Reddit(
            client_id=config.get("reddit_client_id", ""),
            client_secret=config.get("reddit_client_secret", ""),
            username=config.get("reddit_username", ""),
            password=config.get("reddit_password", ""),
            user_agent=config.get("reddit_user_agent", "discord-mirror:v1.0"),
        )
        logger.info("Reddit client initialized for r/%s", self._subreddit_name)

    async def close(self):
        """Close the asyncpraw session."""
        if self._reddit:
            await self._reddit.close()
            self._reddit = None

    # ── Posts ────────────────────────────────────────────────────────────────

    async def fetch_new_posts(self, limit: int = 25) -> list[dict]:
        """Fetch newest posts from the subreddit. Returns list of post dicts."""
        try:
            subreddit = await self._reddit.subreddit(self._subreddit_name)
            posts = []
            async for submission in subreddit.new(limit=limit):
                posts.append({
                    "id": submission.id,
                    "title": submission.title,
                    "author": str(submission.author) if submission.author else "[deleted]",
                    "selftext": submission.selftext or "",
                    "url": f"https://reddit.com{submission.permalink}",
                    "score": submission.score,
                    "flair": submission.link_flair_text,
                    "created_utc": submission.created_utc,
                    "is_self": submission.is_self,
                    "link_url": submission.url if not submission.is_self else None,
                    "thumbnail": submission.thumbnail if submission.thumbnail not in ("self", "default", "nsfw", "") else None,
                })
            return posts
        except Exception:
            logger.exception("Failed to fetch new posts from r/%s", self._subreddit_name)
            return []

    # ── Comments ─────────────────────────────────────────────────────────────

    async def fetch_comments(self, post_id: str) -> list[dict]:
        """Fetch flattened comment list for a post."""
        try:
            submission = await self._reddit.submission(id=post_id)
            await submission.comments.replace_more(limit=0)  # skip "load more" stubs
            comments = []
            for comment in submission.comments.list():  # flattened
                parent_author = None
                if comment.parent_id.startswith("t1_"):
                    # It's a reply to another comment — resolve parent author
                    parent_id = comment.parent_id[3:]
                    parent = next((c for c in comments if c["id"] == parent_id), None)
                    if parent:
                        parent_author = parent["author"]
                comments.append({
                    "id": comment.id,
                    "author": str(comment.author) if comment.author else "[deleted]",
                    "body": comment.body or "",
                    "parent_author": parent_author,
                    "created_utc": comment.created_utc,
                })
            return comments
        except Exception:
            logger.exception("Failed to fetch comments for post %s", post_id)
            return []

    # ── Modmail ──────────────────────────────────────────────────────────────

    async def fetch_modmail(self) -> list[dict]:
        """Fetch recent modmail conversations."""
        try:
            subreddit = await self._reddit.subreddit(self._subreddit_name)
            conversations = []
            async for convo in subreddit.modmail.conversations(limit=25):
                messages = []
                for msg in convo.messages:
                    messages.append({
                        "id": msg.id,
                        "author": str(msg.author) if msg.author else "[unknown]",
                        "body": msg.body_markdown or msg.body or "",
                        "date": msg.date,
                    })
                conversations.append({
                    "id": convo.id,
                    "subject": convo.subject or "(no subject)",
                    "messages": messages,
                })
            return conversations
        except Exception:
            logger.exception("Failed to fetch modmail for r/%s", self._subreddit_name)
            return []

    async def reply_modmail(self, conversation_id: str, body: str):
        """Reply to a modmail conversation."""
        try:
            convo = await self._reddit.subreddit(self._subreddit_name)
            convo = await convo.modmail(conversation_id)
            await convo.reply(body=body)
        except Exception:
            logger.exception("Failed to reply to modmail %s", conversation_id)
            raise

    # ── Mod Actions ──────────────────────────────────────────────────────────

    async def approve_post(self, post_id: str):
        """Approve a post on Reddit."""
        try:
            submission = await self._reddit.submission(id=post_id)
            await submission.mod.approve()
            logger.info("Approved Reddit post %s", post_id)
        except Exception:
            logger.exception("Failed to approve post %s", post_id)
            raise

    async def remove_post(self, post_id: str):
        """Remove a post on Reddit."""
        try:
            submission = await self._reddit.submission(id=post_id)
            await submission.mod.remove()
            logger.info("Removed Reddit post %s", post_id)
        except Exception:
            logger.exception("Failed to remove post %s", post_id)
            raise

    # ── Author avatar helper ─────────────────────────────────────────────────

    async def get_author_icon(self, username: str) -> str | None:
        """Return a Reddit user's icon_img URL, or None."""
        try:
            user = await self._reddit.redditor(username)
            await user.load()
            return getattr(user, "icon_img", None)
        except Exception:
            return None
