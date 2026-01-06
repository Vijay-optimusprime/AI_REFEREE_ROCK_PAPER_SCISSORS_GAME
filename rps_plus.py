import random
import asyncio
from google.adk.agents import Agent
from google.adk.tools import FunctionTool
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai.types import Content, Part


def validate_move(context, move: str) -> dict:
    """Validates the user's move."""
    move = move.lower().strip()
    valid_moves = ['rock', 'paper', 'scissors', 'bomb']
    if move not in valid_moves:
        return {'valid': False, 'error': 'Invalid move. Choose rock, paper, scissors, or bomb.'}
    if move == 'bomb' and context.state.get('user_bomb_used', False):
        return {'valid': False, 'error': 'You have already used your bomb.'}
    return {'valid': True, 'move': move}


def choose_bot_move(context) -> str:
    """Chooses the bot's move randomly."""
    moves = ['rock', 'paper', 'scissors']
    if not context.state.get('bot_bomb_used', False):
        moves.append('bomb')
    return random.choice(moves)


def resolve_round(context, user_move: str = None, bot_move: str = None) -> dict:
    """Resolves the round winner."""
    if user_move is None:
        return {'winner': 'bot', 'reason': 'Invalid user move - round wasted'}
    if user_move == bot_move:
        return {'winner': 'draw', 'reason': 'Same moves'}
    if user_move == 'bomb' or bot_move == 'bomb':
        if user_move == 'bomb' and bot_move == 'bomb':
            return {'winner': 'draw', 'reason': 'Both used bomb'}
        elif user_move == 'bomb':
            return {'winner': 'user', 'reason': 'User bomb beats bot move'}
        else:
            return {'winner': 'bot', 'reason': 'Bot bomb beats user move'}
    wins = {'rock': 'scissors', 'scissors': 'paper', 'paper': 'rock'}
    if wins.get(user_move) == bot_move:
        return {'winner': 'user', 'reason': 'Standard RPS rules'}
    else:
        return {'winner': 'bot', 'reason': 'Standard RPS rules'}


def update_game_state(context, user_move: str = None, bot_move: str = None, winner: str = None) -> dict:
    """Updates the game state after a round."""
    state = context.state
    round_num = state.get('round', 0) + 1
    user_score = state.get('user_score', 0) + (1 if winner == 'user' else 0)
    bot_score = state.get('bot_score', 0) + (1 if winner == 'bot' else 0)
    user_bomb_used = state.get('user_bomb_used', False) or (
        user_move == 'bomb' if user_move else False)
    bot_bomb_used = state.get('bot_bomb_used', False) or (
        bot_move == 'bomb' if bot_move else False)
    game_over = round_num >= 3
    context.state.update({
        'round': round_num,
        'user_score': user_score,
        'bot_score': bot_score,
        'user_bomb_used': user_bomb_used,
        'bot_bomb_used': bot_bomb_used,
        'game_over': game_over,
        'last_user_move': user_move,
        'last_bot_move': bot_move,
        'last_winner': winner
    })
    return {'updated': True}


# Create tools
validate_tool = FunctionTool(func=validate_move)
choose_bot_tool = FunctionTool(func=choose_bot_move)
resolve_tool = FunctionTool(func=resolve_round)
update_tool = FunctionTool(func=update_game_state)

# Agent instruction
instruction = """
You are the referee and bot opponent in Rock-Paper-Scissors-Plus.
Rules (explain in <=5 lines at start):
- Best of 3 rounds.
- Moves: rock, paper, scissors, bomb (once per player per game).
- Bomb beats everything except another bomb (draw).
- Standard RPS rules otherwise.
- Invalid input wastes round (user loses round, bot wins point).

Check state['round'] == 0 to detect game start, explain rules briefly, prompt for move.

For each user message (assumed to be their move):
- Use validate_move tool with move=user_message.
- If valid=False, inform user of error, but since wastes round: use choose_bot_move to get bot_move, then resolve_round with user_move=None and bot_move, get winner (should be bot), then update_game_state with user_move=None, bot_move, winner.
- If valid=True, get move from result, use choose_bot_move to get bot_move, then resolve_round with user_move and bot_move, get winner, then update_game_state with user_move, bot_move, winner.

Then respond with:
- Round {state['round']}: You played {user_move or 'invalid'}, I played {bot_move}, {reason}. Winner: {winner or 'Draw'}.
- Score: You {user_score} - Me {bot_score}.

If state['game_over']:
- Final result: {if user_score > bot_score 'You win!' elif bot_score > user_score 'I win!' else 'Draw'}.
- End game, say goodbye.
Else:
- Prompt: Your move for round {round+1}?
"""

# Create agent
agent = Agent(
    model='gemini-2.5-flash',
    name='rps_plus_referee',
    instruction=instruction,
    tools=[validate_tool, choose_bot_tool, resolve_tool, update_tool]
)

# Setup session and runner
session_service = InMemorySessionService()
runner = Runner(app_name='rps_plus', agent=agent,
                session_service=session_service)
session_id = 'game_session'
# Original: session_service.create_session(...)
# Fixed:
asyncio.run(session_service.create_session(app_name='rps_plus', user_id='player', session_id=session_id, state={
    'round': 0,
    'user_score': 0,
    'bot_score': 0,
    'user_bomb_used': False,
    'bot_bomb_used': False,
    'game_over': False
}))

# CLI loop
print("Welcome to Rock-Paper-Scissors-Plus!")
game_active = True
while game_active:
    user_input = input("Your message: ").strip()
    if not user_input:
        continue
    user_message = Content(parts=[Part(text=user_input)])
    response_parts = []
    for event in runner.run(user_id='player', session_id=session_id, new_message=user_message):
        if event.content and event.content.parts and event.content.parts[0].text:
            response_parts.append(event.content.parts[0].text)
    if response_parts:
        print(''.join(response_parts))
    # Check if game over
    session = session_service.get(
        app_name='rps_plus', user_id='player', session_id=session_id)
    if session.state.get('game_over', False):
        game_active = False
print("Game ended.")
