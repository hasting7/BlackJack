from Cards import Deck
from random import choice, gauss

class PlayerData():
	def __init__(self, player_id, seat, money_updater, leave_updater):
		self.id = player_id
		self.money_updater = money_updater
		self.leave_updater = leave_updater

		self.money = self.money_updater(0)
		self.bet = []
		self.earnings = []
		self.hand = []

		self.seat = seat

		self.in_hand = False

		self.ready = False
		self.away = False      # disconnected, the seat is only being held

	def share_hand(self):
		cards = []

		for card in self.hand:
			cards.append(card.information)

		return cards

	def has_a_bet(self):
		return len(self.bet) > 0 and min(self.bet) > 0


	def end_of_hand(self):
		self.bet = []
		self.earnings = []
		self.hand = []
		self.in_hand = False

	def payout(self, change):
		self.money = self.money_updater(change)


class BlackJackTable():
	def __init__(self, min_bet, max_players):
		self.players = {}
		self.min_bet = min_bet
		self.max_players = 6
		self.players_at_table = 0

		self.deck = Deck(6)

		self.ready_threshold = 0.55

		# turn is based on active_player array
		self.in_progress = False
		self.turn = None
		self.players_done = None
		self.hand_done = None

		self.dealer_hand = []
		self.dealer_bust = False

		# self.active_players = [None] * self.max_players
		self.players_in_hand = 0

		self.open_seats = list(range(0,self.max_players))
		self.seats = [None] * self.max_players

	def has_room(self):
		return self.players_at_table < self.max_players

	def start_hand(self):
		if self.in_progress: return False

		self.players_in_hand = 0
		for pid, player in self.players.items():
			print(player.id, player.bet, player.money)
			if player.has_a_bet():
				player.money = player.money_updater( -1 * player.bet[0])
				player.in_hand = True
				player.ready = False
				self.players_in_hand += 1 
			else:
				player.in_hand = False

		if self.players_in_hand == 0: return False

		# self.active_players = sorted(players, key = lambda x : self.players[x].seat)
		self.turn = -1
		self.in_progress = True
		self.players_done = False
		self.dealer_bust = False
		self.hand_done = False


		for player_id in self.seats:
			if player_id and self.players[player_id].in_hand:
				for i in range(2):
					card = self.deck.draw()
					self.players[player_id].hand.append(card)

		for i in range(2):
			card = self.deck.draw()
			self.dealer_hand.append(card)

		# the dealer peeks: with blackjack (ace or ten showing) the hand is over before anyone acts
		if self.is_blackjack(self.dealer_hand):
			self.turn = self.max_players - 1

		self.next_turn()

		return True

	def share_dealer_hand(self, hide=0):
		cards = []
		for i in range(len(self.dealer_hand)):
			if i >= hide:
				cards.append(self.dealer_hand[i].information)
			else:
				cards.append(["hidden","hidden"])

		return cards

	def end_hand(self):
		if not self.hand_done: return False
		for player_id in self.seats:
			if player_id and self.players[player_id].in_hand:
				self.players[player_id].end_of_hand()

		self.turn = None
		self.in_progress = False
		self.players_done = None
		self.dealer_hand = []

		if self.deck.last_hand:
			self.deck.reset()

		for i, p_index in enumerate(self.seats):
			if p_index:
				player = self.players[p_index]
				print("SEAT %d) money = %d"%(i,player.money))

		return True

	def smart_sum(self, hand):
		possible = set([0])
		for card in hand:
			update_possible = set()
			for partial_sum in possible:
				for value in card.values:
					update_possible.add(partial_sum+value)
			possible = update_possible

		final_possible = set()
		if len(possible) == 1:
			final_possible = possible
		else:
			if 21 in possible:
				final_possible.add(21)
			elif min(possible) > 21:
				final_possible.add(min(possible))
			else:
				for value in possible:
					if value <= 21:
						final_possible.add(value)


		return sorted(list(final_possible))

	def is_blackjack(self, hand):
		return len(hand) == 2 and 21 in self.smart_sum(hand)

	def check_bust(self,hand):
		total = 0
		for card in hand:
			value = min(card.values)
			total += value
		return total > 21

	def locate_seat(self):
		mu = (len(self.open_seats) - 1) / 2
		index = int(gauss(mu,1))
		random_index = max(0, min(len(self.open_seats) - 1, index))
		seat = self.open_seats.pop(random_index)

		return seat



	def join_table(self, player_id, money_function, leave_funtion):
		if not self.has_room(): return False

		# seat = choice(self.open_seats)
		# self.open_seats.remove(seat)
		seat = self.locate_seat()

		self.seats[seat] = player_id

		self.players[player_id] = PlayerData(player_id, seat, money_function, leave_funtion)
		self.players_at_table += 1


		print("Player %s joined the table, there are %d players at the table"%(player_id, self.players_at_table))
		return True


	def leave_table(self, player_id):
		if self.players[player_id].in_hand: return False

		seat = self.players[player_id].seat

		self.seats[seat] = None

		self.open_seats.append(seat)

		self.players_at_table -= 1
		self.players[player_id].leave_updater()
		del self.players[player_id]

		print("Player %s left the table, there are %d players at the table"%(player_id, self.players_at_table))

		return True

	def hit(self, player_id, dealing=False):
		if not self.is_allowed(player_id): return False

		card = self.deck.draw()
		self.players[player_id].hand.append(card)

		is_bust = self.check_bust(self.players[player_id].hand)
		if is_bust: self.next_turn()

		hand_value = self.smart_sum(self.players[player_id].hand)
		if 21 in hand_value:
			self.next_turn()

		return True

	def double_down(self, player_id):
		if not self.is_allowed(player_id): return False

		player = self.players[player_id]
		bet = self.players[player_id].bet[0]
		if len(player.hand) != 2: return False # already hit
		if player.money < bet: return False # not enought money

		player.payout(-1 * bet) # remove funds
		# player.bet *= 2 # double bet

		player.bet.append(player.bet[0]) # double bet


		# draw card
		card = self.deck.draw()
		player.hand.append(card)

		player.doubled_down = True


		self.next_turn()

		return True


	def stand(self, player_id):
		if not self.is_allowed(player_id): return False

		self.next_turn()

		return True

	def bet(self, player_id, amount):
		if self.players[player_id].in_hand: return False   # the stake is fixed once the cards are out
		if amount != 0:
			if self.players[player_id].money < amount or amount < self.min_bet: return False
		else:
			self.players[player_id].ready = False

		self.players[player_id].bet = [amount]

		
		return True

	def toggle_ready(self,player_id):
		ready = self.players[player_id].ready

		if self.in_progress: return False
		if not ready and not self.players[player_id].has_a_bet(): return False # cannot ready if no bet

		self.players[player_id].ready = not ready
		self.maybe_start()
		return True

	def maybe_start(self):
		"""Start a hand if enough of the players who can bet are ready."""
		if self.in_progress: return

		count_ready = 0
		count_active = 0
		for player_id in self.seats:
			if player_id and not self.players[player_id].away:
				player_obj = self.players[player_id]
				if player_obj.ready: count_ready += 1
				if player_obj.money >= self.min_bet: count_active += 1

		if count_ready/(count_active+0.001) >= self.ready_threshold: # this is to get around div by zero
			self.start_hand()


	def is_allowed(self, player_id):
		return self.in_progress and self.players_done == False and self.seats[self.turn] == player_id

	def next_turn(self):
		self.turn = self.turn + 1

		while (self.turn < self.max_players):
			if self.seats[self.turn] != None and self.players[self.seats[self.turn]].in_hand:
				break
			self.turn += 1

		if self.turn >= self.max_players:
			self.players_done = True

			self.dealers_turn()

		else:
			hand = self.players[self.seats[self.turn]].hand
			hand_value = self.smart_sum(hand)
			if 21 in hand_value:
				self.next_turn()

	def dealers_turn(self):
		while max(self.smart_sum(self.dealer_hand)) <= 16:
			card = self.deck.draw()
			self.dealer_hand.append(card)

		dealer_hand_value = max(self.smart_sum(self.dealer_hand))
		self.dealer_bust = self.check_bust(self.dealer_hand)
		dealer_blackjack = self.is_blackjack(self.dealer_hand)

		# determine payouts

		for player_id in self.seats:
			if player_id and self.players[player_id].in_hand:
				player = self.players[player_id]

				hand_value = max(self.smart_sum(player.hand))

				multiplier = 1

				# at this moment player.bet is the inital bet regarless of double down

				# if player doubled down then and len(player.bet) = 2
				# because we add the extra token as the earnings 

				final_pot = sum(player.bet)

				# the final pot will equal whatever the player has taken out of their wallet

				got_blackjack = self.is_blackjack(player.hand)

				if got_blackjack or dealer_blackjack:
					# blackjack beats everything but another blackjack, including a 21 made of more cards
					if got_blackjack and dealer_blackjack: multiplier = 1
					elif got_blackjack: multiplier = 2.5
					else: multiplier = 0

				elif hand_value > 21: # player bust 
					multiplier = 0

				elif hand_value == dealer_hand_value: # matches
					multiplier = 1

				elif self.dealer_bust or hand_value > dealer_hand_value: # player wins or dealer busts
					multiplier = 2

				elif hand_value < dealer_hand_value: # player loses
					multiplier = 0


				earnings = int(final_pot * multiplier) - final_pot

				if earnings > 0:
					player.earnings = player.bet.copy()
					if got_blackjack: player.earnings.append(int(0.5*player.bet[0])) #adjust
				elif earnings < 0:
					player.bet = [0,0]

					

				player.payout(int(final_pot * multiplier))

				

		self.hand_done = True


if __name__ == '__main__':
	def money_updater(money):
		print("player %s made $%d"%(id,money))
		return 100

	def leave_updater():
		print("player %s is leaving"%(id))

	table = BlackJackTable(15, 6)

	table.join_table('ben', money_updater, leave_updater)
	table.join_table('ryan', money_updater, leave_updater)

	print(table.bet('ben', 50))

