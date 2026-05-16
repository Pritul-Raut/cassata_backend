# game_logic/constants.py

SUITS = ['HEARTS', 'SPADES', 'DIAMONDS', 'CLUBS']

# Values are used to determine which card wins a trick
RANKS = {
    '2': 2, '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, 
    '8': 8, '9': 9, '10': 10, 'J': 11, 'Q': 12, 'K': 13, 'A': 14
}

def generate_standard_deck():
    """Generates a standard 52-card deck."""
    deck = []
    for suit in SUITS:
        for rank, value in RANKS.items():
            deck.append({"suit": suit, "rank": rank, "value": value})
    return deck