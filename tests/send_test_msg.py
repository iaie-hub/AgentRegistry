import asyncio
import json
import nats
import sys

async def main():
    subject = sys.argv[1] if len(sys.argv) > 1 else "a2a.agent.broadcast.all"
    message = sys.argv[2] if len(sys.argv) > 2 else "Hello from the outside!"
    
    nc = await nats.connect("nats://127.0.0.1:4222", token="aiemas-a2a-XXNJz6gqFRX4Y9kqytISjczt7U1esMUcN9p+qUDZoZQ=")
    
    payload = {
        "source": "test-sender",
        "content": message
    }
    
    print(f"Sending message to {subject}...")
    await nc.publish(subject, json.dumps(payload).encode())
    await nc.drain()
    print("Done.")

if __name__ == "__main__":
    asyncio.run(main())
