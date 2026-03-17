import asyncio
import aiosqlite
import json

DB_PATH = "data/maki.db"

async def main():
    print(f"--- Active Nightmare Games in {DB_PATH} ---")
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id, start_time, state_data FROM nightmare_games") as cursor:
            rows = await cursor.fetchall()
            
    if not rows:
        print("No active games found.")
        return

    for row in rows:
        uid, start, data_json = row
        try:
            data = json.loads(data_json)
            secret = data.get("secret", [])
            attempts = data.get("attempts", "?")
            pool = data.get("pool", [])
            
            # Try to colorize if we can
            secret_str = " ".join(secret)
            
            print(f"\nUser ID: {uid}")
            print(f"Attempts Left: {attempts}")
            print(f"The Secret Code: {secret_str}")
            print("-" * 30)
            
        except Exception as e:
            print(f"Error parsing game for {uid}: {e}")

if __name__ == "__main__":
    asyncio.run(main())
