def xp_for_level(level: int) -> int:
    return 140 * (level ** 2) - 100 * level

def calc_xp_carry(old_lvl, percent):
    xp_77 = xp_for_level(77)
    xp_total = xp_for_level(old_lvl)
    excess = xp_total - xp_77
    if excess <= 0: return 1
    
    kept_xp = int(excess * percent)
    
    lvl = 1
    while xp_for_level(lvl + 1) <= kept_xp:
        lvl += 1
    return lvl

print(f"{'Old Lv':<8} | {'XP Diff':<10} | {'10% Carry':<10} | {'15% Carry':<10} | {'20% Carry':<10}")
print("-" * 60)
for lvl in [77, 80, 100, 150, 200, 250, 300]:
    xp_total = xp_for_level(lvl)
    new_10 = calc_xp_carry(lvl, 0.10)
    new_15 = calc_xp_carry(lvl, 0.15)
    new_20 = calc_xp_carry(lvl, 0.20)
    
    print(f"{lvl:<8} | {(xp_total/1000000):.1f}M       | {new_10:<10} | {new_15:<10} | {new_20:<10}")
