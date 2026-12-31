"""Server tests over real sockets on localhost.   python3 -m unittest test_server"""
import asyncio, contextlib, io, json, unittest

from includes.StatusCodes import *
from Client import Player, ServerLink
from Server import BlackJackServer, STARTING_MONEY, MAX_LINE


class Peer:
	def __init__(self, reader, writer):
		self.reader, self.writer, self.view, self.reply = reader, writer, None, None

	async def read(self):
		line = await asyncio.wait_for(self.reader.readline(), 2)
		message = json.loads(line)
		if message['type'] == 'view': self.view = message['content']
		return message

	async def do(self, command, **fields):
		self.writer.write((json.dumps({'cmd': command, **fields}) + "\n").encode())
		while True:
			message = await self.read()
			if message['type'] == 'reply':
				self.reply = message
				return message['status']

	async def until(self, test):
		while not (self.view and test(self.view)):
			await self.read()

	def mine(self):
		return self.view['players'][self.view['index']]


class ServerTest(unittest.IsolatedAsyncioTestCase):
	async def asyncSetUp(self):
		self.quiet = contextlib.redirect_stdout(io.StringIO())
		self.quiet.__enter__()
		self.game = BlackJackServer(turn_timeout=0.3, hand_end_timeout=0.3, seat_hold=0.6)
		self.server = await asyncio.start_server(self.game.handle_client, '127.0.0.1', 0, limit=MAX_LINE)
		self.peers = []

	async def asyncTearDown(self):
		for peer in self.peers: peer.writer.close()
		self.server.close()
		await asyncio.sleep(0.05)
		if self.game.timer: self.game.timer.cancel()
		self.quiet.__exit__(None, None, None)

	async def connect(self, name=None):
		peer = Peer(*await asyncio.open_connection('127.0.0.1', self.server.sockets[0].getsockname()[1]))
		self.peers.append(peer)
		if name: self.assertEqual(await peer.do(JOIN, name=name), SUCCESS)
		return peer

	async def started(self, *names):
		"""Players who have all bet, with a hand running. No card is an ace or ten, so nobody has blackjack."""
		peers = [await self.connect(name) for name in names]
		deck = self.game.table.deck
		deck.deck.sort(key=lambda card: card.name not in ('2', '3'))
		for peer in peers: self.assertEqual(await peer.do(BET, amount=100), SUCCESS)
		self.assertEqual(await peers[0].do(START), SUCCESS)
		for peer in peers: await peer.until(lambda v: v['turn_index'] is not None)
		return peers

	def seated(self, view):
		return [p['name'] for p in view['players'] if p['name']]

	async def drop(self, peer):
		peer.writer.close()
		await asyncio.sleep(0.05)

	def token_of(self, name):
		return next(p.token for p in self.game.players.values() if p.name == name)

	def turn_order(self, peers):
		return sorted(peers, key=lambda p: p.view['index'])

	async def test_join_ignores_money_and_allows_spaces(self):
		peer = await self.connect()
		self.assertEqual(await peer.do(JOIN, name='Ben Hur', money=10**9), SUCCESS)
		await peer.until(lambda v: True)
		self.assertEqual((peer.mine()['name'], peer.mine()['money']), ('Ben Hur', STARTING_MONEY))

	async def test_bad_names_and_messages(self):
		await self.connect('a')
		other = await self.connect()
		self.assertEqual(await other.do(JOIN, name='a'), ILLEGAL)
		self.assertEqual(await other.do(JOIN, name='x' * 50), ILLEGAL)
		self.assertEqual(await other.do(HIT), ILLEGAL)
		other.writer.write(b'nonsense\n[1]\n')
		self.assertEqual((await other.read())['status'], ILLEGAL)
		self.assertEqual((await other.read())['status'], ILLEGAL)
		self.assertEqual(await other.do(JOIN, name='b'), SUCCESS)
		self.assertEqual(await other.do(BET, amount='lots'), INVALID)

	async def test_split_and_merged_messages(self):
		peer = await self.connect()
		peer.writer.write(b'{"cmd": "jo')
		await asyncio.sleep(0.05)
		peer.writer.write(b'in", "name": "a"}\n{"cmd": "bet", "amount": 100}\n')
		await peer.until(lambda v: v['players'][v['index']]['bet'] == [100])

	async def test_only_host_starts_and_host_moves_on(self):
		host, guest = await self.connect('host'), await self.connect('guest')
		self.assertEqual(await guest.do(START), INVALID)
		await self.drop(host)
		self.assertEqual(await guest.do(BET, amount=100), SUCCESS)
		self.assertEqual(await guest.do(START), SUCCESS)

	async def test_ready_reports_success(self):
		a, _ = await self.connect('a'), await self.connect('b')
		await a.do(BET, amount=100)
		self.assertEqual(await a.do(READY), SUCCESS)

	async def test_bet_cannot_change_during_a_hand(self):
		a, = await self.started('a')
		self.assertEqual(await a.do(BET, amount=0), INVALID)

	async def test_turn_timer_stands_then_hand_ends(self):
		a, = await self.started('a')
		await a.until(lambda v: v['turn_index'] == v['max_players'])
		await a.until(lambda v: v['turn_index'] is None)

	async def test_disconnect_on_their_turn(self):
		peers = await self.started('a', 'b')
		self.game.turn_timeout = 60
		first, second = self.turn_order(peers)
		first.writer.close()
		await second.until(lambda v: v['turn_index'] == v['index'])
		self.assertEqual(await second.do(STAND), SUCCESS)
		await second.until(lambda v: v['turn_index'] is None)     # the hand ends
		self.assertEqual(len(self.seated(second.view)), 2)         # the seat is still held
		await second.until(lambda v: len(self.seated(v)) == 1)     # until the hold runs out

	async def test_rejoin_with_token_keeps_seat_and_money(self):
		await self.connect('a')
		old = await self.connect('b')
		await old.until(lambda v: True)
		seat = old.view['index']
		self.assertEqual(await old.do(BET, amount=100), SUCCESS)
		await self.drop(old)
		new = await self.connect()
		self.assertEqual(await new.do(JOIN, name='b', token=self.token_of('b')), SUCCESS)
		self.assertTrue(new.reply['rejoined'])
		await new.until(lambda v: True)
		self.assertEqual((new.view['index'], new.mine()['money'], new.mine()['away']), (seat, STARTING_MONEY, False))
		self.assertEqual(new.mine()['bet'], [])      # dropped before the deal, so the bet was taken back

	async def test_token_takes_over_a_connection_not_yet_seen_as_dead(self):
		await self.connect('a')
		new = await self.connect()
		self.assertEqual(await new.do(JOIN, name='a', token=self.token_of('a')), SUCCESS)
		await asyncio.sleep(0.05)
		self.assertEqual(await new.do(BET, amount=100), SUCCESS)
		self.assertEqual([p.connected for p in self.game.players.values()], [True])

	async def test_unknown_token_joins_as_new(self):
		a = await self.connect()
		self.assertEqual(await a.do(JOIN, name='a', token='nope'), SUCCESS)
		self.assertFalse(a.reply['rejoined'])

	async def test_away_player_does_not_block_ready(self):
		a, b, c = [await self.connect(name) for name in 'abc']
		await a.do(BET, amount=100)
		await a.do(READY)
		self.assertFalse(self.game.table.in_progress)
		await self.drop(b)
		await self.drop(c)
		self.assertTrue(self.game.table.in_progress)

	async def test_silent_connection_is_dropped(self):
		self.game.idle_timeout = 0.2
		await self.connect('a')
		await asyncio.sleep(0.4)
		self.assertFalse(next(iter(self.game.players.values())).connected)

	async def test_client_reconnects_by_itself(self):
		port = self.server.sockets[0].getsockname()[1]
		player = await asyncio.to_thread(Player, 'a', '127.0.0.1', port)
		link = ServerLink(player)
		link.start()

		async def until(kind):
			while True:
				got, payload = await asyncio.to_thread(link.updates.get, True, 3)
				if got == kind: return payload

		next(iter(self.game.players.values())).writer.close()     # the line drops
		self.assertTrue(await until('rejoined'))
		await until('view')
		self.assertEqual(len(self.game.players), 1)
		player.close()

	async def test_disconnect_before_their_turn(self):
		peers = await self.started('a', 'b')
		first, second = self.turn_order(peers)
		second.writer.close()
		await asyncio.sleep(0.05)
		self.assertEqual(await first.do(STAND), SUCCESS)
		await first.until(lambda v: v['turn_index'] == v['max_players'])


if __name__ == '__main__':
	unittest.main()
