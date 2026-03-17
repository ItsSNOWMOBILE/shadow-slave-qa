
import asyncio
import io
import aiohttp
from PIL import Image

async def download_image(url, allow_animation=False):
    print(f"Downloading {url}...")
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(str(url)) as resp:
                if resp.status == 200:
                    data = await resp.read()
                    img = Image.open(io.BytesIO(data))
                    print(f"Format: {img.format}, Mode: {img.mode}, Animated: {getattr(img, 'is_animated', False)}")
                    if allow_animation and getattr(img, "is_animated", False):
                        return img
                    return img.convert("RGBA")
    except Exception as e:
        print(f"Error: {e}")
    return None

async def main():
    # A known Tenor GIF URL (direct media link usually used by Discord)
    # Using a sample tenor gif url
    url = "https://media.tenor.com/images/d6aa9af329bdece7326fc7632617711d/tenor.gif" 
    
    print("--- Test 1: allow_animation=False ---")
    img1 = await download_image(url, allow_animation=False)
    print(f"Result 1: {img1}")
    
    print("\n--- Test 2: allow_animation=True ---")
    img2 = await download_image(url, allow_animation=True)
    print(f"Result 2: {img2}")

if __name__ == "__main__":
    asyncio.run(main())
