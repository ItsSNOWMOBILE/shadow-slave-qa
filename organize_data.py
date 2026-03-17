import os
import shutil
from pathlib import Path

# Configuration
SOURCE_DIR = Path(".")
DEST_DIR = Path("data")
EXTENSIONS = {".db", ".sqlite", ".json", ".sql"}

# Files to explicitly exclude (like config.json which usually stays in root)
EXCLUDE_FILES = {
    "config.json", 
    "requirements.txt", 
    "nsfw_config.json" # keeping this in root might be safer if code relies on local path
}

def organize():
    # Ensure destination exists
    DEST_DIR.mkdir(exist_ok=True)
    
    moved_count = 0
    
    print(f"Scanning '{SOURCE_DIR.absolute()}' for database files...")

    for file_path in SOURCE_DIR.iterdir():
        if file_path.is_file():
            # Check extension and exclusion
            if file_path.suffix in EXTENSIONS and file_path.name not in EXCLUDE_FILES:
                target = DEST_DIR / file_path.name
                
                try:
                    # Move file
                    print(f"Moving {file_path.name} -> data/{file_path.name}")
                    shutil.move(str(file_path), str(target))
                    moved_count += 1
                except Exception as e:
                    print(f"❌ Failed to move {file_path.name}: {e}")

    print(f"\n✅ Operation Complete. Moved {moved_count} files to 'data/'.")
    print("---------------------------------------------------")
    print("If you are downloading from a server next time, run this command on Linux to zip them first:")
    print("zip -r bot_data.zip *.db *.json assets/")

if __name__ == "__main__":
    organize()
