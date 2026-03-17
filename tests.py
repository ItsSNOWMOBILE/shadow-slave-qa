import requests
import re
import json

def fetch_and_process_next_data():
    # URL to fetch the HTML
    url = "https://www.chereads.com/chapterlist/22196546206090805"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Referer": "https://www.chereads.com/novel/22196546206090805",
    }

    try:
        # Fetch the HTML content
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        html_content = response.text

        # Extract JSON from the <script> tag with id="__NEXT_DATA__"
        match = re.search(r'<script id="__NEXT_DATA__" type="application/json" [^>]*>(.*?)</script>', html_content, re.DOTALL)
        if not match:
            print("Could not find the embedded JSON in the HTML.")
            return

        # Parse the JSON data
        json_data = json.loads(match.group(1))

        # Navigate to the volumeItems data
        volume_items = json_data.get("props", {}).get("pageProps", {}).get("data", {}).get("volumeItems", [])

        # Process the chapters
        chapters = []
        for volume in volume_items:
            chapters.extend(volume.get("chapterItems", []))
        
        # Sort chapters by chapterIndex
        chapters.sort(key=lambda x: x["chapterIndex"])

        # Separate privileged and non-privileged chapters
        non_privileged = [ch for ch in chapters if ch["chapterLevel"] == 0]
        privileged = [ch for ch in chapters if ch["chapterLevel"] > 0]

        # Print results
        print("Non-Privileged Chapters:")
        for ch in non_privileged:
            print(f"Chapter {ch['chapterIndex']}: {ch['chapterName']} (ID: {ch['chapterId']})")

        print("\nPrivileged Chapters:")
        for ch in privileged:
            print(f"Chapter {ch['chapterIndex']}: {ch['chapterName']} (ID: {ch['chapterId']})")

    except requests.RequestException as e:
        print(f"Error fetching the chapter list: {e}")
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON: {e}")

# Run the test function
fetch_and_process_next_data()
