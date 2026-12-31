"""
Blackjack server: one table, one TCP connection per player.

Run:  python3 Server.py [port]

Every message is one JSON object on its own line.
  client -> server   {"cmd": "join", "name": "Ben"}, {"cmd": "bet", "amount": 50}, {"cmd": "hit"}, {"cmd": "ping"}, ...
  server -> client   {"type": "reply", "cmd": ..., "status": ..., "content": ...}   answer to a command
                     {"type": "view", "content": {...}}                            the table, pushed after every change
                     {"type": "notice", "content": "..."}

Disconnects: the join reply carries a token. A player who drops keeps seat and money for SEAT_HOLD seconds and gets
them back by joining with that token. Meanwhile they are stood on their turn and not dealt into new hands.

Everything runs on one asyncio loop and nothing awaits in the middle of changing the table, so there are no locks.
"""

from includes.StatusCodes import *
from BlackJack import BlackJackTable
import asyncio, json, secrets, sys

STARTING_MONEY = 1000
TURN_TIMEOUT = 30          # seconds to act before the server stands for you
HAND_END_TIMEOUT = 10      # seconds a finished hand stays up if the host does not end it
MAX_NAME_LENGTH = 20
MAX_LINE = 4096            # longest command accepted
MAX_WRITE_BUFFER = 1 << 20 # drop a client that has stopped reading


class Seated():
	def __init__(self, player_id, name, writer):
		self.id = player_id
		self.name = name
		self.writer = writer
		self.money = STARTING_MONEY
		self.token = secrets.token_hex(16)   # proves a later connection is the same player
		self.connected = True
		self.expiry = None     # timer that gives up the seat of a disconnected player
		self.expired = False   # gave it up during a hand, removed when the hand ends

	def change_money(self, change):
		self.money += change
		return self.money

	def send(self, message):
		if not self.connected or self.writer.is_closing(): return
		if self.writer.transport.get_write_buffer_size() > MAX_WRITE_BUFFER:
			self.writer.close()
			return
		self.writer.write(encode(message))


def encode(message):
	return (json.dumps(message) + "\n").encode()


class BlackJackServer():
	def __init__(self, turn_timeout=TURN_TIMEOUT, hand_end_timeout=HAND_END_TIMEOUT, seat_hold=SEAT_HOLD, idle_timeout=IDLE_TIMEOUT):
		self.table = BlackJackTable(15, 6)
		self.players = {}          # id -> Seated
		self.last_id = 0           # ids start at 1, the table treats a falsy id as an empty seat
		self.host_id = None        # the only player who may start or end a hand
		self.turn_timeout = turn_timeout
		self.hand_end_timeout = hand_end_timeout
		self.seat_hold = seat_hold
		self.idle_timeout = idle_timeout
		self.timer = None
		self.timer_key = None      # what the running timer is waiting for
		self.hands_played = 0

	# ------------------------------------------------------------ connections

	async def serve(self, host, port):
		server = await asyncio.start_server(self.handle_client, host, port, limit=MAX_LINE)
		async with server:
			await server.serve_forever()

	async def handle_client(self, reader, writer):
		player = None
		try:
			while True:
				line = await asyncio.wait_for(reader.readline(), self.idle_timeout)
				if not line: break
				if player and player.writer is not writer: break   # they reconnected on a newer connection

				try:
					message = json.loads(line)
					command = message['cmd']
				except (ValueError, KeyError, TypeError):
					writer.write(encode({'type': 'reply', 'cmd': None, 'status': ILLEGAL, 'content': 'bad message'}))
					continue

				extra = {}
				if command == PING:
					writer.write(encode({'type': 'reply', 'cmd': PING, 'status': SUCCESS, 'content': 'pong'}))
					continue
				elif command == JOIN and player is None:
					player, status, content, extra = self.join(message.get('name'), message.get('token'), writer)
				elif player is None:
					status, content = ILLEGAL, 'join first'
				else:
					status, content = self.run_command(player, command, message)

				writer.write(encode({'type': 'reply', 'cmd': command, 'status': status, 'content': content, **extra}))
				if player: self.update()
				if status == CLOSED: break
		except (OSError, asyncio.TimeoutError, ValueError):   # ValueError: line longer than MAX_LINE
			pass
		finally:
			if player and player.id in self.players and player.writer is writer:
				self.disconnect(player)
			writer.close()

	def join(self, name, token, writer):
		"""(player or None, status, content, extra reply fields)"""
		player = next((p for p in self.players.values() if p.token == token), None)
		if player: return self.rejoin(player, writer)

		# no token, or one that is no longer known: join as a new player
		if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_NAME_LENGTH or not name.isprintable():
			return None, ILLEGAL, 'name must be 1-%d characters' % MAX_NAME_LENGTH, {}
		name = name.strip()
		if any(p.name == name for p in self.players.values()):
			return None, ILLEGAL, 'the name %s is taken' % name, {}
		if not self.table.has_room():
			return None, ILLEGAL, 'the table is full', {}

		self.last_id += 1
		player = Seated(self.last_id, name, writer)
		self.players[player.id] = player
		self.table.join_table(player.id, player.change_money, lambda : None)
		if self.host_id is None: self.host_id = player.id
		content = '%s joined%s' % (name, ' as host' if self.host_id == player.id else '')
		return player, SUCCESS, content, {'token': player.token, 'rejoined': False}

	def rejoin(self, player, writer):
		old, player.writer = player.writer, writer
		old.close()      # it may not have been noticed as dead yet
		if player.expiry: player.expiry.cancel()
		player.expiry, player.expired, player.connected = None, False, True
		self.table.players[player.id].away = False
		if self.host_id is None: self.host_id = player.id
		self.notice('%s is back' % player.name)
		return player, SUCCESS, 'welcome back %s' % player.name, {'token': player.token, 'rejoined': True}

	def notice(self, text):
		print(text)
		for player in self.players.values():
			player.send({'type': 'notice', 'content': text})

	def disconnect(self, player):
		player.connected = False
		if self.host_id == player.id: self.pick_host()

		seat = self.table.players[player.id]
		seat.away, seat.ready = True, False
		if not seat.in_hand: seat.bet = []   # never deal someone in while they are gone

		player.expiry = asyncio.get_running_loop().call_later(self.seat_hold, self.expire, player)
		self.notice('%s lost connection, their seat is held for %ds' % (player.name, self.seat_hold))
		self.table.maybe_start()     # the others may all be ready now
		self.update()                # stands for them if it is their turn

	def expire(self, player):
		player.expiry = None
		player.expired = True
		if self.table.players[player.id].in_hand: return   # their bet is still being played
		self.notice("%s did not come back, their seat is free" % player.name)
		self.remove(player)
		self.table.maybe_start()
		self.update()

	def remove(self, player):
		if player.expiry: player.expiry.cancel()
		self.table.leave_table(player.id)
		del self.players[player.id]
		player.connected = False
		if self.host_id == player.id: self.pick_host()

	def pick_host(self):
		self.host_id = next((p.id for p in self.players.values() if p.connected), None)
		if self.host_id is not None:
			self.players[self.host_id].send({'type': 'notice', 'content': 'you are now the host'})

	# ------------------------------------------------------------ commands

	def run_command(self, player, command, message):
		table = self.table

		if command == VIEW:
			return SUCCESS, 'ok'

		if command == LEAVE:
			if table.players[player.id].in_hand: return INVALID, 'cannot leave during a hand'
			self.remove(player)
			table.maybe_start()
			self.update()
			return CLOSED, 'closing connection'

		if command in (START, END) and player.id != self.host_id:
			return INVALID, 'only the host can %s a hand' % command

		if command == BET:
			amount = message.get('amount')
			if type(amount) is not int or amount < 0: return INVALID, 'bet must be a whole number'
			seat = table.players[player.id]
			if not seat.in_hand:     # say what is wrong with the amount
				if 0 < amount < table.min_bet: return INVALID, 'the minimum bet is $%d' % table.min_bet
				if amount > seat.money: return INVALID, 'you only have $%d' % seat.money
			done = table.bet(player.id, amount)
		elif command == START: done = table.start_hand()
		elif command == END: done = self.end_hand()
		elif command == HIT: done = table.hit(player.id)
		elif command == STAND: done = table.stand(player.id)
		elif command == DOUBLE: done = table.double_down(player.id)
		elif command == READY: done = table.toggle_ready(player.id)
		else: return ILLEGAL, 'unknown command'

		if done: return SUCCESS, command
		return INVALID, 'cannot %s right now' % command

	def end_hand(self):
		if not self.table.end_hand(): return False
		self.hands_played += 1
		for player in list(self.players.values()):
			if player.expired: self.remove(player)
		return True

	# ------------------------------------------------------------ after every change

	def current_player(self):
		"""The player whose turn it is, None between hands and once everyone has acted."""
		table = self.table
		if not table.in_progress or table.players_done: return None
		return table.seats[table.turn]

	def update(self):
		# nobody waits for a player who has gone
		while self.current_player() and not self.players[self.current_player()].connected:
			self.table.stand(self.current_player())
		self.arm_timer()
		for player in self.players.values():
			if player.connected:
				player.send({'type': 'view', 'content': self.view_for(player.id)})

	# one timer at a time: the current turn, or a finished hand waiting to be ended. It is only restarted when what
	# it waits for changes, so other players' actions give nobody extra time (a hit does: it changes the hand size).
	def arm_timer(self):
		player_id = self.current_player()
		if player_id:
			key = (self.hands_played, player_id, len(self.table.players[player_id].hand))
			delay = self.turn_timeout
		elif self.table.in_progress and self.table.hand_done:
			key = (self.hands_played, None, None)
			delay = self.hand_end_timeout
		else:
			key = delay = None

		if key == self.timer_key: return
		if self.timer: self.timer.cancel()
		self.timer_key = key
		self.timer = asyncio.get_running_loop().call_later(delay, self.on_timeout) if key else None

	def on_timeout(self):
		self.timer = self.timer_key = None
		player_id = self.current_player()
		if player_id:
			print("%s ran out of time" % self.players[player_id].name)
			self.players[player_id].send({'type': 'notice', 'content': 'out of time, standing'})
			self.table.stand(player_id)
		else:
			self.end_hand()
		self.update()

	def view_for(self, viewer_id):
		table = self.table
		player_data = []
		for i, player_id in enumerate(table.seats):
			if not player_id:
				player_data.append({'name': None, 'money': None, 'cards': None, 'bet': [], 'sum': None,
					'seat': i, 'active': False, 'ready': False, 'earnings': [], 'away': False})
				continue

			player = table.players[player_id]
			playing = player.in_hand
			player_data.append({
				'name'     : self.players[player_id].name,
				# a player sitting out has not paid their bet yet, show what they would have left
				'money'    : player.money if playing else player.money - sum(player.bet),
				'cards'    : player.share_hand() if playing else None,
				'bet'      : player.bet,
				'sum'      : table.smart_sum(player.hand) if playing else None,
				'seat'     : i,
				'active'   : playing,
				'ready'    : player.ready,
				'earnings' : player.earnings if playing else [],
				'away'     : player.away,
			})

		return {
			'player_count' : table.players_in_hand,
			'index'        : table.players[viewer_id].seat,
			'turn_index'   : table.turn,
			'dealer'       : table.share_dealer_hand(0 if table.players_done else 1),
			'dealer_sum'   : str(max(table.smart_sum(table.dealer_hand))) if table.players_done else "?",
			'players'      : player_data,
			'max_players'  : table.max_players,
			'deck'         : [table.deck.cards_remaining, table.deck.full_deck_size, table.deck.last_hand],
			'is_host'      : viewer_id == self.host_id,
		}


if __name__ == '__main__':
	port = PORT
	if len(sys.argv) == 2:
		try:
			port = int(sys.argv[1])
		except ValueError:
			print("invalid port")

	print("server starting on port: %d"%port)

	try:
		asyncio.run(BlackJackServer().serve('0.0.0.0', port))
	except KeyboardInterrupt:
		print("Server closed")
