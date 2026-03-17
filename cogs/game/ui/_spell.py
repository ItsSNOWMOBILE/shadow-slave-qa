# cogs/game/ui/spell.py
def s(text: str) -> str:
    return f"**[{text}]**"

def plural(word: str, n: int) -> str:
    return word if n == 1 else word + "s"

def gained_shards(n: int) -> str:
    return s(f"You have gained {n} {plural('shard', n)}.")

def core_saturated(n: int) -> str:
    return s(f"You channel {n} {plural('shard', n)} into your core.")

def trial_failed(loss: int) -> str:
    return s(f"Trial failed. Your core destabilizes (-{loss}).")

def trial_complete(new_rank: str) -> str:
    return s(f"You ascend to {new_rank}.")

def memory_obtained(name: str) -> str:
    return s(f"You have obtained {name}.")

def echo_obtained(name: str) -> str:
    return s(f"An Echo has answered your call: {name}.")
