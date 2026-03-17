import aiosqlite
import asyncio

async def main():
    async with aiosqlite.connect('c:/Users/jaype/OneDrive/Desktop/The Spell/data/maki.db') as db:
        await db.execute("DELETE FROM nightmare_games")
        await db.execute("UPDATE xp_data SET last_nightmare_attempt = NULL")
        await db.commit()
    print("Nightmares reset and cooldowns cleared.")

if __name__ == "__main__":
    asyncio.run(main())
