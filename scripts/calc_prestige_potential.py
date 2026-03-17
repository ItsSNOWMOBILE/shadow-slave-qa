def xp_for_level(level: int) -> int:
    return 140 * (level ** 2) - 100 * level

xp_77 = xp_for_level(77)
xp_200 = xp_for_level(200)

prestiges = xp_200 / xp_77

print(f"XP for Level 77:  {xp_77:,}")
print(f"XP for Level 200: {xp_200:,}")
print(f"Ratio (Prestiges): {prestiges:.2f}")
