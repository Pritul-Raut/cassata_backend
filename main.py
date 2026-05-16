# main.py
import asyncio
import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from typing import Dict

from game_logic.state import GameState
from game_logic.engine import GameEngine

from database import (
    save_active_game_to_redis,
    load_active_game_from_redis,
    delete_game_from_redis,
    save_match_history_to_mongo
)

app = FastAPI(title="Cassata Game Server")

class ConnectionManager:
    def __init__(self):
        self.rooms: Dict[str, Dict[str, WebSocket]] = {}
        self.games: Dict[str, GameEngine] = {}
        self.lockers: Dict[str, asyncio.Lock] = {}

    def get_locker(self, room_id: str) -> asyncio.Lock:
        """Returns a unique async lock for a specific room to prevent race conditions."""
        if room_id not in self.lockers:
            self.lockers[room_id] = asyncio.Lock()
        return self.lockers[room_id]

    async def connect(self, websocket: WebSocket, room_id: str, player_name: str):
        await websocket.accept()
        
        # 1. MEMORY CHECK: Load from Redis if server restarted
        if room_id not in self.games:
            redis_data = await load_active_game_from_redis(room_id)
            if redis_data:
                state = GameState.from_dict(redis_data)
                self.games[room_id] = GameEngine(state)

        if room_id not in self.rooms:
            self.rooms[room_id] = {}
            
        # 2. RECONNECT & LOBBY CAPACITY VALIDATION
        if room_id in self.games:
            engine = self.games[room_id]
            if engine.state.status == "WAITING":
                # Lobby Phase
                if len(self.rooms.get(room_id, {})) >= 4 and player_name not in self.rooms[room_id]:
                    await websocket.send_text(json.dumps({"type": "ERROR", "message": "Room is full!"}))
                    await websocket.close()
                    return False
            else:
                # Playing Phase: Prevent new people from joining a mid-game table
                if player_name not in engine.state.players:
                    await websocket.send_text(json.dumps({"type": "ERROR", "message": "Game is already in progress. You cannot join."}))
                    await websocket.close()
                    return False

        # Fallback Max 4 check
        elif len(self.rooms.get(room_id, {})) >= 4 and player_name not in self.rooms.get(room_id, {}):
            await websocket.send_text(json.dumps({"type": "ERROR", "message": "Room is full!"}))
            await websocket.close()
            return False

        self.rooms[room_id][player_name] = websocket
        return True

    def disconnect(self, room_id: str, player_name: str):
        """Safely removes a player's connection. Does NOT delete the game engine."""
        if room_id in self.rooms and player_name in self.rooms[room_id]:
            del self.rooms[room_id][player_name]
            if len(self.rooms[room_id]) == 0:
                del self.rooms[room_id]

    async def broadcast_game_state(self, room_id: str):
        """Sends the exact sanitized state to each player in the room."""
        if room_id not in self.games or room_id not in self.rooms:
            return
        engine = self.games[room_id]
        
        for p_name, connection in self.rooms[room_id].items():
            sanitized_state = engine.get_sanitized_state_for_player(p_name)
            message = {"type": "GAME_STATE_UPDATE", "state": sanitized_state}
            try:
                await connection.send_text(json.dumps(message))
            except Exception as e:
                # print(f"Failed to send state to {p_name}: {e}")
                pass

    async def broadcast_system_message(self, room_id: str, message: str):
        """Sends a text alert to everyone in the room."""
        if room_id in self.rooms:
            payload = json.dumps({"type": "SYSTEM", "message": message})
            for connection in self.rooms[room_id].values():
                try:
                    await connection.send_text(payload)
                except Exception:
                    pass

manager = ConnectionManager()

@app.get("/")
async def initial():
    return {"message": "backend is running"}

@app.websocket("/ws/game/{room_id}/{player_name}")
async def websocket_endpoint(websocket: WebSocket, room_id: str, player_name: str):
    
    # 1. SECURITY: Only allow numeric room PINs
    if not room_id.isdigit():
        await websocket.accept()
        await websocket.send_text(json.dumps({"type": "ERROR", "message": "Invalid Room ID. Must be numbers only."}))
        await websocket.close()
        return

    player_name = player_name.lower()
    joined = await manager.connect(websocket, room_id, player_name)
    if not joined:
        return

    # 2. ACQUIRE LOCK FOR LOBBY SETUP
    lock = manager.get_locker(room_id)
    
    async with lock:
        # Reconnect detection
        if room_id in manager.games and manager.games[room_id].state.status != "WAITING":
            engine = manager.games[room_id]
            sanitized_state = engine.get_sanitized_state_for_player(player_name)
            await websocket.send_text(json.dumps({"type": "GAME_STATE_UPDATE", "state": sanitized_state}))
            await manager.broadcast_system_message(room_id, f"{player_name} reconnected.")
        else:
            await manager.broadcast_system_message(room_id, f"{player_name} joined the lobby.")

        # Init Engine / Auto Assign Lobby Teams
        if room_id not in manager.games:
            state = GameState(room_id, [player_name]) 
            engine = GameEngine(state)
            engine.join_team(player_name, "team1") 
            manager.games[room_id] = engine
            asyncio.create_task(save_active_game_to_redis(room_id, engine.state.to_dict()))
        else:
            engine = manager.games[room_id]
            if not getattr(engine.state, 'host', None):
                engine.state.host = player_name

            if engine.state.status == "WAITING":
                t1 = engine.state.lobby_teams["team1"]
                t2 = engine.state.lobby_teams["team2"]
                if player_name not in t1 and player_name not in t2:
                    if len(t1) < 2:
                        engine.join_team(player_name, "team1")
                    elif len(t2) < 2:
                        engine.join_team(player_name, "team2")
                asyncio.create_task(save_active_game_to_redis(room_id, engine.state.to_dict()))

    # Release lock, broadcast UI update
    await manager.broadcast_game_state(room_id)

    # 3. MAIN WEBSOCKET LOOP
    try:
        while True:
            data = await websocket.receive_text()
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                continue
                
            action = payload.get("action")
            
            # Fast-pass the Heartbeat Ping so it doesn't block gameplay processing
            if action == "PING":
                continue 

            # ACQUIRE LOCK FOR GAMEPLAY ACTIONS
            async with lock:
                if room_id not in manager.games:
                    await websocket.send_text(json.dumps({"type": "ERROR", "message": "Waiting for players..."}))
                    continue

                engine = manager.games[room_id]
                state_changed = False

                if action == "PLAY_CARD" and "card" in payload:
                    success, msg = engine.play_card(player_name, payload.get("card"))
                    if success:
                        # Show the played card to everyone instantly
                        await manager.broadcast_game_state(room_id)
                        
                        # Wait & Evaluate if the trick is full
                        if len(engine.state.current_trick) == 4:
                            await asyncio.sleep(2.0) # Pause so humans can see the trick
                            winner = engine.evaluate_trick()
                            if winner:
                                await manager.broadcast_system_message(room_id, f"🏆 {winner} won the trick!")
                        
                        state_changed = True
                    else:
                        await websocket.send_text(json.dumps({"type": "ERROR", "message": msg}))

                elif action == "OPEN_HUKUM":
                    success, msg = engine.open_hukum(player_name)
                    if success:
                        await manager.broadcast_system_message(room_id, msg)
                        state_changed = True
                    else:
                        await websocket.send_text(json.dumps({"type": "ERROR", "message": msg}))

                elif action == "JOIN_TEAM":
                    success, msg = engine.join_team(player_name, payload.get("team"))
                    if success:
                        state_changed = True
                    else:
                        await websocket.send_text(json.dumps({"type": "ERROR", "message": msg}))

                elif action == "START_GAME":
                    success, msg = engine.start_game_from_lobby(player_name)
                    if success:
                        await manager.broadcast_system_message(room_id, "Game Started! Good luck.")
                        state_changed = True
                    else:
                        await websocket.send_text(json.dumps({"type": "ERROR", "message": msg}))
                        
                if action == "SYNC_STATE":
                    # Instantly send the state ONLY to the player who asked for it
                    sanitized_state = engine.get_sanitized_state_for_player(player_name)
                    await websocket.send_text(json.dumps({"type": "GAME_STATE_UPDATE", "state": sanitized_state}))
                    continue
                # POST ACTION SYNC & BACKUP
                if state_changed:
                    await manager.broadcast_game_state(room_id)
                    asyncio.create_task(save_active_game_to_redis(room_id, engine.state.to_dict()))

                    if engine.state.status == "FINISHED":
                        asyncio.create_task(save_match_history_to_mongo(room_id, engine.state.match_result, engine.state.players))
                        asyncio.create_task(delete_game_from_redis(room_id))
                        del manager.games[room_id]
                        await manager.broadcast_system_message(room_id, "Game Over! Results saved.")

    except WebSocketDisconnect:
        manager.disconnect(room_id, player_name)
        
        