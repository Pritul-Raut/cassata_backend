import os
import json
import redis.asyncio as redis
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

# 1. Load the variables from the .env file into the system
load_dotenv()

# 2. Fetch the URIs safely
REDIS_URL = os.getenv("REDIS_URL")
MONGO_URL = os.getenv("MONGO_URL")

if not REDIS_URL or not MONGO_URL:
    print("⚠️ WARNING: Missing Database URIs in .env file!")

# --- REDIS SETUP ---
# decode_responses=True ensures Redis returns standard strings instead of bytes
redis_client = redis.from_url(REDIS_URL, decode_responses=True)

# --- MONGODB SETUP ---
mongo_client = AsyncIOMotorClient(MONGO_URL)
# This will automatically create a database named 'cassata_db' if it doesn't exist
db = mongo_client.cassata_db 

# Collections
users_collection = db.users
matches_collection = db.matches

# --- DATABASE FUNCTIONS ---

async def save_active_game_to_redis(room_id: str, state_dict: dict):
    """Saves the live game state to RAM. Expires automatically after 2 hours."""
    key = f"room:{room_id}"
    await redis_client.set(key, json.dumps(state_dict))
    await redis_client.expire(key, 7200) # 2 hours TTL to protect your 30MB limit

async def load_active_game_from_redis(room_id: str):
    """Fetches the live game state."""
    key = f"room:{room_id}"
    data = await redis_client.get(key)
    if data:
        return json.loads(data)
    return None

async def delete_game_from_redis(room_id: str):
    """Frees up RAM immediately when a game finishes."""
    await redis_client.delete(f"room:{room_id}")

async def save_match_history_to_mongo(room_id: str, match_result: dict, players: list):
    """Permanently saves the results to MongoDB when a game ends."""
    from datetime import datetime
    
    match_document = {
        "room_id": room_id,
        "players": players,
        "winner": match_result.get("winner"),
        "win_type": match_result.get("win_type"),
        "final_scores": match_result.get("final_scores"),
        "timestamp": datetime.utcnow().isoformat()
    }
    await matches_collection.insert_one(match_document)
    print(f"Match {room_id} saved to MongoDB successfully.")