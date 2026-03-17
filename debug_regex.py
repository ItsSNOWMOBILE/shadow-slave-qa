
import re

SNOW_TIMEOUT_REGEX = re.compile(
    r"SNO+W+\s+MUTE\s+ME\s+FOR\s+(?P<duration>.+?)(?:,?)\s+AND\s+MY\s+LIFE\s+(?:IS|WILL\s+BE)\s+YOURS",
    re.IGNORECASE,
)

test_string = "SNOOOOOOOOOWWW MUTE ME FOR 1H AND MY LIFE WILL BE YOURS"
print(f"Testing string: '{test_string}'")

match = SNOW_TIMEOUT_REGEX.search(test_string)
if match:
    print("Match found!")
    print(f"Duration: '{match.group('duration')}'")
    print(f"Full match: '{match.group(0)}'")
else:
    print("No match found.")

# Test variant "IS YOURS"
test_string_2 = "SNOOOOW MUTE ME FOR 10M AND MY LIFE IS YOURS"
print(f"\nTesting string 2: '{test_string_2}'")
match2 = SNOW_TIMEOUT_REGEX.search(test_string_2)
if match2:
    print("Match found!")
    print(f"Duration: '{match2.group('duration')}'")
else:
    print("No match found.")
