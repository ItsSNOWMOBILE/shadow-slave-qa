import re
import unicodedata

# Mapping of obfuscated characters to canonical letters
obfuscation_map = {
    # Letters to themselves
    'a': 'a',
    'b': 'b',
    'c': 'c',
    'd': 'd',
    'e': 'e',
    'f': 'f',
    'g': 'g',
    'h': 'h',
    'i': 'i',
    'j': 'j',
    'k': 'k',
    'l': 'l',
    'm': 'm',
    'n': 'n',
    'o': 'o',
    'p': 'p',
    'q': 'q',
    'r': 'r',
    's': 's',
    't': 't',
    'u': 'u',
    'v': 'v',
    'w': 'w',
    'x': 'x',
    'y': 'y',
    'z': 'z',
    # Number Variants
    '0': 'o',
    '1': 'i',
    '2': 'z',
    '3': 'e',
    '4': 'a',
    '5': 's',
    '6': 'g',
    '7': 't',
    '8': 'b',
    '9': 'g',
    # Symbol Variants
    '@': 'a',
    '!': 'i',
    '|': 'i',
    '$': 's',
    '+': 't',
    '#': 'h',
    '^': '',
    '&': 'and',
    '*': '',
    '(': 'c',
    '<': 'c',
    '[': 'c',
    '{': 'c',
    '¢': 'c',
    '§': 's',
    'ð': 'd',
    '®': 'r',
    '%': 'x',
    # Additional mappings
    '?': '',
    ',': '',
    '.': '',
    '_': '',
    '-': '',
    '/': '',
    '\\': '',
    ':': '',
    ';': '',
    '"': '',
    "'": '',
    '>': '',
    '}': '',
    ']': '',
    ')': '',
    '~': '',
    '`': '',
    # Emoji Variants
    '🅾️': 'o',
    # Unicode Variants (Common look-alike characters)
    # Add more mappings as needed
}

def normalize_text(text, deduplicate=True):
    # Normalize unicode characters to their closest ASCII equivalents
    text = unicodedata.normalize('NFKD', text)
    normalized_chars = []
    for char in text.lower():
        # Replace obfuscated characters
        if char in obfuscation_map:
            normalized_char = obfuscation_map[char]
        else:
            # Remove any combining characters
            if unicodedata.category(char) != 'Mn':
                normalized_char = char
            else:
                normalized_char = ''
        normalized_chars.append(normalized_char)
    normalized_text = ''.join(normalized_chars)
    # Replace multiple spaces with a single space
    normalized_text = re.sub(r'\s+', ' ', normalized_text)
    # Remove multi-character replacements (e.g., '|-|')
    normalized_text = re.sub(r'\|[-|]?\|', 'h', normalized_text)
    # Deduplicate letters (letter spam and character deduplication)
    if deduplicate:
        # Only deduplicate characters repeated three or more times
        normalized_text = re.sub(r'(.)\1{2,}', r'\1', normalized_text)
    return normalized_text.strip()

def normalize_text(text, deduplicate=True):
    # Normalize unicode characters to their closest ASCII equivalents
    text = unicodedata.normalize('NFKD', text)
    normalized_text = ''
    for char in text.lower():
        # Replace obfuscated characters
        if char in obfuscation_map:
            normalized_char = obfuscation_map[char]
        else:
            # Remove any combining characters
            if unicodedata.category(char) != 'Mn':
                normalized_char = char
            else:
                normalized_char = ''
        normalized_text += normalized_char
    # Remove extra spaces
    normalized_text = re.sub(r'\s+', '', normalized_text)
    # Remove multi-character replacements (e.g., '|-|')
    normalized_text = re.sub(r'\|[-|]?\|', 'h', normalized_text)
    # Deduplicate letters (letter spam and character deduplication)
    if deduplicate:
        normalized_text = re.sub(r'(.)\1{2,}', r'\1', normalized_text)  # Change to {2,} to allow double letters
    return normalized_text

# Read the banned words from the file
with open('banned_words.txt', 'r') as file:
    banned_words = [word.strip().lower() for word in file.read().split(',')]

# Normalize banned words as well
normalized_banned_words = set(normalize_text(word, deduplicate=False) for word in banned_words)

def contains_banned_word(phrase):
    # Normalize the phrase with deduplication
    normalized_phrase = normalize_text(phrase, deduplicate=True)
    for banned_word in normalized_banned_words:
        # Create a regex pattern with word boundaries
        pattern = r'\b' + re.escape(banned_word) + r'\b'
        if re.search(pattern, normalized_phrase, re.IGNORECASE):
            return True
    return False

phrases = [
    "Cassie maybe?",
    "This is an example with h3ll0 and h@ck.",
    "You are a b1tch!",
    "What the f#ck is going on?",
    "Sh1t happens.",
    "He is such a n1gg@.",
    "Just a normal conversation.",
    "Go k¡ll yourself!",
    "I love programming.",
    "L0li is a term from anime.",
    "Don't be an @sshole.",
    "You're a gr3at person!",
    "Wanna play some l33t games?"
]

for phrase in phrases:
    if contains_banned_word(phrase):
        print(f"Phrase contains a banned word: {phrase}")
    else:
        print(f"Phrase is clean: {phrase}")