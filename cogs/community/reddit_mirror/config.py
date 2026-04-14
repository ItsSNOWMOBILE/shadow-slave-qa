# cogs/community/reddit_mirror/config.py
"""Non-sensitive constants for the Reddit Mirror cog."""

POST_POLL_INTERVAL = 30        # seconds
COMMENT_POLL_INTERVAL = 60     # seconds
MODMAIL_POLL_INTERVAL = 60     # seconds
ACTIVE_THREAD_WINDOW_H = 48   # hours — only poll comments for threads this recent
DB_PATH = "data/reddit_mirror.db"
EMBED_COLOR = 0xFF4500         # Reddit orange
MAX_EMBED_DESC = 4000          # Discord embed description limit
MAX_CONTENT = 2000             # Discord message content limit
