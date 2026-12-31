"""Rules and payout tests with a stacked deck.   python3 -m unittest test_rules"""
import contextlib, io, unittest

from BlackJack import BlackJackTable
from Cards import Card, SPADES, SUIT_DATA

VALUES = dict(SUIT_DATA)
BET = 100
START = 1000


class RulesTest(unittest.TestCase):
	def setUp(self):
		quiet = contextlib.redirect_stdout(io.StringIO())
		quiet.__enter__()
		self.addCleanup(quiet.__exit__, None, None, None)

	def deal(self, *hands, dealer, draws=()):
		"""Start a hand with these cards. Players act in the order given, dealer is (hidden card, face up card)."""
		self.table = BlackJackTable(15, 6)
		self.bank = {}
		for player_id, _ in enumerate(hands, 1):
			self.bank[player_id] = START
			def money(change, player_id=player_id):
				self.bank[player_id] += change
				return self.bank[player_id]
			self.table.join_table(player_id, money, lambda : None)
		# seats are picked at random, the cards go out in seat order
		seated = [player_id for player_id in self.table.seats if player_id]
		cards = [name for player_id in seated for name in hands[player_id - 1]] + list(dealer) + list(draws)
		self.table.deck.deck = [Card(name, SPADES, VALUES[name]) for name in cards] + self.table.deck.deck
		for player_id in seated: self.assertTrue(self.table.bet(player_id, BET))
		self.assertTrue(self.table.start_hand())
		return seated

	def test_blackjack_pays_three_to_two(self):
		self.deal(['A', 'K'], dealer=['10', '8'])
		self.assertEqual(self.bank[1], START + 150)

	def test_blackjack_against_dealer_blackjack_pushes(self):
		for dealer in (['A', 'Q'], ['Q', 'A']):
			self.deal(['A', 'K'], dealer=dealer)
			self.assertEqual(self.bank[1], START)

	def test_dealer_blackjack_ends_the_hand_before_anyone_acts(self):
		for dealer in (['A', 'K'], ['K', 'A']):     # ten showing, then ace showing
			self.deal(['7', '7'], dealer=dealer, draws=['7'])
			self.assertTrue(self.table.hand_done)
			self.assertFalse(self.table.hit(1))
			self.assertFalse(self.table.double_down(1))
			self.assertEqual(self.bank[1], START - BET)

	def test_blackjack_beats_a_dealer_21_of_three_cards(self):
		self.deal(['A', 'K'], dealer=['7', '7'], draws=['7'])
		self.assertEqual(self.bank[1], START + 150)

	def test_three_card_21_pushes_a_dealer_three_card_21(self):
		self.deal(['7', '7'], dealer=['7', '7'], draws=['7', '7'])
		self.assertTrue(self.table.hit(1))
		self.assertEqual(self.bank[1], START)

	def test_a_blackjack_only_skips_its_owner(self):
		# whichever seats they get, the turn goes to the player without blackjack
		for hands in ((['A', 'K'], ['10', '7']), (['10', '7'], ['A', 'K'])):
			self.deal(*hands, dealer=['10', '8'])
			other = 1 if hands[0] == ['10', '7'] else 2
			self.assertEqual(self.table.seats[self.table.turn], other)

	def test_double_down(self):
		for draw, result in (('10', START + 200), ('6', START - 200)):
			self.deal(['5', '6'], dealer=['10', '8'], draws=[draw])
			self.assertTrue(self.table.double_down(1))
			self.assertEqual(self.bank[1], result)

	def test_bust_loses_even_if_the_dealer_busts(self):
		self.deal(['10', '6'], dealer=['10', '6'], draws=['K', 'K'])
		self.table.hit(1)
		self.assertEqual(self.bank[1], START - BET)

	def test_player_with_exactly_the_minimum_counts_for_ready(self):
		table = BlackJackTable(15, 6)
		for player_id, money in ((1, 1000), (2, 15)):
			table.join_table(player_id, lambda change, money=money: money, lambda : None)
		table.bet(1, 100)
		table.toggle_ready(1)
		self.assertFalse(table.in_progress)    # one of two is not enough


if __name__ == '__main__':
	unittest.main()
