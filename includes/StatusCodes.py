
PORT = 6000

SEAT_HOLD = 45        # seconds a dropped player's seat and money are kept for them
PING_INTERVAL = 5     # how often a client says it is still there
IDLE_TIMEOUT = 15     # silence for this long, either way, means the connection is dead

# status codes
ILLEGAL = '400'
INVALID = '404'
SUCCESS = '200'
CLOSED  = '100'



# actions 
JOIN = 'join'
PING = 'ping'
LEAVE = 'leave'
VIEW = 'view'
START = 'start'
END = 'end'
HIT = 'hit'
STAND = 'stand'
BET = 'bet'
DOUBLE = 'double'
READY = 'ready'
