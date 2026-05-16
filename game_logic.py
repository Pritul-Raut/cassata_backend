import random
from typing import List, Dict, Optional

# --- Game Constants ---
SUITS = ["HEARTS", "SPADES", "DIAMONDS", "CLUBS"]
RANKS = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9, 
    "10": 10, "J": 11, "Q": 12, "K": 13, "A": 14
}

class CassataGame:
    def __init__(self, room_id: str, players: List[str]):
        """
        players: A list of 4 player IDs exactly in seating order [A, C, B, D]
        Team 1: [A, B] (Indices 0 and 2)
        Team 2: [C, D] (Indices 1 and 3)
        """
        if len(players) != 4:
            raise ValueError("Mendhi Coat requires exactly 4 players.")
            
        self.room_id = room_id
        self.players = players
        self.status = "WAITING" # WAITING, PLAYING, FINISHED
        
        # Player Data
        self.hands: Dict[str, List[dict]] = {p: [] for p in players}
        
        # Game State
        self.turn_index = 2  # Player B (Index 2) always starts first
        self.current_trick: List[dict] = []  # Cards currently on the table
        self.utari_suit: Optional[str] = None  # The leading suit of the current trick
        
        # Hukum Tracking
        self.hukum = {
            "is_opened": False,
            "suit": None,
            "card": None,       # The actual hidden card object
            "owner": players[2] # Player B always owns the Hukum initially
        }
        
        # Scoring
        self.scores = {
            "team1": {"mendhi": 0, "utari": 0, "captured_10s": []}, # Players A & B
            "team2": {"mendhi": 0, "utari": 0, "captured_10s": []}  # Players C & D
        }

    def generate_and_deal_deck(self):
        """Creates a standard 52-card deck, shuffles it, and deals blindly."""
        deck = [{"suit": suit, "rank": rank, "value": val} 
                for suit in SUITS for rank, val in RANKS.items()]
        
        random.shuffle(deck)
        
        # Deal cards: A (13), C (13), B (12 + 1 hidden), D (13)
        self.hands[self.players[0]] = deck[0:13]   # Player A
        self.hands[self.players[1]] = deck[13:26]  # Player C
        self.hands[self.players[3]] = deck[26:39]  # Player D
        
        # Player B logic (12 cards + 1 hidden Hukum)
        player_b_full_hand = deck[39:52]
        self.hukum["card"] = player_b_full_hand.pop() # Remove 1 random card to be the Hukum
        self.hands[self.players[2]] = player_b_full_hand # Player B gets the remaining 12

        self.status = "PLAYING"

    def open_hukum(self, player_id: str):
        """Logic for when a player is forced/chooses to open the hidden Hukum."""
        if self.hukum["is_opened"]:
            return False, "Hukum is already open."
            
        self.hukum["is_opened"] = True
        self.hukum["suit"] = self.hukum["card"]["suit"]
        
        # Return the card to Player B's hand
        self.hands[self.hukum["owner"]].append(self.hukum["card"])
        
        return True, f"Hukum opened by {player_id}! It is {self.hukum['suit']}."

    def get_sanitized_state_for_player(self, player_id: str) -> dict:
        """
        SECURITY CRITICAL: Never send the whole state to the client.
        We must hide other players' cards and the hidden Hukum.
        """
        # Determine player's team for score viewing
        player_index = self.players.index(player_id)
        team_id = "team1" if player_index in [0, 2] else "team2"
        
        # Count how many cards opponents have (without revealing the cards themselves)
        opponent_card_counts = {p: len(self.hands[p]) for p in self.players if p != player_id}
        
        state = {
            "room_id": self.room_id,
            "status": self.status,
            "my_turn": self.players[self.turn_index] == player_id,
            "current_turn_player": self.players[self.turn_index],
            "my_hand": self.hands[player_id], # ONLY show this player's cards
            "opponent_card_counts": opponent_card_counts,
            "table": self.current_trick,
            "hukum_status": {
                "is_opened": self.hukum["is_opened"],
                "suit": self.hukum["suit"] if self.hukum["is_opened"] else None
            },
            "scores": self.scores
        }
        return state

    # --- Next steps will be writing the play_card() validation here ---