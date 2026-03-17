
import asyncio

import discord
from discord import app_commands, Interaction, ButtonStyle
from discord.ext import commands, tasks
from discord.ui import View, Button, Modal, TextInput, Select, LayoutView, Container, Section, TextDisplay, ActionRow, Separator
import aiosqlite
import json
import logging
import random
import re
import time
from datetime import datetime, timezone
from typing import Tuple, List, Dict, Optional, Any
from helpers import is_staff, is_staff_or_guide

# HTTP stacks
try:
    from curl_cffi import requests as cffi_requests
    _USE_CURL_CFFI = True
except Exception:
    cffi_requests = None
    _USE_CURL_CFFI = False

import cloudscraper

logger = logging.getLogger(__name__)

EMOJI_TICK = "<:success:1364819193203261450>"
EMOJI_CANCEL = "<:cancel:1364819269040345180>"

def _now():
    return datetime.now(timezone.utc)

def _sleep_jitter(base=0.8, spread=0.6):
    time.sleep(base + random.random() * spread)

# ----------------- UI COMPONENTS -----------------

class PageModal(Modal):
    def __init__(self, cog, layout=None, chapter_num: int = 0, page_index: int = -1, existing_content: str = ""):
        title = "Add Page" if page_index == -1 else f"Edit Page {page_index + 1}"
        super().__init__(title=title, timeout=None)
        self.cog = cog
        self.layout = layout
        self.chapter_num = chapter_num if chapter_num else (layout.chapter_num if layout else 0)
        self.page_index = page_index

        self.content_input = TextInput(
            label="Page Content",
            placeholder="Markdown supported. Max 2000-3000 chars.",
            style=discord.TextStyle.paragraph,
            min_length=10,
            max_length=3000,
            required=True,
            default=existing_content
        )
        self.add_item(self.content_input)

    async def on_submit(self, interaction: Interaction):
        new_text = self.content_input.value

        if self.layout:
            # Editing existing
            if self.page_index == -1:
                self.layout.pages.append(new_text)
                self.layout.current_page_idx = len(self.layout.pages) - 1
            else:
                self.layout.pages[self.page_index] = new_text

            await self.cog.save_summary(self.layout.chapter_num, self.layout.pages, interaction.user.id)
            self.layout.author_id = interaction.user.id
            self.layout.update_content()
            await interaction.response.edit_message(view=self.layout)

        else:
            # Creating new
            pages = [new_text]
            await self.cog.save_summary(self.chapter_num, pages, interaction.user.id)

            # Create Layout
            can_write = await self.cog._can_write(interaction)
            is_staff_user = await is_staff(interaction, quiet=True)

            view = SummaryLayout(self.cog, self.chapter_num, pages, interaction.user.id, can_write, is_staff_user)

            if interaction.response.is_done():
                 await interaction.followup.send(view=view, ephemeral=True)
            else:
                 await interaction.response.send_message(view=view, ephemeral=True)

            # Trigger Notifications (Fire and forget)
            asyncio.create_task(self.cog._notify_subscribers(self.chapter_num))


class SummaryLayout(LayoutView):
    def __init__(self, cog, chapter_num: int, pages: List[str], author_id: int, can_write: bool, can_delete: bool):
        super().__init__(timeout=None)
        self.cog = cog
        self.chapter_num = chapter_num
        self.pages = pages if pages else []
        self.author_id = author_id
        self.can_write = can_write
        self.can_delete = can_delete
        self.current_page_idx = 0

        self.update_content()

    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)

    def build_container(self) -> Container:
        container = Container(accent_color=discord.Color(0x9B59B6))

        # Header Info
        total_pages = len(self.pages)
        current = self.current_page_idx + 1
        if not self.pages:
            container.add_item(TextDisplay(f"# 📖 Chapter {self.chapter_num} Summary\n*No content yet.*"))
        else:
            container.add_item(TextDisplay(f"# 📖 Chapter {self.chapter_num} Summary (Page {current}/{total_pages})"))

        # Page Content
        if self.pages:
            page_content = self.pages[self.current_page_idx]
            container.add_item(TextDisplay(page_content))
            container.add_item(Separator())

        # Row 1: Navigation
        if total_pages > 1:
            nav_row = ActionRow()
            b_prev = Button(label="◀️", disabled=(self.current_page_idx == 0))
            b_prev.callback = self.prev_cb

            b_lbl = Button(label=f"{current}/{total_pages}", disabled=True, style=ButtonStyle.secondary)

            b_next = Button(label="▶️", disabled=(self.current_page_idx == total_pages - 1))
            b_next.callback = self.next_cb

            nav_row.add_item(b_prev)
            nav_row.add_item(b_lbl)
            nav_row.add_item(b_next)
            container.add_item(nav_row)

        # Row 2: Management (if auth)
        if self.can_write or self.can_delete:
            mgmt_row = ActionRow()

            if self.can_write:
                b_add = Button(label="Add Page", style=ButtonStyle.success, emoji="➕")
                b_add.callback = self.add_page_cb
                mgmt_row.add_item(b_add)

                if self.pages:
                    b_edit = Button(label="Edit Page", style=ButtonStyle.primary, emoji="✏️")
                    b_edit.callback = self.edit_page_cb
                    mgmt_row.add_item(b_edit)

            if self.can_delete:
                if self.pages:
                    b_del_page = Button(label="Delete Page", style=ButtonStyle.danger, emoji="📄")
                    b_del_page.callback = self.del_page_cb
                    mgmt_row.add_item(b_del_page)

                if self.pages:
                    b_nuke = Button(label="Delete All", style=ButtonStyle.danger, emoji="🗑️")
                    b_nuke.callback = self.delete_all_cb
                    mgmt_row.add_item(b_nuke)

            container.add_item(mgmt_row)

        return container

    # Callbacks
    async def prev_cb(self, interaction: Interaction):
        self.current_page_idx = max(0, self.current_page_idx - 1)
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def next_cb(self, interaction: Interaction):
        self.current_page_idx = min(len(self.pages) - 1, self.current_page_idx + 1)
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def add_page_cb(self, interaction: Interaction):
        if not await self.cog._can_write(interaction):
            return await interaction.response.send_message(f"{EMOJI_CANCEL} No permission.", ephemeral=True)
        await interaction.response.send_modal(PageModal(self.cog, layout=self, page_index=-1))

    async def edit_page_cb(self, interaction: Interaction):
        if not await self.cog._can_write(interaction):
            return await interaction.response.send_message(f"{EMOJI_CANCEL} No permission.", ephemeral=True)
        content = self.pages[self.current_page_idx]
        await interaction.response.send_modal(PageModal(self.cog, layout=self, page_index=self.current_page_idx, existing_content=content))

    async def del_page_cb(self, interaction: Interaction):
        is_staff_u = await is_staff(interaction, quiet=True)
        is_owner = await self.cog.bot.is_owner(interaction.user)
        if not (is_staff_u or is_owner):
             return await interaction.response.send_message(f"{EMOJI_CANCEL} No permission to delete.", ephemeral=True)

        self.pages.pop(self.current_page_idx)
        if not self.pages:
            await self.cog.delete_summary(self.chapter_num)
            self.clear_items()
            container = Container(accent_color=discord.Color.red())
            container.add_item(TextDisplay(f"🗑️ **Summary for Chapter {self.chapter_num} deleted** (No pages left)."))
            self.add_item(container)
            await interaction.response.edit_message(view=self)
            return

        if self.current_page_idx >= len(self.pages):
            self.current_page_idx = len(self.pages) - 1

        await self.cog.save_summary(self.chapter_num, self.pages, self.author_id)
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def delete_all_cb(self, interaction: Interaction):
        is_staff_u = await is_staff(interaction, quiet=True)
        is_owner = await self.cog.bot.is_owner(interaction.user)
        if not (is_staff_u or is_owner):
             return await interaction.response.send_message(f"{EMOJI_CANCEL} No permission to delete.", ephemeral=True)

        await self.cog.delete_summary(self.chapter_num)
        self.clear_items()
        container = Container(accent_color=discord.Color.red())
        container.add_item(TextDisplay(f"🗑️ **Summary for Chapter {self.chapter_num} deleted.**"))
        self.add_item(container)
        await interaction.response.edit_message(view=self)

class MissingSummaryView(View):
    def __init__(self, cog, chapter_num: int, can_write: bool):
        super().__init__(timeout=None)
        self.cog = cog
        self.chapter_num = chapter_num

        if can_write:
            self.add_item(self.CreateButton(cog, chapter_num))
        else:
            self.add_item(self.RequestButton(cog, chapter_num))

    class CreateButton(Button):
        def __init__(self, cog, chapter_num):
            super().__init__(label="Write Summary", style=ButtonStyle.success, emoji="📝")
            self.cog = cog
            self.chapter_num = chapter_num

        async def callback(self, interaction: Interaction):
            if not await self.cog._can_write(interaction):
                return await interaction.response.send_message(f"{EMOJI_CANCEL} No permission.", ephemeral=True)
            await interaction.response.send_modal(PageModal(self.cog, layout=None, chapter_num=self.chapter_num))

    class RequestButton(Button):
        def __init__(self, cog, chapter_num):
            super().__init__(label="Request Summary", style=ButtonStyle.secondary, emoji="👋")
            self.cog = cog
            self.chapter_num = chapter_num

        async def callback(self, interaction: Interaction):
            await interaction.response.send_message(f"📢 Request for Chapter {self.chapter_num} summary submitted!", ephemeral=True)

class PageJumpModal(Modal):
    def __init__(self, view: 'CatalogueLayout'):
        super().__init__(title="Jump to Page or Chapter", timeout=None)
        self.view = view

        self.target_input = TextInput(
            label="Jump to...",
            placeholder="Chapter Number (e.g. 150) or 'p' + Page (e.g. p5)",
            min_length=1,
            max_length=10,
            required=True
        )
        self.add_item(self.target_input)

    async def on_submit(self, interaction: Interaction):
        val_str = self.target_input.value.strip().lower()
        try:
            if val_str.startswith('p'):
                new_page = int(val_str[1:])
            else:
                val = int(val_str)
                if val <= 0: raise ValueError
                new_page = (val - 1) // self.view.per_page + 1

            new_page = max(1, min(new_page, self.view.max_page))

            self.view.page = new_page
            self.view.update_content()
            await interaction.response.edit_message(view=self.view)

        except ValueError:
            await interaction.response.send_message("Please enter a valid number (e.g. '150' or 'p5').", ephemeral=True)

class CatalogueLayout(LayoutView):
    def __init__(self, cog, chapters_with_summaries: set, total_chapters: int, page: int = 1):
        super().__init__(timeout=180)
        self.cog = cog
        self.existing = chapters_with_summaries
        self.total_chapters = total_chapters
        self.page = page
        self.per_page = 10
        self.max_page = max(1, (total_chapters + self.per_page - 1) // self.per_page)
        self.edit_mode = False

        self.update_content()

    def update_content(self):
        self.clear_items()
        container = self.build_container()
        self.add_item(container)

    def build_container(self) -> Container:
        container = Container(accent_color=discord.Color(0x9B59B6))

        total_existing = len(self.existing)
        percentage = (total_existing / self.total_chapters) * 100 if self.total_chapters > 0 else 0

        container.add_item(TextDisplay(f"# 📚 Webnovel Summary Catalogue\n**Total:** {self.total_chapters} | **Summarized:** {total_existing} ({percentage:.1f}%)"))
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        start_idx = (self.page - 1) * self.per_page + 1
        end_idx = min(start_idx + self.per_page, self.total_chapters + 1)

        for i in range(start_idx, end_idx):
            is_done = i in self.existing
            status_emoji = EMOJI_TICK if is_done else EMOJI_CANCEL
            status_text = "Summary available" if is_done else "Missing summary"

            btn = Button(label="View/Edit", style=ButtonStyle.primary if is_done else ButtonStyle.secondary)
            btn.callback = self.make_callback(i)

            section = Section(f"**Chapter {i}** {status_emoji}\n{status_text}", accessory=btn)
            container.add_item(section)

        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))

        nav_row = ActionRow()

        prev_btn = Button(label="◀️", style=ButtonStyle.primary, disabled=self.page <= 1)
        prev_btn.callback = self.prev_cb
        nav_row.add_item(prev_btn)

        lbl_btn = Button(label=f"Page {self.page}/{self.max_page}", style=ButtonStyle.secondary)
        lbl_btn.callback = self.jump_cb
        nav_row.add_item(lbl_btn)

        next_btn = Button(label="▶️", style=ButtonStyle.primary, disabled=self.page >= self.max_page)
        next_btn.callback = self.next_cb
        nav_row.add_item(next_btn)

        mode_btn = Button(
            label=f"Edit Mode: {'ON' if self.edit_mode else 'OFF'}",
            style=ButtonStyle.success if self.edit_mode else ButtonStyle.danger,
            emoji="🛠️"
        )
        mode_btn.callback = self.toggle_edit_cb
        nav_row.add_item(mode_btn)

        container.add_item(nav_row)

        return container

    def make_callback(self, chapter_num):
        async def cb(interaction: Interaction):
            force = True if self.edit_mode else None
            await self.cog.show_summary(interaction, chapter_num, force_ephemeral=force)
        return cb

    async def toggle_edit_cb(self, interaction: Interaction):
        self.edit_mode = not self.edit_mode
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def prev_cb(self, interaction: Interaction):
        self.page -= 1
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def next_cb(self, interaction: Interaction):
        self.page += 1
        self.update_content()
        await interaction.response.edit_message(view=self)

    async def jump_cb(self, interaction: Interaction):
        await interaction.response.send_modal(PageJumpModal(self))

# ----------------- COG -----------------

class ChapterNotifier(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.book_id = "22196546206090805"
        self.book_url = f"https://www.webnovel.com/book/{self.book_id}/"
        self.novel_url = f"https://www.chereads.com/novel/{self.book_id}"
        self.chapter_url = f"https://www.chereads.com/chapterlist/{self.book_id}"
        self.thumbnail_url = f"https://book-pic.webnovel.com/bookcover/{self.book_id}?imageMogr2/format/png&imageId=1732762127468"
        self.db_path = "data/chapters.db"
        self.notification_channel_id = 982238059359797278
        self.notification_role_id = 982985961845694544
        self.blessed_file = "data/blessed_users.json"

        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Ch-Ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0",
        }
        self.api_headers = {
            "User-Agent": self.headers["User-Agent"],
            "Accept": "application/json,text/plain,*/*",
            "Referer": self.novel_url,
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }

        self.session = self._make_session()
        self.check_new_chapters.start()

    async def cog_load(self):
        await self._init_database()

    # ------- Slash Command Groups --------
    chapter_group = app_commands.Group(name="chapter", description="Webnovel chapter management")
    summary_group = app_commands.Group(name="summary", description="Webnovel Summary System", guild_ids=[982182985862377522])

    # ------- DB Logic --------
    async def _init_database(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """CREATE TABLE IF NOT EXISTS chapter_updates(
                    book_id TEXT PRIMARY KEY,
                    last_privileged_index INTEGER NOT NULL,
                    last_non_privileged_index INTEGER NOT NULL
                )"""
            )
            await db.execute(
                """CREATE TABLE IF NOT EXISTS summaries(
                    chapter_index INTEGER PRIMARY KEY,
                    content TEXT NOT NULL,
                    author_id INTEGER NOT NULL,
                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            await db.execute(
                """CREATE TABLE IF NOT EXISTS summary_subs(
                    user_id INTEGER PRIMARY KEY
                )"""
            )
            await db.commit()

    async def get_summary(self, chapter_index: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM summaries WHERE chapter_index = ?", (chapter_index,)) as cursor:
                row = await cursor.fetchone()
                if row:
                    data = dict(row)
                    try:
                        parsed = json.loads(data['content'])
                        if isinstance(parsed, list):
                            data['pages'] = parsed
                        else:
                            data['pages'] = [data['content']]
                    except json.JSONDecodeError:
                        data['pages'] = [data['content']]
                    return data
                return None

    async def save_summary(self, chapter_index: int, content: Any, author_id: int):
        if isinstance(content, list):
            to_store = json.dumps(content)
        else:
            to_store = json.dumps([str(content)])

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO summaries(chapter_index, content, author_id, last_updated)
                   VALUES(?, ?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(chapter_index) DO UPDATE SET
                     content=excluded.content,
                     author_id=excluded.author_id,
                     last_updated=CURRENT_TIMESTAMP""",
                (chapter_index, to_store, author_id)
            )
            await db.commit()

    async def delete_summary(self, chapter_index: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM summaries WHERE chapter_index = ?", (chapter_index,))
            await db.commit()

    async def get_all_summary_indices(self) -> set:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT chapter_index FROM summaries") as cursor:
                rows = await cursor.fetchall()
                return {r[0] for r in rows}

    async def get_last_chapter_indices(self) -> Tuple[int, int]:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                async with db.execute(
                    "SELECT last_privileged_index, last_non_privileged_index FROM chapter_updates WHERE book_id=?",
                    (self.book_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    return row if row else (0, 0)
        except Exception as e:
            logger.error(f"Database read error: {e}")
            return (0, 0)

    async def update_last_chapter_indices(self, privileged_index: int, non_privileged_index: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO chapter_updates(book_id,last_privileged_index,last_non_privileged_index)
                   VALUES(?,?,?)
                   ON CONFLICT(book_id) DO UPDATE SET
                     last_privileged_index=excluded.last_privileged_index,
                     last_non_privileged_index=excluded.last_non_privileged_index""",
                (self.book_id, privileged_index, non_privileged_index),
            )
            await db.commit()

    # ------- Helpers --------
    def _get_blessed_users(self) -> List[int]:
        try:
            with open(self.blessed_file, "r") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _add_blessed_user(self, user_id: int):
        users = self._get_blessed_users()
        if user_id not in users:
            users.append(user_id)
            with open(self.blessed_file, "w") as f:
                json.dump(users, f)

    async def _can_write(self, interaction: Interaction) -> bool:
        if await self.bot.is_owner(interaction.user): return True
        blessed = self._get_blessed_users()
        return interaction.user.id in blessed

    async def _get_subscribers(self) -> List[int]:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT user_id FROM summary_subs") as cursor:
                rows = await cursor.fetchall()
                return [r[0] for r in rows]

    async def _add_subscriber(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("INSERT OR IGNORE INTO summary_subs(user_id) VALUES(?)", (user_id,))
            await db.commit()

    async def _remove_subscriber(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM summary_subs WHERE user_id = ?", (user_id,))
            await db.commit()

    # ------- Listeners --------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot: return
        is_owner = await self.bot.is_owner(message.author)
        if not is_owner: return

        target_phrase = "Hippity hoppity your liberty is now my property"
        if target_phrase.lower() in message.content.lower() and message.mentions:
            for user in message.mentions:
                self._add_blessed_user(user.id)
                await message.add_reaction("✨")
                await message.channel.send(f"✨ {user.mention} has been blessed with **Knowledge**! They can now use `/summary`.")

    # ------- HTTP session --------
    def _make_session(self):
        if _USE_CURL_CFFI and cffi_requests is not None:
            try:
                return cffi_requests.Session(impersonate="chrome", http2=True, timeout=15)
            except Exception:
                pass
        return cloudscraper.create_scraper()

    def _warmup(self) -> bool:
        try:
            r = self.session.get(self.novel_url, headers=self.headers, allow_redirects=True)
            if hasattr(r, "raise_for_status"): r.raise_for_status()
            html = r.text if hasattr(r, "text") else r.content.decode("utf-8", "ignore")
            _sleep_jitter()
            success = bool(html and "</html>" in html.lower())
            if not success:
                logger.warning(f"Warm-up failed: invalid HTML response. Status: {r.status_code if hasattr(r, 'status_code') else 'Unknown'}")
            return success
        except Exception as e:
            logger.error(f"Warm-up failed with exception: {e}")
            return False

    def _get_build_id(self) -> Optional[str]:
        tries = 2
        for i in range(1, tries + 1):
            try:
                r = self.session.get(self.chapter_url, headers={**self.headers, "Referer": self.novel_url})
                if hasattr(r, "raise_for_status"): r.raise_for_status()
                html = r.text if hasattr(r, "text") else r.content.decode("utf-8", "ignore")
                m = re.search(r'"buildId"\s*:\s*"([A-Za-z0-9._-]+)"', html)
                if m:
                    return m.group(1)
                logger.warning(f"buildId not found in HTML (attempt {i}/{tries})")
            except Exception as e:
                logger.warning(f"Error fetching buildId (attempt {i}/{tries}): {e}")
                _sleep_jitter(0.8, 0.8)
        logger.error("Failed to retrieve buildId after retries.")
        return None

    def fetch_chapter_data(self) -> List[Dict[str, Any]]:
        if not self._warmup():
            logger.warning("Aborting fetch: Warmup failed.")
            return []

        build_id = self._get_build_id()
        if not build_id:
            logger.warning("Aborting fetch: No buildId.")
            return []

        json_urls = [
            f"https://www.chereads.com/_next/data/{build_id}/chapterlist/{self.book_id}.json?bookId={self.book_id}",
            f"https://www.chereads.com/_next/data/{build_id}/novel/{self.book_id}.json?bookId={self.book_id}",
        ]

        for url in json_urls:
            try:
                r = self.session.get(url, headers=self.api_headers)

                if hasattr(r, "status_code") and r.status_code == 403:
                    logger.warning(f"403 Forbidden on data URL: {url}")
                    self._warmup()
                    continue

                if hasattr(r, "raise_for_status"): r.raise_for_status()

                data = r.json()
                vol = data.get("pageProps", {}).get("data", {}).get("volumeItems", [])
                if vol:
                    return vol
                else:
                    logger.warning(f"Data fetched but 'volumeItems' empty/missing in {url}")
            except Exception as e:
                logger.error(f"Error fetching data from {url}: {e}")

        logger.error("Failed to fetch chapter data from all sources.")
        return []

    def process_chapters(self, volume_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        chapters: List[Dict[str, Any]] = []
        for v in volume_items:
            chapters.extend(v.get("chapterItems", []))
        return sorted(chapters, key=lambda x: x.get("chapterIndex", 0))

    def format_message(self, new_non_privileged: List[Dict], new_privileged: List[Dict]) -> Optional[discord.Embed]:
        if not new_non_privileged and not new_privileged:
            return None
        embed = discord.Embed(title="Shadow Slave", url=self.book_url, timestamp=_now(), color=0x3498DB)
        embed.set_thumbnail(url=self.thumbnail_url)
        if new_non_privileged:
            links = [f"[Chapter {c['chapterIndex']}: {c['chapterName']}](https://www.webnovel.com/book/{self.book_id}/{c['chapterId']})" for c in new_non_privileged]
            more = f"\n... and {len(links)-10} more" if len(links) > 10 else ""
            embed.add_field(name="New Chapters", value="\n".join(links[:10]) + more, inline=False)
        if new_privileged:
            links = [f"||[Chapter {c['chapterIndex']}: {c['chapterName']}](https://www.webnovel.com/book/{self.book_id}/{c['chapterId']})||" for c in new_privileged]
            more = f"\n... and {len(links)-10} more" if len(links) > 10 else ""
            embed.add_field(name="New Privileged Chapters", value="\n".join(links[:10]) + more, inline=False)
        embed.set_author(name="WebNovel", url="https://www.webnovel.com/", icon_url="https://novelupdates.zhbot.org/img/WebNovel.png")
        embed.set_footer(text="Last updated")
        return embed

    # ------- Commands Implementation --------

    @chapter_group.command(name="update", description="Manually post a chapter update")
    @app_commands.check(is_staff)
    async def chapter_update(self, interaction: Interaction, priv_index: int = 0, nonpriv_index: int = 0, priv_name: str = "", nonpriv_name: str = ""):
        if priv_index == 0 and nonpriv_index == 0:
            await interaction.response.send_message("Please provide at least one index.", ephemeral=True)
            return

        try:
            channel = await self.bot.fetch_channel(self.notification_channel_id)
            new_priv = [{"chapterIndex": priv_index, "chapterName": priv_name, "chapterId": f"p{priv_index}"}] if priv_index > 0 else []
            new_free = [{"chapterIndex": nonpriv_index, "chapterName": nonpriv_name, "chapterId": f"f{nonpriv_index}"}] if nonpriv_index > 0 else []

            embed = self.format_message(new_free, new_priv)
            if embed:
                await channel.send(f"<@&{self.notification_role_id}> Manual chapter update:", embed=embed)
                curr_priv, curr_free = await self.get_last_chapter_indices()
                await self.update_last_chapter_indices(max(curr_priv, priv_index), max(curr_free, nonpriv_index))
                await interaction.response.send_message(f"{EMOJI_TICK} Manual chapter update posted!", ephemeral=True)
            else:
                await interaction.response.send_message("⚠️ Failed to generate embed.", ephemeral=True)
        except Exception as e:
            logger.error(f"Manual update failed: {e}")
            await interaction.response.send_message(f"{EMOJI_CANCEL} Error executing update.", ephemeral=True)

    @summary_group.command(name="get", description="Get a summary for a specific chapter")
    async def summary_get(self, interaction: Interaction, chapter: int):
        await self.show_summary(interaction, chapter)

    class SummaryNotificationView(View):
        def __init__(self, cog, chapter_num):
            super().__init__(timeout=None)
            self.cog = cog
            self.chapter_num = chapter_num

            b_read = Button(label=f"Read Summary {chapter_num}", style=ButtonStyle.primary, emoji="📖")
            b_read.callback = self.read_cb
            self.add_item(b_read)

            b_unsub = Button(label="Unsubscribe", style=ButtonStyle.danger, emoji="🔕")
            b_unsub.callback = self.unsub_cb
            self.add_item(b_unsub)

        async def read_cb(self, interaction: Interaction):
            await self.cog.show_summary(interaction, self.chapter_num, force_ephemeral=True)

        async def unsub_cb(self, interaction: Interaction):
            await self.cog._remove_subscriber(interaction.user.id)
            await interaction.response.send_message("🔕 Unsubscribed.", ephemeral=True)

    async def _notify_subscribers(self, chapter_num: int):
        last_priv, last_free = await self.get_last_chapter_indices()
        latest_known = max(last_priv, last_free)
        if latest_known > 0 and (latest_known - chapter_num) > 20:
             return

        subs = await self._get_subscribers()
        if not subs: return

        embed = discord.Embed(
            title=f"New Summary: Chapter {chapter_num}",
            description=f"A new summary for **Chapter {chapter_num}** is now available!",
            color=0x9B59B6,
            timestamp=_now()
        )
        embed.set_footer(text="Shadow Slave Summary System")

        view = self.SummaryNotificationView(self, chapter_num)

        for user_id in subs:
            try:
                user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
                if user:
                    await user.send(embed=embed, view=view)
            except discord.Forbidden:
                pass
            except Exception as e:
                logger.warning(f"Failed to DM user {user_id}: {e}")

    async def show_summary(self, interaction: Interaction, chapter: int, force_ephemeral: bool = None):
        summary = await self.get_summary(chapter)

        can_write = await self._can_write(interaction)
        is_staff_user = await is_staff(interaction, quiet=True)
        is_guide = await is_staff_or_guide(interaction, quiet=True)

        if not summary:
            view = MissingSummaryView(self, chapter, can_write)
            msg = f"{EMOJI_CANCEL} No summary found for Chapter {chapter}."
            if interaction.response.is_done():
                 await interaction.followup.send(msg, ephemeral=True, view=view)
            else:
                 await interaction.response.send_message(msg, ephemeral=True, view=view)
            return

        if force_ephemeral is not None:
            ephemeral = force_ephemeral
        else:
            ephemeral = not (is_staff_user or is_guide or can_write)

        view = SummaryLayout(self, chapter, summary['pages'], summary['author_id'], can_write, is_staff_user)

        if interaction.response.is_done():
             await interaction.followup.send(view=view, ephemeral=ephemeral)
        else:
             await interaction.response.send_message(view=view, ephemeral=ephemeral)

    @summary_group.command(name="catalogue", description="View status of chapter summaries in a grid")
    async def summary_catalogue(self, interaction: Interaction, page: int = 1):
        if page < 1: page = 1

        last_priv, last_free = await self.get_last_chapter_indices()
        latest_chapter = max(last_priv, last_free, 1)
        existing_indices = await self.get_all_summary_indices()
        if existing_indices:
            latest_chapter = max(latest_chapter, max(existing_indices))
        if latest_chapter == 0: latest_chapter = 1

        view = CatalogueLayout(self, existing_indices, latest_chapter, page)
        await interaction.response.send_message(view=view, ephemeral=True)

    @summary_group.command(name="notify", description="Toggle DM notifications for new summaries")
    async def summary_notify(self, interaction: Interaction):
        user_id = interaction.user.id
        subs = await self._get_subscribers()

        if user_id in subs:
            await self._remove_subscriber(user_id)
            await interaction.response.send_message("🔕 You have **unsubscribed** from summary notifications.", ephemeral=True)
        else:
            await self._add_subscriber(user_id)
            await interaction.response.send_message("🔔 You have **subscribed** to summary notifications! I'll DM you when a new summary is posted.", ephemeral=True)

    # ------- Background loop --------
    @tasks.loop(minutes=5)
    async def check_new_chapters(self) -> None:
        logger.info("Checking chapters...")
        try:
            volume_items = await asyncio.to_thread(self.fetch_chapter_data)
            if not volume_items: return

            chapters = self.process_chapters(volume_items)
            last_priv, last_free = await self.get_last_chapter_indices()

            new_free = [c for c in chapters if c.get("chapterLevel", 0) == 0 and c.get("chapterIndex", 0) > last_free]
            new_priv = [c for c in chapters if c.get("chapterLevel", 0) > 0 and c.get("chapterIndex", 0) > last_priv]

            if not new_free and not new_priv: return

            latest_priv = max([c.get("chapterIndex", 0) for c in new_priv], default=last_priv)
            latest_free = max([c.get("chapterIndex", 0) for c in new_free], default=last_free)
            await self.update_last_chapter_indices(latest_priv, latest_free)

            channel = await self.bot.fetch_channel(self.notification_channel_id)
            embed = self.format_message(new_free, new_priv)
            if embed:
                await channel.send(f"<@&{self.notification_role_id}> New chapter(s)!", embed=embed)
        except Exception as e:
            logger.error(f"Loop error: {e}")

    @check_new_chapters.before_loop
    async def before_check(self):
        await self.bot.wait_until_ready()

async def setup(bot: commands.Bot):
    await bot.add_cog(ChapterNotifier(bot))
