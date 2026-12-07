from .enums import GroupType, Category, SplitType
from .schemas import Group, GroupMember, Expense, ExpenseSplit, Settlement, LedgerEntry, Balance
from .helpers import User
import heapq

class SplitwiseService:
	def __init__(self):
		self.users: dict[str, User] = {}
		self.groups: dict[str, Group] = {}
		self.group_members: dict[str, GroupMember] = {}
		self.user_to_membership: dict[str, set[str]] = {}
		self.group_to_membership: dict[str, set[str]] = {}

		self.expenses: dict[str, Expense] = {}
		self.expensesplits: dict[str, ExpenseSplit] = {}
		self.settlements: dict[str, Settlement] = {}
		self.ledger: list[LedgerEntry] = []
		self.balances: dict[tuple[str,str,str|None], float] = {}
		self.users_to_balance_keys: dict[str, set(tuple([str, str, str | None]))] = {}

	def create_user(self, name: str, email: str):
		user = User(name, email,  self)
		self.users[user.user_id] = user
		return user

	def add_group_member(self, group_id: str, user_id: str) -> GroupMember:
		# Check whether the group already exists
		if group_id not in self.groups:
			raise ValueError(f"There is no such Group: {group_id} exists")
		# Check if user already exists in the group
		if any(user.user_id == user_id for user in self.get_users_in_group(group_id)):
			raise ValueError(f"User: {user_id} already exists in the Group: {group_id}")
		gm = GroupMember(group_id = group_id, user_id = user_id)
		self.group_members[gm.membership_id] = gm
		self.user_to_membership.setdefault(user_id, set()).add(gm.membership_id)
		self.group_to_membership.setdefault(group_id, set()).add(gm.membership_id)
		return gm

	def get_users_in_group(self, group_id: str) -> list[User]:
		membership_ids = self.group_to_membership.get(group_id, set())

		return [
			self.users[self.group_members[membership_id].user_id] 
			for membership_id in membership_ids
		]

	def get_group_of_user(self, user_id: str) -> list[Group]:
		membership_ids = self.user_to_membership.get(user_id, set())

		return [
			self.groups[self.group_members[membership_id].group_id] 
			for membership_id in membership_ids 
		]

	def is_user_in_group(self, group_id: str, user_id: str) -> bool:
		membership_ids = self.user_to_membership.get(user_id, set())

		return any(
			self.group_members[membership_id].group_id == group_id 
			for membership_id in membership_ids
		)


	def get_membership(self, user_id: str, group_id:str) -> GroupMember|None:
		membership_ids = self.user_to_membership.get(user_id, set())

		for membership_id in membership_ids:
			gm = self.group_members[membership_id]
			if gm.group_id == group_id:
				return gm
		return None

	def update_balance(self, user_a: str, user_b: str,group_id: str | None, amount: float):
		a, b, sign = (user_a, user_b, +1) if user_a < user_b else (user_b, user_a, -1)
		key = (a, b, group_id)
		self.balances[key] = self.balances.get(key, 0) + sign*amount

		self.users_to_balance_keys.setdefault(a, set()).add(key)
		self.users_to_balance_keys.setdefault(b, set()).add(key)

	'''# Showing net balances by reading Ledger
	def get_net_balances(self, group_id: str | None = None) -> dict[str, float]:
		net: dict[str, float] = {}
		for entry in self.ledger:
			if group_id is not None and entry.group_id != group_id:
				continue
			net[entry.user_id] = net.get(entry.user_id, 0) + entry.amount

		return {uid:round(amt,2) for uid,amt in net.items() if abs(amt) > 1e-9 }'''

	 # Showing net balances by reading Balances dict
	def get_net_balances(self, group_id: str | None = None) -> dict[str, float]:
		net: dict[str, float] = {}

		for (a, b, key_group_id), amount in self.balances.items():
			if group_id is not None and key_group_id != group_id:
				continue
			if amount == 0:
				continue
			net[a] = net.get(a,0) + amount
			net[b] = net.get(b,0) - amount

		return {uid:amt for uid,amt in net.items() if abs(amt) > 1e-9} 

	def show_simplified_debts(self, group_id: str | None=None) -> list[tuple[str, str, float]]:
		transactions: list[tuple[str, str, float]] = []
		net = self.get_net_balances(group_id)
		creditors: list[tuple[float, str]] = []
		debtors: list[tuple[float, str]] = []

		for uid, amt in net.items():
			if amt > 0:
				heapq.heappush(creditors, (-amt, uid))
			if amt < 0:
				heapq.heappush(debtors, (amt, uid))

		while creditors and debtors:
			credit_amt, creditor_id = heapq.heappop(creditors)
			debt_amt, debtor_id = heapq.heappop(debtors)
			credit_amt, debt_amt = -credit_amt, -debt_amt

			settle_amount = round(min(credit_amt, debt_amt), 2)
			transactions.append([debtor_id, creditor_id, settle_amount])

			remaining_credit = credit_amt - settle_amount
			remaining_debit = debt_amt - settle_amount

			if remaining_credit > 1e-9:
				heapq.heappush(creditors, (-remaining_credit, creditor_id))
			if remaining_debit > 1e-9:
				heapq.heappush(debtors, (-remaining_debit, debtor_id))

		return transactions

	def get_balance(self, user_a: str, user_b: str, group_id: str | None=None) -> float:
		a,b,sign = (user_a, user_b, 1) if user_a < user_b else (user_b, user_a, -1)

		return (sign * self.balances.get((a,b,group_id),0))


