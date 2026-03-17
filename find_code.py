import os

targets = ["nomin", "guild_nominations.db", "nomination_panel"]

print(f"Searching for {targets} in .py files...")

for root, dirs, files in os.walk("."):
    for file in files:
        if file.endswith(".py"):
            path = os.path.join(root, file)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read().lower()
                    for t in targets:
                        if t in content:
                            print(f"Found '{t}' in {path}")
            except Exception as e:
                print(f"Error reading {path}: {e}")
print("Done.")
