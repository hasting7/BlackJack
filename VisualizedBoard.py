from tkinter import *
from PIL import Image, ImageTk
from functools import lru_cache
from math import sin, cos, radians, sqrt
from time import sleep, time
from Cards import Deck, find_card_path
from Client import Player, ServerLink, DEFAULT_HOST
from includes.StatusCodes import *
from includes.VisualConstants import *
from Animations import *
from CustomCanvasObjects import *
from tkinter import messagebox
import argparse, sys

REDRAW_DELTA = 0.2     # how often the latest table is applied again, for what waits on cards landing


# each card face is read from disk and resized once. needs the Tk window to exist
@lru_cache(maxsize=None)
def card_image(path):
	with Image.open(path) as img:
		return ImageTk.PhotoImage(img.resize((CARD_W,CARD_H)))


class App(Tk):
	def __init__(self, name, host=DEFAULT_HOST, port=PORT, token=None):
		super().__init__()
		screen_width = self.winfo_screenwidth()
		screen_height = self.winfo_screenheight()

		user_action_height = 100

		try:
			self.player_client = Player(name, host, port, token)
		except OSError as e:
			self.destroy()
			raise SystemExit("Cannot connect to %s:%d: %s"%(host, port, e))

		self.server_link = ServerLink(self.player_client)
		self.print_rejoin_command()
		self.ready_to_quit = False
		self.round_going = True
		self.animations = []

		self.title("BlackJack")
		# self.attributes('-topmost', True) 
		self.resizable(0,0)
		self.geometry("%sx%s+%s+%s"%(W,H+user_action_height,(screen_width // 2) - (W // 2),(screen_height // 2) - ((H+user_action_height) // 2)))

		self.table_can = Table(self, width=W, height=H, bd=0, highlightthickness=0, bg=FELT_GREEN)
		self.table_can.pack()

		self.user_actions = UserActions(self, width=W, height=user_action_height, bg=BROWN)
		self.user_actions.pack()
		self.user_actions.pack_propagate(0)

		self.bind('q', lambda e: self.do_action(LEAVE))


		self.bind('<space>', lambda e : self.handle_ready_or_hit())
		self.bind('s', lambda e : self.user_actions.stand())
		self.bind('d', lambda e : self.user_actions.double())
		self.bind('r', lambda e : self.user_actions.end())

		self.bind('b', lambda e : self.user_actions.bet())

		self.protocol("WM_DELETE_WINDOW", lambda : self.do_action(LEAVE));


	def handle_ready_or_hit(self):
		if self.round_going:
			self.user_actions.hit()

		else:
			self.user_actions.ready()

	def handle_start_end(self):
		if self.round_going:
			self.user_actions.end()

		else:
			self.user_actions.start()


	def add_animation(self, animation):
		self.animations.append(animation)

		
	def render_updates(self, content):

		if self.round_going and (content['turn_index'] == None):
			self.table_can.reset()
			self.round_going = False
			print('reset')
			 # this is between rounds
			 # make it so it doesnt reset over and over and over
			 
		else:
			self.round_going = content['turn_index'] != None
			
			self.table_can.render_updates(content)

			personal_money = content['players'][content['index']]['money']
			self.user_actions.render_updates(personal_money)

	def start(self):
		self.server_link.start()
		content, last_draw = None, 0

		while not self.ready_to_quit:
			self.update_idletasks()
			self.update()

			# apply whatever the server has sent since the last frame, never wait for it
			while not self.server_link.updates.empty():
				kind, payload = self.server_link.updates.get()
				if kind == 'view':
					content, last_draw = payload, time()
					self.render_updates(content)
				elif kind == 'message':
					print(payload, file=sys.stderr)
				elif kind == 'rejoined':
					# hands may have come and gone meanwhile, clear the table and let the next view rebuild it
					self.table_can.reset()
					content = None
					if payload: print("Reconnected", file=sys.stderr)
					else:
						print("Reconnected as a new player, the old seat was released", file=sys.stderr)
						self.print_rejoin_command()
				else:
					if kind != CLOSED:
						print("Lost connection to server: %s"%payload, file=sys.stderr)
						self.print_rejoin_command()
					self.ready_to_quit = True

			# highlights, sums and the deck pile catch up once cards have landed
			if content and time() - last_draw >= REDRAW_DELTA:
				last_draw = time()
				self.render_updates(content)

			for animation_i in range(len(self.animations) - 1, -1, -1):
				status = self.animations[animation_i].iterate()
				if status:
					self.animations.pop(animation_i)


			sleep(0.01)
		self.player_client.close()
		self.destroy()

	# on stderr, the blackjack script throws stdout away
	def print_rejoin_command(self):
		print("To rejoin your seat: " + self.player_client.rejoin_command('VisualizedBoard.py'), file=sys.stderr)

	def do_action(self, action, **fields):
		try:
			self.player_client.send(action, **fields)
		except OSError:
			print("Not connected, try again in a moment", file=sys.stderr)

class UserActions(Frame):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)

		self.bet_mods = []

		self.bet_amount = 0

		third = self['width']*0.33

		self.money_frame = Frame(self,height=self['height'],bg=self['bg'])
		self.money_frame.pack(side=LEFT)

		self.bet_frame = Frame(self, height=self['height'],bg=self['bg'])
		self.bet_frame.pack(side=TOP)


		font_size = 18
		bet_inc_size = 24

		for chip_value, chip_color in zip(CHIP_DENOMINATIONS[:7], CHIP_COLORS):
			editor = BetModifier(chip_value,self.update_bet_label, self.bet_frame,width=55,height=self.bet_frame['height'],bg=chip_color)
			editor.pack(side=LEFT)
			editor.pack_propagate(0)
			self.bet_mods.append(editor)


		self.bank_label = Label(self.money_frame,text='',font=('Arial',32),width=10,bg=self.money_frame['bg'],fg=WHITE)
		self.bank_label.pack()

		self.bet_view = Label(self.bet_frame,text='$0',font=('Arial',32),width=10,bg=self.bet_frame['bg'],fg=WHITE)
		self.bet_view.pack(side=LEFT)


		self.update_bet_label()

	def change_bet(self, amount):
		self.bet_amount += amount
		self.update_bet_label()

	def update_bet_label(self):
		total_bet = 0
		for editor in self.bet_mods:
			total_bet += editor.get_total()

		self.bet_amount = total_bet


		self.bet_view.config(text="${:,}".format(self.bet_amount))

	def hit(self):
		print("hitting")
		self.master.do_action(HIT)

	def start(self):
		print("start")
		self.master.do_action(START)

	def end(self):
		print("ending")
		self.master.do_action(END)

	def stand(self):
		print("stading")
		self.master.do_action(STAND)

	def ready(self):
		print("ready/unready")
		self.master.do_action(READY)

	def double(self):
		print("double")
		self.master.do_action(DOUBLE)

	def bet(self):
		print('betting',self.bet_amount)
		self.master.do_action(BET, amount=self.bet_amount)

	def render_updates(self,personal_money):
		self.bank_label.config(text="${:,}".format(personal_money))


class Table(Canvas):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)

		self.seats = []
		self.players = []
		self.dealer = Dealer(self, W/2, 110, 600,180)
		self.deck_location = self.dealer.deck_location


		self.cards_to_deal = [0] * (SEATS + 1)

		player_space = W / (SEATS + 1)
		y = 425
		x = player_space
		scale = 1.3
		width = CARD_W*scale
		height = CARD_H*scale

		for i in range(SEATS):
			seat = Seat(self, i, x ,y, width, height)
			self.seats.append(seat)
			x += player_space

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
		self.hand = Hand(self.drawer, seat_index, x - (CARD_W /2),y  - (CARD_H /2), (0, 25))

		self.hands = []

		bet_radius = w*0.25

		betx,bety = (x - (w/2) + bet_radius,y-(1.7*h/2))

		chip_r = 0.85*bet_radius
		

		self.turn_highlight = self.drawer.create_rectangle(x-(w/1.65),y-(h/1.65),x+(w/1.65),y+(h/1.65), fill=FELT_GREEN, outline=FELT_GREEN, width=1,tags='table')
		self.card_area = self.drawer.create_rectangle(x-(w/2),y-(h/2),x+(w/2),y+(h/2), fill=FELT_GREEN, outline=YELLOW, width=3,tags='table')
		self.bet_area = self.drawer.create_oval(betx-bet_radius, bety-bet_radius,betx+bet_radius, bety+bet_radius, fill=FELT_GREEN, outline=YELLOW, width=3,tags='table')
		self.name_tag = self.drawer.create_text(x,y-(h/2)-10, text='', fill=BLACK,font=('Arial',18,'bold'))
		self.sum_hint_tag = self.drawer.create_text(x+bet_radius, bety, text='', fill=GOLD, font=('Arial',18))
		self.seat_notification = SmartLabel(self.drawer, x, y, ('Arial',48, 'bold'), 'red', 'black')
		self.ready_tag = SmartLabel(self.drawer, x, y, ('Arial',24,'bold'), 'lime')		


		self.bet_chips = []
		self.earnings_chips = []

		locations = []
		dist = chip_r * 1.75
		for i in range(0,360,int(360/7)):
			x = cos(i) *dist
			y = sin(i) *dist
			locations.append((x+betx,y+bety))

		self.bet_chips.append(Chip(self.drawer,betx,bety,chip_r))
		for i in range(3):
			x,y = locations.pop(0)
			self.bet_chips.append(Chip(self.drawer,x,y,chip_r))

		for i in range(4):
			x,y = locations.pop(0)
			self.earnings_chips.append(Chip(self.drawer,x,y,chip_r))


		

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
		self.drawer.master.add_animation(
			LinearTranslation(
				self.drawer,
				self.obj,
				inital_pos,
				(W,self.drawer.deck_location[1]),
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

		self.drawer.master.add_animation(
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
		self.front_img = card_image(path)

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
		n = len(self.cards)
		final_pos = (self.x + self.offset[0] * n, self.y + self.offset[1] * n)
		start_pos = self.drawer.deck_location if animation_info else final_pos

		front_img = card_image(front_card_path)
		back_img = card_image(find_card_path('hidden','hidden'))

		card_obj = self.drawer.create_image(start_pos[0], start_pos[1], anchor='nw', image=back_img, state='hidden')

		card = Card(self.drawer, card_obj, front_img, back_img)
		self.cards.append(card)

		if animation_info:
			duration, delay = animation_info
			card.deal(start_pos,final_pos, duration, DELAY * sum(self.drawer.cards_to_deal), self.seat_index)
		else:
			self.drawer.itemconfigure(card_obj, state='normal')

class Dealer():
	def __init__(self, drawer_manager, x, y, w, h):
		self.drawer = drawer_manager
		self.hand = Hand(self.drawer, -1, x - (w/2) + (w*0.05),y - (h/2) + (h*0.1), (CARD_W*1.05,0))
		self.play_area = self.drawer.create_rectangle(x-(w/2),y-(h/2),x+(w/2),y+(h/2),fill=FELT_GREEN,outline=YELLOW,width=3,tags='table')
		self.sum_label = self.drawer.create_text(x-(w/1.7), y,text='', font=('Arial',18),fill=GOLD)

		self.dealer_notification = SmartLabel(self.drawer, x, y, ('Arial',48, 'bold'), 'red', 'black')

		self.fake_deck_cards = 15


		self.is_last_hand = True

		self.deck = Hand(self.drawer, None, x+(w/2)+(CARD_W/3), y-(CARD_H/2), (1,-1))
		self.deck_location = (x+(w/2)+(CARD_W/3), y-(CARD_H/2))

		self.has_revealed_hidden = False


	def render_updates(self,content):
		if not self.has_revealed_hidden and content['turn_index'] == content['max_players']: 
			self.has_revealed_hidden = True
			first_card = content['dealer'][0]
			print(self.hand.cards)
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
	from faker import Faker

	parser = argparse.ArgumentParser()
	parser.add_argument('name', nargs='?')
	parser.add_argument('--host', default=DEFAULT_HOST)
	parser.add_argument('--port', type=int, default=PORT)
	parser.add_argument('--token', help='get your seat back after a disconnect')
	args = parser.parse_args()

	app = App(args.name or Faker().first_name(), args.host, args.port, args.token)

	app.start()
