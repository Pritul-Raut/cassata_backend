# game_logic/engine.py
import random
from .state import GameState
from .constants import generate_standard_deck

class GameEngine:
    def __init__(self, state: GameState):
        self.state = state

    # --- LOBBY LOGIC ---
    def join_team(self, player_id: str, target_team: str):
        if self.state.status != "WAITING":
            return False, "Game has already started."
        if target_team not in ["team1", "team2"]:
            return False, "Invalid team."

        # Prevent joining a team that already has 2 people (unless you are already in it)
        if len(self.state.lobby_teams[target_team]) >= 2 and player_id not in self.state.lobby_teams[target_team]:
            return False, "That team has no empty seats."

        if player_id in self.state.lobby_teams["team1"]:
            self.state.lobby_teams["team1"].remove(player_id)
        if player_id in self.state.lobby_teams["team2"]:
            self.state.lobby_teams["team2"].remove(player_id)

        self.state.lobby_teams[target_team].append(player_id)
        return True, f"Joined {target_team}"

    def start_game_from_lobby(self, player_id: str):
        if self.state.status != "WAITING":
            return False, "Game is already running."
        if player_id != self.state.host:
            return False, "Only the Host can start the game."

        team1 = self.state.lobby_teams["team1"]
        team2 = self.state.lobby_teams["team2"]

        if len(team1) != 2 or len(team2) != 2:
            return False, "Both teams must have exactly 2 players to start."

        # Alternating seating: T1, T2, T1, T2
        self.state.players = [team1[0], team2[0], team1[1], team2[1]]
        self.generate_and_deal_deck()
        self.state.status = "PLAYING"
        return True, "Game started!"

    # --- GAME SETUP ---
    def generate_and_deal_deck(self):
        deck = generate_standard_deck()
        random.shuffle(deck)
        
        self.state.hands = {player: [] for player in self.state.players}
        for i, card in enumerate(deck):
            player = self.state.players[i % 4]
            self.state.hands[player].append(card)
            
        dealer_index = random.randint(0, 3)
        hukum_owner_index = (dealer_index + 1) % 4
        hukum_owner = self.state.players[hukum_owner_index]
        self.state.turn_index = hukum_owner_index 

        # --- NEW: Phase 3 Exposed Card Logic ---
        # 1. Figure out who is on which team
        owner_team = "team1" if hukum_owner in self.state.lobby_teams["team1"] else "team2"
        opponent_team = "team2" if owner_team == "team1" else "team1"
        
        # 2. Find the teammate (the viewer)
        teammate = next((p for p in self.state.lobby_teams[owner_team] if p != hukum_owner), None)
        
        # 3. Pick a random opponent (the victim) and one of their cards
        victim = random.choice(self.state.lobby_teams[opponent_team])
        exposed_card = random.choice(self.state.hands[victim])

        hukum_card = self.state.hands[hukum_owner].pop(0) 
        self.state.hukum = {
            "is_opened": False,
            "suit": None,
            "card": hukum_card,
            "owner": hukum_owner,
            "exposed_card": {
                "viewer": teammate,
                "victim": victim,
                "card": exposed_card
            }
        }
        self.state.hands[hukum_owner].append({"suit": "HIDDEN", "rank": "?", "value": 0})

    # --- GAMEPLAY LOGIC ---
    def play_card(self, player_id: str, card_dict: dict):
        if self.state.status != "PLAYING":
            return False, "Game is not currently active."
            
        current_turn_player = self.state.players[self.state.turn_index]
        if player_id != current_turn_player:
            return False, "It is not your turn."

        # Validate they actually have the card
        has_card = False
        for c in self.state.hands[player_id]:
            if c["suit"] == card_dict["suit"] and c["rank"] == card_dict["rank"]:
                has_card = True
                break
                
        if not has_card:
            return False, "You do not have this card."

        
        # Validate Suit Following
        if len(self.state.current_trick) > 0:
            led_suit = self.state.current_trick[0]["card"]["suit"]
            
            if card_dict["suit"] != led_suit:
                # 1. Check if they actually voided the led suit
                has_led_suit = any(c["suit"] == led_suit for c in self.state.hands[player_id])
                if has_led_suit:
                    return False, f"You must follow suit! Play a {led_suit}."

                
                # Only the person who JUST revealed the Hukum is forced to play it.
                if self.state.hukum["is_opened"] and self.state.hukum.get("revealed_by") == player_id:
                    hukum_suit = self.state.hukum["suit"]
                    
                    if card_dict["suit"] != hukum_suit:
                        has_hukum = any(c["suit"] == hukum_suit for c in self.state.hands[player_id])
                        if has_hukum:
                            return False, f"You revealed the Hukum! You must play a {hukum_suit}."
                

        # Determine if it's trump
        is_trump = self.state.hukum["is_opened"] and card_dict["suit"] == self.state.hukum["suit"]
        

        # Play the card
        self.state.current_trick.append({
            "player_id": player_id, 
            "card": card_dict, 
            "is_trump": is_trump
        })
        
        if self.state.hukum.get("revealed_by") == player_id:
            self.state.hukum["revealed_by"] = None
        
        # Remove from hand
        self.state.hands[player_id] = [c for c in self.state.hands[player_id] if not (c["suit"] == card_dict["suit"] and c["rank"] == card_dict["rank"])]

        # Move turn to next player (ONLY if trick isn't full)
        if len(self.state.current_trick) < 4:
            self.state.turn_index = (self.state.turn_index + 1) % 4
            
        self.check_forced_hukum_reveal()
        return True, "Valid play"

    def open_hukum(self, player_id: str):
        """Allows a player to reveal the Hukum if they can't follow suit."""
        if self.state.hukum["is_opened"]:
            return False, "Hukum is already open."
            
        current_turn_player = self.state.players[self.state.turn_index]
        if player_id != current_turn_player:
            return False, "It's not your turn."

        if len(self.state.current_trick) == 0:
            return False, "You cannot open Hukum on the first card of a trick."

        led_suit = self.state.current_trick[0]["card"]["suit"]
        has_led_suit = any(c["suit"] == led_suit for c in self.state.hands[player_id])
        
        if has_led_suit:
            return False, f"You must follow suit ({led_suit}). Cannot open Hukum."

        # Open it
        self.state.hukum["is_opened"] = True
        
        self.state.hukum["revealed_by"] = player_id
        
        self.state.hukum["suit"] = self.state.hukum["card"]["suit"]
        
        # Give the actual card back to the owner
        owner = self.state.hukum["owner"]
        # Remove the HIDDEN placeholder
        self.state.hands[owner] = [c for c in self.state.hands[owner] if c["suit"] != "HIDDEN"]
        self.state.hands[owner].append(self.state.hukum["card"])
        
        return True, f"Hukum opened! The trump suit is {self.state.hukum['suit']}."

    def check_forced_hukum_reveal(self):
        """If the Hukum owner plays their last card, the Hukum must be revealed."""
        owner = self.state.hukum.get("owner")
        if owner and not self.state.hukum.get("is_opened", False):
            # Check if they only have the HIDDEN card left
            if len(self.state.hands.get(owner, [])) <= 1:
                self.state.hukum["is_opened"] = True
                self.state.hukum["suit"] = self.state.hukum["card"]["suit"]
                # Swap hidden with real card
                self.state.hands[owner] = [self.state.hukum["card"]]

    def evaluate_trick(self):
        """Determines the winner of the trick, updates scores, and sets next turn."""
        if len(self.state.current_trick) < 4:
            return None

        led_suit = self.state.current_trick[0]["card"]["suit"]
        hukum_suit = self.state.hukum["suit"] if self.state.hukum.get("is_opened") else None
        
        highest_play = self.state.current_trick[0]
        
        for play in self.state.current_trick[1:]:
            current_card = play["card"]
            highest_card = highest_play["card"]
            
            # Trump vs Non-Trump
            if current_card["suit"] == hukum_suit and highest_card["suit"] != hukum_suit:
                highest_play = play
            # Same Suit Battle
            elif current_card["suit"] == highest_card["suit"]:
                if current_card["value"] > highest_card["value"]:
                    highest_play = play

        winner_id = highest_play["player_id"]
        winning_team = "team1" if winner_id in self.state.lobby_teams["team1"] else "team2"
        self.state.scores[winning_team]["utari"] += 1
        # Update Scores
        for play in self.state.current_trick:
            if play["card"]["rank"] == "10":
                self.state.scores[winning_team]["mendhi"] += 1
                if "captured_10s" not in self.state.scores[winning_team]:
                    self.state.scores[winning_team]["captured_10s"] = []
                self.state.scores[winning_team]["captured_10s"].append(play["card"]["suit"])

        # Winner leads the next trick
        self.state.turn_index = self.state.players.index(winner_id)
        
        if not hasattr(self.state, "played_cards"):
            self.state.played_cards = []
        self.state.played_cards.extend([play["card"] for play in self.state.current_trick])
        
        
        self.state.current_trick = []

        # Check for Game Over
        total_cards_left = sum(len(hand) for hand in self.state.hands.values())
        if total_cards_left == 0:
            self.state.status = "FINISHED"
            self.calculate_final_result()

        return winner_id

    def calculate_final_result(self):
        """Determines who won the game based on captured Mendhis."""
        t1_mendhis = self.state.scores["team1"]["mendhi"]
        t2_mendhis = self.state.scores["team2"]["mendhi"]

        if t1_mendhis > t2_mendhis:
            winner = "Team 1"
            win_type = "KOAT" if t1_mendhis == 4 else "NORMAL"
        elif t2_mendhis > t1_mendhis:
            winner = "Team 2"
            win_type = "KOAT" if t2_mendhis == 4 else "NORMAL"
        else:
            winner = "Draw"
            win_type = "DRAW"

        self.state.match_result = {
            "winner": winner,
            "win_type": win_type,
            "final_scores": self.state.scores
        }

    # --- UI SANITIZATION ---
    def get_sanitized_state_for_player(self, player_id: str) -> dict:
        
        opponent_card_counts = {p: len(self.state.hands.get(p, [])) for p in self.state.players if p != player_id}
        
        if self.state.status == "WAITING" or not self.state.players:
            current_turn_player = None
            my_turn = False
        else:
            current_turn_player = self.state.players[self.state.turn_index]
            my_turn = (current_turn_player == player_id)

        # --- PHASE 3: SECRET SANITIZATION ---
        hukum_info = {
            "is_opened": self.state.hukum["is_opened"],
            "suit": self.state.hukum["suit"] if self.state.hukum["is_opened"] else None,
        }
        
        # Only attach the exposed card data if this player is the Viewer or the Victim!
        exposed = self.state.hukum.get("exposed_card")
        if exposed and player_id in [exposed.get("viewer"), exposed.get("victim")]:
            hukum_info["exposed_card"] = exposed
            
        return {
            "room_id": self.state.room_id,
            "status": self.state.status,
            "host": getattr(self.state, "host", None),
            "lobby_teams": getattr(self.state, "lobby_teams", {"team1": [], "team2": []}),
            "players": self.state.players,
            "my_turn": my_turn,
            "current_turn_player": current_turn_player,
            "my_hand": self.state.hands.get(player_id, []),
            "opponent_card_counts": opponent_card_counts,
            "table": self.state.current_trick,
            
            # --- THE FIXES ARE HERE ---
            "led_suit": self.state.current_trick[0]["card"]["suit"] if self.state.current_trick else None,
            "played_cards": getattr(self.state, "played_cards", []),
            
            # Use the securely built dictionary here
            "hukum_status": hukum_info, 
            "scores": self.state.scores,
            "match_result": getattr(self.state, "match_result", None)
        }