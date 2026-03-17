# Support running both as a script and as a package module
try:
    from ..cogs.no_shipping import RAW_NAMES, KNOWN_BLEND_MAP  # when executed via `python -m` from a package
except ImportError:
    import os
    import sys
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
    from cogs.no_shipping import RAW_NAMES, KNOWN_BLEND_MAP

PRIMARY = ["Sunny","Nephis","Morgan","Mordret","Cassie","Jet","Kai","Aiko","Tamar","Rain","Winter","Ray","June"]
ops = ["x","×","&","+","/"]

def combos(names):
    out = []
    for i,a in enumerate(names):
        for j,b in enumerate(names):
            if i >= j:  # skip same/reverse duplicates
                continue
            for op in ops:
                out.append(f"{a}{op}{b}")
                out.append(f"{a} {op} {b}")
            out.append(f"{a} ❤️ {b}")
            out.append(f"I ship {a} and {b}")
            out.append(f"{a} and {b} are my OTP")
    return out

if __name__ == "__main__":
    print("# --- Operator / heart / cue cases ---")
    for s in combos(PRIMARY):
        print(s)
    print("\n# --- Known blends ---")
    for k in sorted(KNOWN_BLEND_MAP.keys()):
        print(k)
    print("\n# --- Negatives ---")
    print("Nephis, Morgan and Mordret")
    print("Sunny and Nephis")
    print("Anvil gave his end to Sunny; later, like Nephis, Morgan and Mordret.")
