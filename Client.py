from includes.StatusCodes import *
import socket, datetime, sys, json, os, time, threading, queue, shlex, argparse
from Cards import terminal_name
# from VisualisedBoard import App

DEFAULT_HOST = '3.16.51.175'
RECONNECT_FOR = SEAT_HOLD + IDLE_TIMEOUT   # the server may take that long to notice we dropped


class Player():
	"""The connection to the server. Messages are one JSON object per line, see Server.py."""
	def __init__(self, name, host=DEFAULT_HOST, port=PORT, token=None):
		self.name, self.host, self.port = name, host, port
		self.token = token
		self.view = None          # the latest table the server pushed
		self.server = None
		self.send_lock = threading.Lock()
		self.closed = threading.Event()
		self.connect()
		threading.Thread(target=self.keep_alive, daemon=True).start()

	def connect(self):
		"""(Re)connect and join. With a token the server gives the old seat back."""
		if self.server: self.server.close()
		server = socket.create_connection((self.host, self.port), timeout=IDLE_TIMEOUT)
		with self.send_lock:
			self.server = server
			self.lines = server.makefile('rb')

		self.send(JOIN, name=self.name, token=self.token)
		reply = self.wait_for(JOIN)
		if reply['status'] != SUCCESS:
			server.close()
			raise ConnectionError("could not join: %s"%reply['content'])
		self.token, self.rejoined = reply['token'], reply['rejoined']

	def reconnect(self, seconds=RECONNECT_FOR):
		deadline = time.monotonic() + seconds
		while time.monotonic() < deadline and not self.closed.is_set():
			try:
				self.connect()
				return True
			except (OSError, ValueError):
				time.sleep(1)
		return False

	def keep_alive(self):
		while not self.closed.wait(PING_INTERVAL):
			try:
				self.send(PING)
			except OSError:
				pass       # whoever is reading notices and reconnects

	def close(self):
		self.closed.set()
		self.server.close()

	def rejoin_command(self, script):
		words = ['python3', script, self.name, '--token', self.token]
		if self.host != DEFAULT_HOST: words += ['--host', self.host]
		if self.port != PORT: words += ['--port', str(self.port)]
		return ' '.join(shlex.quote(word) for word in words)

	def send(self, command, **fields):
		with self.send_lock:
			self.server.sendall((json.dumps({'cmd': command, **fields}) + "\n").encode())

	def read(self):
		line = self.lines.readline()
		if not line: raise ConnectionError("the server closed the connection")
		return json.loads(line)

	def wait_for(self, command):
		while True:
			message = self.read()
			if message['type'] == 'view':
				self.view = message['content']
			elif message['type'] == 'reply' and message['cmd'] == command:
				return message

	# send a command and wait for its answer (the terminal client, the GUI reads on a ServerLink)
	def take_action(self, command, **fields):
		self.send(command, **fields)
		reply = self.wait_for(command)
		return reply['status'], reply['content']

	def mainloop(self):
		while (1):
			try:
				self.take_action(VIEW)
				self.take_action(VIEW)    # the table follows each reply, the second call picks up the first one's
				display(self.view)

				words = input("Command (bet N, ready, hit, stand, double, end, leave): ").split()
				if not words: continue

				fields = {}
				if words[0] == BET and len(words) == 2 and words[1].isdigit():
					fields['amount'] = int(words[1])

				status, content = self.take_action(words[0], **fields)
				print("%s\n%s"%(status, content))

				if status == CLOSED:
					break
			except (OSError, ValueError):
				print("Lost connection, reconnecting...")
				if not self.reconnect(): break

		self.close()


class ServerLink(threading.Thread):
	"""
	Reads from the server on its own thread, so the window never waits for the network. Reconnects if the line drops.

	updates: ('view', table), ('message', text), ('rejoined', got_old_seat) after a reconnect,
	         (CLOSED, None) after leaving, or (None, error) once reconnecting has failed
	"""
	def __init__(self, player):
		super().__init__(daemon=True)
		self.player = player
		self.updates = queue.Queue()

	def run(self):
		while True:
			try:
				message = self.player.read()
			except (OSError, ValueError) as e:
				if self.player.closed.is_set(): return
				self.updates.put(('message', "Lost connection, reconnecting..."))
				if not self.player.reconnect():
					self.updates.put((None, e))
					return
				self.updates.put(('rejoined', self.player.rejoined))
				continue

			kind, content = message['type'], message['content']
			if kind == 'view':
				self.updates.put(('view', content))
			elif kind == 'reply' and message['status'] == CLOSED:
				self.updates.put((CLOSED, None))
				return
			elif kind == 'notice' or message['status'] != SUCCESS:
				self.updates.put(('message', content))


def center(text, space):
	padding = space - len(text)
	left_padding = padding // 2
	right_padding = padding - left_padding

	return ' '*left_padding+text+' '*right_padding

def player_area_generator(player_data, is_turn, is_me, width, padding=3):
	sum_hint = player_data['sum']

	hint_display = str(sum_hint[0]) if len(sum_hint) == 1 else '/'.join([str(value) for value in sum_hint])

	if is_turn:
		wrapper = "\033[42m%s\033[0m"
	elif is_me:
		wrapper = "\033[100m%s\033[0m"
	else:
		wrapper = "%s"
	bet = '$0' if not player_data['bet'] else '$%s'%str(player_data['bet'])
	yield wrapper%center(bet,width)
	yield wrapper%' '*width
	len_hint_display = len(hint_display) + padding
	hand = ' '.join([terminal_name(name, suit) for name, suit in player_data['cards']])
	yield wrapper%(center(hand, width - len_hint_display)+hint_display+' '*padding)
	yield wrapper%' '*width
	name = player_data['name'] + (' (away)' if player_data['away'] else '')
	data_length = len(name) + len(str(player_data['money'])) + 1 + padding * 2
	yield wrapper%((' '*padding)+name+(' '*(width -data_length))+'$'+str(player_data['money'])+(' '*padding))
	yield wrapper%center("seat: %d"%player_data['seat'],width)
	yield wrapper%' '*width
	yield None


def display(board_data):

	seated = [player for player in board_data['players'] if player['cards']]
	if not seated: return

	player_area = 40
	screen_width = player_area * len(seated)
	
	os.system('clear')

	dealer_string = ' '.join([terminal_name(name, suit) for name, suit in board_data['dealer']])

	print(center("Dealer",screen_width))
	print()
	print(center(dealer_string,screen_width))
	print(center(board_data['dealer_sum'],screen_width))
	print()
	
	generators = [
		player_area_generator(
			player,board_data['turn_index'] == player['seat'],
			board_data['index'] == player['seat'],
			player_area
		) for player in seated
	]

	terminated = False
	while not terminated:
		complete_line = ''
		for gen in generators:
			line = next(gen)
			if not line: terminated = True
			else: complete_line += line

		print(complete_line)



if __name__ == '__main__':
	from faker import Faker

	parser = argparse.ArgumentParser()
	parser.add_argument('name', nargs='?')
	parser.add_argument('--host', default=DEFAULT_HOST)
	parser.add_argument('--port', type=int, default=PORT)
	parser.add_argument('--token')
	args = parser.parse_args()

	player = Player(args.name or Faker().first_name(), args.host, args.port, args.token)
	print("To rejoin your seat: " + player.rejoin_command('Client.py'))
	player.mainloop()

