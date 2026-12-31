from tkinter import *
from tkinter import messagebox
from PIL import Image, ImageTk
from functools import lru_cache
from time import sleep, time
from Cards import find_card_path
from Client import Player, ServerLink, DEFAULT_HOST
from includes.StatusCodes import *
from includes.VisualConstants import *
from Animations import *
from CustomCanvasObjects import *
import argparse, sys

REDRAW_DELTA = 0.2     # how often the latest table is applied again, for what waits on cards landing
MESSAGE_TIME = 5000    # ms a message from the server stays up
LEAVE_WAIT = 1         # seconds to wait for the server to confirm leaving before closing anyway
BAR_H = 200            # roughly the height of the controls under the table
MIN_SCALE = 0.6


# each card face is read from disk and resized once per size. needs the Tk window to exist
@lru_cache(maxsize=256)
def card_image(path, size):
	with Image.open(path) as img:
		return ImageTk.PhotoImage(img.resize(size))


class App(Tk):
	def __init__(self, name=None, host=DEFAULT_HOST, port=PORT, token=None):
		super().__init__()
		self.player_client = None    # set once the join screen has got us in
		self.server_link = None
		self.content = None          # the latest table from the server
		self.ready_to_quit = False
		self.leaving_at = None       # deadline while waiting to hear that we left
		self.resize_job = None
		self.round_going = True
		self.animations = []

		self.title("BlackJack")
		width = min(W, self.winfo_screenwidth())
		height = min(H + BAR_H, self.winfo_screenheight() - 60)
		self.geometry("%dx%d+%d+%d"%(width, height, (self.winfo_screenwidth() - width) // 2, (self.winfo_screenheight() - height) // 2))
		self.minsize(int(W * MIN_SCALE) + 380, int(H * MIN_SCALE) + BAR_H)
		self.configure(bg=FELT_GREEN)
		self.protocol("WM_DELETE_WINDOW", self.close)

		self.join_screen = JoinScreen(self, name, host, port, token, self.join)
		self.join_screen.place(relx=0.5, rely=0.5, anchor='center')
		if name: self.after(50, self.join_screen.submit)     # named on the command line, go straight in

	def join(self, name, host, port, token):
		"""Connect and swap the join screen for the table. Returns an error message if that fails."""
		try:
			self.player_client = Player(name, host, port, token)
		except (OSError, ValueError) as e:
			return "Cannot join %s:%d: %s"%(host, port, e)

		self.join_screen.destroy()
		self.build_game()
		self.server_link = ServerLink(self.player_client)
		self.server_link.start()
		self.print_rejoin_command()

	def build_game(self):
		# the controls are packed first so they keep their size, the table takes what is left
		self.controls = Controls(self, bg=BROWN)
		self.controls.pack(side=BOTTOM, fill=X)

		self.felt = Frame(self, bg=FELT_GREEN)
		self.felt.pack(side=TOP, fill=BOTH, expand=True)
		self.table_can = Table(self, self.felt, bd=0, highlightthickness=0, bg=FELT_GREEN)
		self.table_can.place(relx=0.5, rely=0.5, anchor='center')
		self.felt.bind('<Configure>', self.on_resize)

		self.bind('q', lambda e : self.close())
		self.bind('<space>', lambda e : self.handle_ready_or_hit())
		self.bind('s', lambda e : self.do_action(STAND))
		self.bind('d', lambda e : self.do_action(DOUBLE))
		self.bind('r', lambda e : self.do_action(END))
		self.bind('b', lambda e : self.controls.bet())

	def handle_ready_or_hit(self):
		self.do_action(HIT if self.round_going else READY)

	# the table is drawn at one scale, redraw it once the window has stopped changing size
	def on_resize(self, event):
		scale = max(MIN_SCALE, min(event.width / W, event.height / H))
		if self.resize_job: self.after_cancel(self.resize_job)
		self.resize_job = None
		if abs(scale - self.table_can.s) > 0.01:
			self.resize_job = self.after(150, lambda : self.redraw_table(scale))

	def redraw_table(self, scale):
		self.resize_job = None
		self.animations.clear()
		self.table_can.build(scale)
		if self.content:
			self.table_can.instant = True     # put cards back where they were, do not deal them again
			self.render_updates(self.content)
			self.table_can.instant = False

	def add_animation(self, animation):
		self.animations.append(animation)

	def render_updates(self, content):
		if self.round_going and (content['turn_index'] == None):
			# between rounds: clear the table once, later updates fill in names, bets and who is ready
			self.table_can.reset()
			self.round_going = False
		else:
			self.round_going = content['turn_index'] != None
			self.table_can.render_updates(content)
		self.controls.render_updates(content)

	def in_a_hand(self):
		content = self.content
		if not content or content['turn_index'] in (None, content['max_players']): return False
		return content['players'][content['index']]['active']

	def close(self):
		if not self.player_client or self.leaving_at:
			self.ready_to_quit = True
		elif self.in_a_hand():
			if messagebox.askyesno("BlackJack", "Leave in the middle of the hand?\n\nYou will stand, your bet stays in play, and your seat is held for %d seconds."%SEAT_HOLD):
				self.print_rejoin_command()
				self.ready_to_quit = True
		else:
			try:
				self.player_client.send(LEAVE)
				self.leaving_at = time() + LEAVE_WAIT
			except OSError:
				self.ready_to_quit = True

	def message(self, text):
		print(text, file=sys.stderr)
		self.controls.show_message(text)

	def process_server(self):
		# apply whatever the server has sent since the last frame, never wait for it
		while not self.server_link.updates.empty():
			kind, payload = self.server_link.updates.get()
			if kind == 'view':
				self.content = payload
				self.render_updates(payload)
				self.last_draw = time()
			elif kind == 'message':
				self.message(payload)
			elif kind == 'lost':
				self.content = None
				self.controls.render_updates(None)
				self.message("Lost connection, reconnecting...")
			elif kind == 'rejoined':
				# hands may have come and gone meanwhile, clear the table and let the next view rebuild it
				self.table_can.reset()
				self.content = None
				if payload: self.message("Reconnected")
				else:
					self.message("Reconnected as a new player, the old seat was released")
					self.print_rejoin_command()
			else:
				if kind != CLOSED:
					self.message("Lost connection to server: %s"%payload)
					self.print_rejoin_command()
				self.ready_to_quit = True

		# highlights, sums and the deck pile catch up once cards have landed
		if self.content and time() - self.last_draw >= REDRAW_DELTA:
			self.last_draw = time()
			self.render_updates(self.content)

	def start(self):
		self.last_draw = 0

		while not self.ready_to_quit:
			self.update_idletasks()
			self.update()

			if self.server_link: self.process_server()
			if self.leaving_at and time() >= self.leaving_at: break

			for animation_i in range(len(self.animations) - 1, -1, -1):
				status = self.animations[animation_i].iterate()
				if status:
					self.animations.pop(animation_i)

			sleep(0.01)
		if self.player_client: self.player_client.close()
		self.destroy()

	# on stderr, the blackjack script throws stdout away
	def print_rejoin_command(self):
		print("To rejoin your seat: " + self.player_client.rejoin_command('VisualizedBoard.py'), file=sys.stderr)

	def do_action(self, action, **fields):
		try:
			self.player_client.send(action, **fields)
		except OSError:
			self.message("Not connected, try again in a moment")


class JoinScreen(Frame):
	def __init__(self, master, name, host, port, token, on_join):
		super().__init__(master, bg=BROWN, padx=40, pady=30)
		self.on_join = on_join

		Label(self, text='BlackJack', font=('Arial',32,'bold'), bg=BROWN, fg=GOLD).grid(row=0, column=0, columnspan=2, pady=(0,20))

		self.fields = {}
		values = [('Name', name), ('Server', host), ('Port', port), ('Rejoin token', token)]
		for row, (label, value) in enumerate(values, 1):
			Label(self, text=label, font=('Arial',14), bg=BROWN, fg=WHITE).grid(row=row, column=0, sticky='e', padx=(0,10), pady=4)
			entry = Entry(self, font=('Arial',14), width=24)
			entry.insert(0, '' if value is None else str(value))
			entry.grid(row=row, column=1, pady=4)
			entry.bind('<Return>', lambda e : self.submit())
			self.fields[label] = entry
		self.fields['Name'].focus_set()

		self.button = Button(self, text='Join table', font=('Arial',16), command=self.submit, highlightbackground=BROWN)
		self.button.grid(row=5, column=0, columnspan=2, pady=(16,8))
		self.status = Label(self, text='Leave the token empty unless you are rejoining', font=('Arial',12), bg=BROWN, fg=WHITE, wraplength=360)
		self.status.grid(row=6, column=0, columnspan=2)

	def submit(self):
		name, host, port, token = [self.fields[label].get().strip() for label in ('Name', 'Server', 'Port', 'Rejoin token')]
		if not name: return self.status.config(text='Enter your name')
		if not host: return self.status.config(text='Enter the server address')
		if not port.isdigit() or not 0 < int(port) < 65536: return self.status.config(text='The port is a number from 1 to 65535')

		self.status.config(text='Connecting...')
		self.update_idletasks()
		error = self.on_join(name, host, int(port), token or None)
		if error: self.status.config(text=error)


class Controls(Frame):
	"""Under the table: messages, money, the chips that make up a bet, and a button for every action."""
	def __init__(self, master, **kwargs):
		super().__init__(master, **kwargs)
		bg = self['bg']

		self.bet_amount = 0
		self.bet_mods = []
		self.message_job = None

		self.message = Label(self, text='', font=('Arial',14), bg=bg, fg=YELLOW)
		self.message.pack(side=TOP, fill=X)

		bet_row = Frame(self, bg=bg)
		bet_row.pack(side=TOP)
		self.bank_label = Label(bet_row, text='', font=('Arial',28), width=8, bg=bg, fg=WHITE)
		self.bank_label.pack(side=LEFT)
		for chip_value, chip_color in zip(CHIP_DENOMINATIONS[:7], CHIP_COLORS):
			editor = BetModifier(chip_value, self.update_bet_label, bet_row, width=70, height=110, bg=chip_color)
			editor.pack(side=LEFT)
			editor.pack_propagate(0)
			self.bet_mods.append(editor)
		self.bet_view = Label(bet_row, text='$0', font=('Arial',28), width=8, bg=bg, fg=WHITE)
		self.bet_view.pack(side=LEFT)

		button_row = Frame(self, bg=bg)
		button_row.pack(side=TOP, pady=6)
		app = self.master
		self.buttons = {}
		for key, text, command in [
				(BET, 'Bet (B)', self.bet),
				(READY, 'Ready (Space)', lambda : app.do_action(READY)),
				(START, 'Deal', lambda : app.do_action(START)),
				(HIT, 'Hit (Space)', lambda : app.do_action(HIT)),
				(STAND, 'Stand (S)', lambda : app.do_action(STAND)),
				(DOUBLE, 'Double (D)', lambda : app.do_action(DOUBLE)),
				(END, 'Next hand (R)', lambda : app.do_action(END)),
				(LEAVE, 'Leave (Q)', app.close)]:
			button = Button(button_row, text=text, command=command, font=('Arial',14), highlightbackground=bg, takefocus=0)
			button.pack(side=LEFT, padx=3)
			self.buttons[key] = button
		self.render_updates(None)

	def update_bet_label(self):
		self.bet_amount = sum(editor.get_total() for editor in self.bet_mods)
		self.bet_view.config(text="${:,}".format(self.bet_amount))

	def bet(self):
		self.master.do_action(BET, amount=self.bet_amount)

	def show_message(self, text):
		self.message.config(text=text)
		if self.message_job: self.after_cancel(self.message_job)
		self.message_job = self.after(MESSAGE_TIME, lambda : self.message.config(text=''))

	def allow(self, key, allowed):
		self.buttons[key].config(state=NORMAL if allowed else DISABLED)

	def render_updates(self, content):
		"""Show the money and enable only what can be done now. None: not connected."""
		for key in self.buttons:
			self.allow(key, key == LEAVE)
		if not content: return

		me = content['players'][content['index']]
		self.bank_label.config(text="${:,}".format(me['money']))

		turn = content['turn_index']
		my_turn = turn == content['index']
		between_hands = turn is None
		bet = me['bet'][0] if me['bet'] else 0

		self.allow(BET, between_hands or not me['active'])
		self.allow(READY, between_hands and (bet > 0 or me['ready']))
		self.buttons[READY].config(text='Not ready (Space)' if me['ready'] else 'Ready (Space)')
		self.allow(START, between_hands and content['is_host'])
		self.allow(HIT, my_turn)
		self.allow(STAND, my_turn)
		self.allow(DOUBLE, my_turn and len(me['cards']) == 2 and me['money'] >= bet)
		self.allow(END, turn == content['max_players'] and content['is_host'])


class Table(Canvas):
	def __init__(self, app, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.app = app
		self.instant = False      # place cards without animating
		self.build(1.0)

	def build(self, s):
		"""Draw the empty table at scale s (1.0 is W x H)."""
		self.delete('all')
		self.s = s
		self.width, self.height = int(W * s), int(H * s)
		self.config(width=self.width, height=self.height)
		self.card_size = (int(CARD_W * s), int(CARD_H * s))
		self.cards_to_deal = [0] * (SEATS + 1)

		self.dealer = Dealer(self, self.width/2, 110*s, 600*s, 180*s)
		self.deck_location = self.dealer.deck_location

		self.seats = []
		player_space = self.width / (SEATS + 1)
		for i in range(SEATS):
			self.seats.append(Seat(self, i, player_space * (i + 1), 425*s, CARD_W*1.3*s, CARD_H*1.3*s))

	def font(self, size, *style):
		return ('Arial', max(8, int(size * self.s))) + style

	def render_updates(self, content):
		for i, player in enumerate(content['players']):
			seat = self.seats[player['seat']]
			seat.render_updates(player, i, i == content['index'], i == content['turn_index'])

		self.dealer.render_updates(content)

		self.tag_lower('table')

	def done_dealing(self, seat=None):
		if seat is None: return sum(self.cards_to_deal) == 0
		return self.cards_to_deal[seat] == 0

	def reset(self):
		self.dealer.reset()
		for seat in self.seats:
			seat.reset()


class Seat():
	def __init__(self, drawer_manager, seat_index, x, y, w, h):
		self.drawer = drawer_manager
		self.seat_index = seat_index
		self.hand = Hand(self.drawer, seat_index, x - self.drawer.card_size[0]/2, y - self.drawer.card_size[1]/2, (0, 25*self.drawer.s))

		self.hands = []

		bet_radius = w*0.25

		betx,bety = (x - (w/2) + bet_radius,y-(1.7*h/2))

		chip_r = 0.85*bet_radius
		

		self.turn_highlight = self.drawer.create_rectangle(x-(w/1.65),y-(h/1.65),x+(w/1.65),y+(h/1.65), fill=FELT_GREEN, outline=FELT_GREEN, width=1,tags='table')
		self.card_area = self.drawer.create_rectangle(x-(w/2),y-(h/2),x+(w/2),y+(h/2), fill=FELT_GREEN, outline=YELLOW, width=3,tags='table')
		self.bet_area = self.drawer.create_oval(betx-bet_radius, bety-bet_radius,betx+bet_radius, bety+bet_radius, fill=FELT_GREEN, outline=YELLOW, width=3,tags='table')
		self.name_tag = self.drawer.create_text(x,y-(h/2)-18*self.drawer.s, text='', fill=BLACK,font=self.drawer.font(18,'bold'))
		self.sum_hint_tag = self.drawer.create_text(x+bet_radius, bety, text='', fill=GOLD, font=self.drawer.font(18))
		self.seat_notification = SmartLabel(self.drawer, x, y, self.drawer.font(48,'bold'), 'red', 'black')
		self.ready_tag = SmartLabel(self.drawer, x, y, self.drawer.font(24,'bold'), 'lime')		


		self.bet_chips = []
		self.earnings_chips = []

		# the stake sits in the circle. a double down and the winnings go in a row above it, clear of the name
		up = bety - 1.8*chip_r
		self.bet_chips.append(Chip(self.drawer,betx,bety,chip_r))
		for i in range(3):
			self.bet_chips.append(Chip(self.drawer,betx,up,chip_r))

		for column in (1, 2, 2, 2):
			self.earnings_chips.append(Chip(self.drawer,betx + 2.1*chip_r*column,up,chip_r))

	def reset(self):
		self.drawer.itemconfigure(self.turn_highlight, fill=FELT_GREEN, outline=FELT_GREEN)
		self.drawer.itemconfigure(self.card_area, fill=FELT_GREEN)
		self.drawer.itemconfigure(self.name_tag, text='')
		self.drawer.itemconfigure(self.sum_hint_tag, text='')
		self.ready_tag.hide()
		self.seat_notification.hide()
		for chip in self.bet_chips:
			chip.reset()
		for chip in self.earnings_chips:
			chip.reset()
		self.hand.clear()


	def render_updates(self, content, seat, is_me, seat_of_turn):
		if not content['name']: #player leaving ?
			self.reset()
			return;

		if is_me and seat_of_turn:
			color = PURPLE
			fg = WHITE
		elif seat_of_turn:
			color = BLUE
			fg = BLACK
		elif is_me:
			color = ACCENT_GREEN
			fg = BLACK
		else:
			color = FELT_GREEN
			fg = BLACK


		if content['ready']:
			self.ready_tag.update("READY")
		else:
			self.ready_tag.hide()

		if content['active']: self.hand.render_updates(content['cards'])

		if self.drawer.done_dealing(seat):

			self.drawer.itemconfigure(self.turn_highlight, fill=color, outline=color)
			self.drawer.itemconfigure(self.name_tag,fill=fg)
			self.drawer.itemconfigure(self.card_area, fill=color)
			self.drawer.itemconfigure(self.name_tag, text=content['name'] + (' (away)' if content['away'] else ''))

			if content['active']:
				self.drawer.itemconfigure(self.sum_hint_tag, text='/'.join([str(val) for val in content['sum']]))
				if min(content['sum']) > 21:
					self.seat_notification.update("BUST")
			
			for chip, amount in zip(self.earnings_chips,content['earnings']):
				chip.render_updates(amount)
			for chip, amount in zip(self.bet_chips,content['bet']):
				chip.render_updates(amount)

			


class Card():
	def __init__(self, drawer_manager, canvas_obj, front_img, back_img):
		self.drawer = drawer_manager
		self.obj = canvas_obj
		self.front_img = front_img
		self.back_img = back_img

	def discard(self):
		def on_complete(animation):
			self.drawer.delete(self.obj)

		inital_pos = self.drawer.coords(self.obj)
		self.drawer.app.add_animation(
			LinearTranslation(
				self.drawer,
				self.obj,
				inital_pos,
				(self.drawer.width,self.drawer.deck_location[1]),
				DISCARD_SPEED,
				0,
				None,
				on_complete,
			)
		)

	def deal(self, start_pos, end_pos, duration, delay, seat_index):
		def on_start(animation):
			self.drawer.itemconfigure(self.obj, state='normal')

		def on_complete(animation):
			self.drawer.cards_to_deal[seat_index] -= 1
			self.flip()
			del animation

		self.drawer.app.add_animation(
			LinearTranslation(
				self.drawer,
				self.obj,
				start_pos,
				end_pos,
				duration,
				delay, # cards_to_deal delay
				on_start,
				on_complete
			)
		)
		self.drawer.cards_to_deal[seat_index] += 1

	def flip(self):
		self.drawer.itemconfigure(self.obj, image = self.front_img)

	def assign_front_image(self, path):
		self.front_img = card_image(path, self.drawer.card_size)

class Hand():
	def __init__(self, drawer_manager, seat, x, y, offset=(35,5)):
		self.x, self.y = x,y
		self.offset = offset
		self.cards = []
		self.drawer = drawer_manager
		self.seat_index = seat

	def clear(self):
		for card in self.cards:
			card.discard()
		self.cards = []

	def render_updates(self, cards, refresh=False):
		if refresh: self.clear()
		cards_on_server = len(cards) 
		cards_in_hand = len(self.cards)

		if cards_on_server == cards_in_hand: return

		for i in range(cards_in_hand, cards_on_server):
			card_name, card_suit = cards[i]
			self.add_card(find_card_path(card_name,card_suit),(DEAL_SPEED,0))

		for card in self.cards:
			self.drawer.tag_raise(card)

	def add_card(self, front_card_path, animation_info=None):
		if self.drawer.instant: animation_info = None
		n = len(self.cards)
		final_pos = (self.x + self.offset[0] * n, self.y + self.offset[1] * n)
		start_pos = self.drawer.deck_location if animation_info else final_pos

		front_img = card_image(front_card_path, self.drawer.card_size)
		back_img = card_image(find_card_path('hidden','hidden'), self.drawer.card_size)

		card_obj = self.drawer.create_image(start_pos[0], start_pos[1], anchor='nw', image=back_img, state='hidden')

		card = Card(self.drawer, card_obj, front_img, back_img)
		self.cards.append(card)

		if animation_info:
			duration, delay = animation_info
			card.deal(start_pos,final_pos, duration, DELAY * sum(self.drawer.cards_to_deal), self.seat_index)
		else:
			self.drawer.itemconfigure(card_obj, state='normal', image=front_img)

class Dealer():
	def __init__(self, drawer_manager, x, y, w, h):
		self.drawer = drawer_manager
		self.hand = Hand(self.drawer, -1, x - (w/2) + (w*0.05),y - (h/2) + (h*0.1), (self.drawer.card_size[0]*1.05,0))
		self.play_area = self.drawer.create_rectangle(x-(w/2),y-(h/2),x+(w/2),y+(h/2),fill=FELT_GREEN,outline=YELLOW,width=3,tags='table')
		self.sum_label = self.drawer.create_text(x-(w/1.7), y,text='', font=self.drawer.font(18),fill=GOLD)

		self.dealer_notification = SmartLabel(self.drawer, x, y, self.drawer.font(48,'bold'), 'red', 'black')

		self.fake_deck_cards = 15


		self.is_last_hand = True

		card_w, card_h = self.drawer.card_size
		self.deck_location = (x+(w/2)+(card_w/3), y-(card_h/2))
		self.deck = Hand(self.drawer, None, *self.deck_location, (self.drawer.s, -self.drawer.s))

		self.has_revealed_hidden = False


	def render_updates(self,content):
		if not self.has_revealed_hidden and content['turn_index'] == content['max_players']: 
			self.has_revealed_hidden = True
			first_card = content['dealer'][0]
			if len(self.hand.cards) > 1: # DIX THIS WHEN WE KNOW WHAT IS WRONT
				self.hand.cards[0].assign_front_image(find_card_path(first_card[0],first_card[1]))
				self.hand.cards[0].flip()

		self.hand.render_updates(content['dealer'])

		if not self.drawer.done_dealing(): return

		self.drawer.itemconfigure(self.sum_label, text=content['dealer_sum'])
		#notifications
		if content['dealer_sum'] != '?':

			self.drawer.tag_raise(self.dealer_notification)
			dealer_sum = int(content['dealer_sum'])
			message = None
			if dealer_sum == 21 and len(content['dealer']) == 2: #delt blackjack
				message = "Black Jack"
			elif dealer_sum > 21:
				message = "Bust"

			if message:
				self.dealer_notification.update(message)

		deck_percentange = content['deck'][0] / content['deck'][1]
		fake_percentage = len(self.deck.cards)/self.fake_deck_cards
		if deck_percentange < fake_percentage:
			self.drawer.delete(self.deck.cards.pop(-1).obj)
		#								this means there was a shuffle between refreshes
		elif len(self.deck.cards) != self.fake_deck_cards and (deck_percentange == 1 or (self.is_last_hand and not content['deck'][2] )): 
			self.simulate_shuffle(deck_percentange)
		
		self.is_last_hand = content['deck'][2]

	def simulate_shuffle(self, percentage):
		self.deck.clear()
		for i in range(int(percentage * self.fake_deck_cards)):
			self.deck.add_card(find_card_path('hidden','hidden'))


	def reset(self):
		# self.drawer.itemconfigure(self.dealer_notification, text='')
		self.has_revealed_hidden = False
		self.dealer_notification.hide()
		self.hand.clear()

if __name__ == '__main__':
	parser = argparse.ArgumentParser()
	parser.add_argument('name', nargs='?', help='join straight away under this name, without the join screen')
	parser.add_argument('--host', default=DEFAULT_HOST)
	parser.add_argument('--port', type=int, default=PORT)
	parser.add_argument('--token', help='get your seat back after a disconnect')
	args = parser.parse_args()

	app = App(args.name, args.host, args.port, args.token)
	app.start()
