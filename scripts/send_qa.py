#!/usr/bin/env python3
"""send_qa.py — Send the Shadow Slave physical release Q&A as a Component V2 message.

Usage:
    python scripts/send_qa.py <channel_id>

Reads the bot token from config.json automatically.
"""

import asyncio
import json
import sys
from pathlib import Path

import aiohttp

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH  = PROJECT_ROOT / "config.json"
AETHON_URL   = "https://www.guiltythree.com/"

# ---------------------------------------------------------------------------
# Q&A content — original text preserved verbatim (only "Carl's" typo fixed)
# ---------------------------------------------------------------------------

HEADER = (
    "# 📚 Shadow Slave — Physical Release Q&A\n"
    "*Official answers from **Aethon Books** regarding the physical "
    "publication of Shadow Slave.*"
)

SECTION_RELEASE = """\
## 📅 Release & Availability

**When is the release date?**
**October 6, 2026** is the official release date and preorders can be made up until that date!

**Where will it ship and/or be available?**
The simple answer is that it will be available wherever **Amazon** can ship, as they have the most global reach of any of the retailers our distributor (**Simon & Schuster**) sells to. It may also eventually get picked up by wholesalers in other territories outside of North America, but we have no direct control or really ability to influence that outcome. Becoming a massive bestseller is always the best first step though. Worldwide shelves are beyond our control. **Simon & Schuster** is based out of North America and we only have certain rights in our deal concerning how we can distribute which I can't disclose.

**Will Aethon sell on Canadian shelves?**
Yes, all of **North America**. **Indigo**, for instance, carries and sells all Simon & Schuster distributed titles and is Canada's largest book retailer."""

SECTION_PREORDERS = """\
## 🛒 Preorders & Supporting the Release

**How can I best help the release?**
Preorders. In general, preorders get stores excited to take risks on new titles and authors and place bulk orders for stocking shelves. Placing a preorder is most valuable through **Barnes & Noble** if you live in North America or **Amazon** if outside of North America. And of course, sharing the sales link wherever you can also helps get the word out!

**Is there any sort of presale/sale target to achieve for Volume 1 that would guarantee the publishing of subsequent physical volumes?**
There is no exact target, but the better it performs the more we'll be able to push through the entire series. We want to and plan to publish as many books as possible. Hardcovers in retail are wildly expensive, especially editions with all the bells and whistles, but we believe this series has legs.

**Will there be alternative covers for the book?**
It's possible. If the preorder buzz is high enough, some retailers out there sometimes like to do a special limited run of a certain cover, like with comics.

**If I pre-ordered the book before the cover was updated, will I receive the new cover?**
It isn't formatted yet or printed yet, so don't worry. Everyone will get the same final edition when it get's printed later this year! Even the listed page count on retailers is just an estimate at this time."""

SECTION_CONTENT = """\
## 📖 Book Content & Quality

**Will Aethon be editing Shadow Slave for any spelling mistakes or improved prose?**
Each volume will go through professional copy edits and stages of proofing. Beyond that, the author is passionate about his prose / style and neither us nor Guiltythree have any desire to alter that.

**Why did the cover artist for the first book decide to put Sunny with Weaver's mask on? When the mask isn't seen until Volume 2?**
The mask is the most iconic image from the series. Both us and Guilty felt it was crucial to include. It's important to remember that in the end covers exist to sell books, and beyond wanting the existing SS fans to love this, we need it to appeal to the random shoppers out there. We always consult with **Barnes & Noble**, our distributor, and other retailers on if they like covers (as in the end THEY decide to purchase copies for shelves) and the big retailers are drooling over every aspect of this cover. Their words, not ours. When they react like that, we never like to make any major changes to art and just spruce it up a bit. The feeling out there in the industry is that this will pop on shelves. The feedback is already overwhelmingly positive from retailers. It all feeds to our ultimate goal of making **Guiltythree** a household name and getting the most sales as possible. As an example, **Publishers Weekly**, the premier publishing industry magazine in the US, already ran this article about the release. They NEVER do this. https://www.publishersweekly.com/pw/newsbrief/index.html?record=5788.

**Will Aethon add illustrations throughout the Novel?**
Illustrations are not in our plans here, as this is for the retail hardcover market and not a limited run collector's edition or light novel. But this is a **VERY high quality print**. There will be **custom chapter headers and end pages**, **illustrated dust jacket**, **sprayed edges**, **foil-stamped spine and case wrap**, etc. Plus, there will be plenty of art in the webcomic!

**Will there be maps of cities or/and dream realm inside the book?**
Not in the first volume at least. The author does not want one included as it's supposed to be unknown, mysterious, and frightening, so a map would go against that purpose.

**Will the spine of the books have an artwork that connects between all the volumes?**
We haven't yet designed the sequel covers, but our goal with a series like this is always something that looks great in a group. What we've done for the Hardcovers of **He Who Fights with Monsters** coming out is a good example. We can't say they will be continuous, but they'll all feel like they belong together."""

SECTION_VOLUMES = """\
## 📦 Volumes & Pricing

**When are the subsequent volumes coming?**
Our aim for **Volume 2** is around **4-6 months** after Volume 1! Essentially, the next retail sales season. Then the same for Volume 3, 4, etc.

**Will there be 1 volume per physical book? Or will you be splitting the volumes up?**
It is our aim, but certain volumes as written have to be split in order to make printing possible. Beyond the costs of printing a book that is too long, shelf space is limited and that makes it tougher for stores to be willing to take a risk on order copies for their shelves. Our goal is to give the author the best opportunity to sell the most copies.

**Will there be a paperback release after the hardcover comes out?**
Yes, usually PB follows by around **9-12 months**, as hardcover is the premier edition.

**Will the price of each volume stay 30 dollars USD or will it change depending on the amount of chapters?**
They should all be beween **$30-$40 USD**, depending on length."""

SECTION_SPECIAL = """\
## ✨ Special Editions & Events

**Will there be any custom additions for Shadow Slave in the near future? For example, leather bound versions or additions like the "The Beginning After the End" hard covers?**
That would typically be limited run deluxe special editions not intended for retail. We don't have the rights to those but can certainly look into it for the future! However, doing that right now would cannibalize sales from the retail edition, which is what can make SS a household name!

**Are any signed copies going to be made available?**
That will be up to Guilty, but hopefully we can work something out!

**Will there be any in-person signings?**
We are working with Webnovel to try and figure that out. It's up to Guilty and his ability to travel as well. We are hopeful that **NYCC 2026** might be possible."""

SECTION_OTHER = """\
## 🌍 Translations, Webcomic & More

**Will it be translated into other languages?**
We only have the rights to **English**, so can't speak to any languages beyond that. Webnovel or Guilty would know those answers.

**When is the webcomic coming?**
Our aim is sometime in **2026**. Beyond that, I can't give any guarantees yet as we are doing everything in our power to make sure it's great and as well-received as Dungeon Crawler Carl's WEBTOON has been. That means getting the best possible art teams and scripters picked out, which takes the most time. Hopefully, we can start showing teasers in the next few months.

**What made you interested in publishing Shadow Slave?**
It's a beloved series in the genre space where we publish most. We also are doing the webcomic, and so, it just came together as being a perfect fit for our catalog. Not to mention how passionate many members of our teams are about the story."""

# ---------------------------------------------------------------------------

def build_payloads() -> list[dict]:
    # 4000-char limit is total displayable text per message.
    # Full content is ~7500 chars, so we split across three messages:
    #   Msg 1: header + release + preorders         (~2350 chars)
    #   Msg 2: content + volumes                    (~3350 chars)
    #   Msg 3: special + translations/webcomic/more (~1820 chars)

    def sep(large: bool = False) -> dict:
        return {"type": 14, "divider": True, "spacing": 2 if large else 1}

    def text(content: str) -> dict:
        return {"type": 10, "content": content}

    def container(*components) -> dict:
        return {"type": 17, "accent_color": 0x5B21B6, "components": list(components)}

    base = {"flags": 32768}  # IS_COMPONENTS_V2

    msg1 = {
        **base,
        "components": [
            container(
                text(HEADER),
                sep(large=True),
                text(SECTION_RELEASE),
            ),
            container(
                text(SECTION_PREORDERS),
            ),
        ],
    }

    msg2 = {
        **base,
        "components": [
            container(
                text(SECTION_CONTENT),
            ),
            container(
                text(SECTION_VOLUMES),
            ),
        ],
    }

    msg3 = {
        **base,
        "components": [
            container(
                text(SECTION_SPECIAL),
                sep(),
                text(SECTION_OTHER),
                sep(large=True),
                {
                    "type": 1,  # ActionRow
                    "components": [
                        {
                            "type": 2,   # Button
                            "style": 5,  # Link
                            "label": "Visit GuiltyThree.com",
                            "url": AETHON_URL,
                            "emoji": {"name": "🌐"},
                        }
                    ],
                },
            ),
        ],
    }

    return [msg1, msg2, msg3]


async def open_dm(user_id: int, token: str, session: aiohttp.ClientSession) -> int:
    """Open a DM channel with a user and return the channel ID."""
    url = "https://discord.com/api/v10/users/@me/channels"
    headers = {"Authorization": f"Bot {token}", "Content-Type": "application/json"}
    async with session.post(url, json={"recipient_id": user_id}, headers=headers) as resp:
        if resp.status in (200, 201):
            data = await resp.json()
            return int(data["id"])
        text_body = await resp.text()
        raise RuntimeError(f"Could not open DM: {resp.status} {text_body}")


async def send(channel_id: int, token: str) -> None:
    payloads = build_payloads()
    headers = {"Authorization": f"Bot {token}", "Content-Type": "application/json"}
    async with aiohttp.ClientSession() as session:
        for i, payload in enumerate(payloads, 1):
            url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status in (200, 201):
                    print(f"✅  Message {i}/{len(payloads)} sent.")
                else:
                    text_body = await resp.text()
                    print(f"❌  Message {i} error {resp.status}: {text_body}")
                    return


async def send_to_user(user_id: int, token: str) -> None:
    async with aiohttp.ClientSession() as session:
        print(f"Opening DM with user {user_id}...")
        channel_id = await open_dm(user_id, token, session)

    await send(channel_id, token)


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Send the Shadow Slave Q&A.")
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--channel", type=int, metavar="CHANNEL_ID",
                      help="Send to a channel")
    dest.add_argument("--dm", type=int, metavar="USER_ID",
                      help="Send to a user's DMs")
    args = parser.parse_args()

    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)

    token = cfg.get("token")
    if not token:
        sys.exit("❌  Could not find 'token' in config.json")

    if args.dm:
        asyncio.run(send_to_user(args.dm, token))
    else:
        asyncio.run(send(args.channel, token))


if __name__ == "__main__":
    main()
