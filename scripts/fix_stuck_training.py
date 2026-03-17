import aiosqlite
import asyncio
import json

DB_PATH = "data/maki.db"

async def cleanup_practice_games():
    print(f"Connecting to {DB_PATH}...")
    async with aiosqlite.connect(DB_PATH) as db:
        # Select all active games
        async with db.execute("SELECT user_id, state_data FROM nightmare_games WHERE finished = 0") as cursor:
            rows = await cursor.fetchall()
            
        print(f"Found {len(rows)} active games. Checking for stuck Practice sessions...")
        
        to_delete = []
        for uid, raw_state in rows:
            try:
                state = json.loads(raw_state)
                # Check if it's Practice mode
                if state.get("mode") == "Practice":
                    to_delete.append(uid)
            except Exception as e:
                print(f"Error parsing state for {uid}: {e}")

        if to_delete:
            print(f"Deleting {len(to_delete)} Practice sessions...")
            for uid in to_delete:
                await db.execute("DELETE FROM nightmare_games WHERE user_id = ?", (uid,))
                print(f"  - Wiped practice session for user {uid}")
            
            await db.commit()
            print("Cleanup complete.")
        else:
            print("No stuck Practice sessions found.")

if __name__ == "__main__":
    asyncio.run(cleanup_practice_games())
