# game_logic/state.py

class GameState:
    def __init__(self, room_id: str, players: list):
        self.room_id = room_id
        # Start the game in WAITING mode for the Lobby
        self.status = "WAITING" 
        
        # Lobby Tracking Variables
        self.host = players[0] if players else None
        self.lobby_teams = {
            "team1": [], # Max 2
            "team2": []  # Max 2
        }
        
        # Core Game Variables
        self.players = [] # Set when the host clicks Start
        self.hands = {}
        self.current_trick = []
        self.turn_index = 0
        self.utari_suit = None
        
        # ---> NEW: Easy Mode Tracker Memory <---
        self.played_cards = [] 
        
        # Hukum state
        self.hukum = {
            "is_opened": False, 
            "suit": None, 
            "card": None, 
            "owner": None,
            "exposed_card": None
        }
        
        # Scores (Pre-initialized to prevent KeyErrors!)
        self.scores = {
            "team1": {"mendhi": 0, "utari": 0, "captured_10s": []}, 
            "team2": {"mendhi": 0, "utari": 0, "captured_10s": []}
        }
        self.match_result = {}

    def to_dict(self):
        """Converts the state into a JSON-serializable dictionary for Redis/MongoDB."""
        return {
            "room_id": self.room_id,
            "status": self.status,
            "host": self.host,
            "lobby_teams": self.lobby_teams,
            "players": self.players,
            "hands": self.hands,
            "turn_index": self.turn_index,
            "current_trick": self.current_trick,
            "utari_suit": self.utari_suit,
            "played_cards": self.played_cards, # <--- SAVES TRACKER TO DATABASE
            "hukum": self.hukum,
            "scores": self.scores,
            "match_result": getattr(self, "match_result", None)
        }

    @classmethod
    def from_dict(cls, data: dict):
        """Rehydrates a JSON dictionary back into a GameState object."""
        state = cls(data["room_id"], [])
        state.status = data.get("status", "WAITING")
        state.host = data.get("host")
        state.lobby_teams = data.get("lobby_teams", {"team1": [], "team2": []})
        state.players = data.get("players", [])
        state.hands = data.get("hands", {})
        state.turn_index = data.get("turn_index", 0)
        state.current_trick = data.get("current_trick", [])
        state.utari_suit = data.get("utari_suit")
        state.played_cards = data.get("played_cards", []) # <--- LOADS TRACKER FROM DATABASE
        
        state.hukum = data.get("hukum", {
            "is_opened": False, 
            "suit": None, 
            "card": None, 
            "owner": None, 
            "exposed_card": None
        })
        state.scores = data.get("scores", {"team1": {"mendhi": 0, "utari": 0, "captured_10s": []}, "team2": {"mendhi": 0, "utari": 0, "captured_10s": []}})
        if "match_result" in data and data["match_result"]:
            state.match_result = data["match_result"]
        return state