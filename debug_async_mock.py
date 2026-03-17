
import asyncio
from unittest.mock import MagicMock, AsyncMock

async def main():
    print("Testing AsyncMock...")
    m = MagicMock()
    m.async_method = AsyncMock(return_value=123)
    
    print(f"Type of m.async_method: {type(m.async_method)}")
    
    try:
        result = await m.async_method()
        print(f"Result: {result}")
        if result == 123:
            print("✅ AsyncMock works")
        else:
            print("❌ AsyncMock returned wrong value")
    except Exception as e:
        print(f"❌ AsyncMock failed: {e}")

if __name__ == "__main__":
    asyncio.run(main())
