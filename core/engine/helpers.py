from .enums import GroupType, Category, SplitType
from .schemas import Group, GroupMember, Expense, ExpenseSplit, Settlement, LedgerEntry, Balance
from dataclasses import field
from abc import ABC, abstractmethod
from datetime import datetime
from typing import TYPE_CHECKING
import uuid

if TYPE_CHECKING:
	from orchestrator import SplitwiseService

class SplitStrategy(ABC):
	@abstractmethod
	def splitamount(self, expense_amount: float, split_details: dict[str,int]) -> list[ExpenseSplit]:
		pass

class EqualSplit(SplitStrategy):
	def splitamount(self, expense_amount: float, split_details: dict[str,int]) -> list[ExpenseSplit]:
		amount_in_paisa = int(expense_amount*100)
		len_of_ppl = len(split_details)
		calculated_shares = {}

		# Check whether the share are split without any leftover shares
		if amount_in_paisa%len_of_ppl == 0.0:
			share = expense_amount/len_of_ppl
			for user_id in split_details:
				calculated_shares[user_id] = share

		# Leftover shares are also split equally by handling Missing Penny Problem
		else:
			base_share = amount_in_paisa//len_of_ppl
			leftover_share = amount_in_paisa%len_of_ppl

			shares_in_paise = [base_share]*len_of_ppl
			for i in range(leftover_share):
				shares_in_paise[i] +=1
			shares_in_rupees = [share/100 for share in shares_in_paise]

			calculated_shares = dict(zip(split_details.keys(), shares_in_rupees))

		return calculated_shares

class ExactSplit(SplitStrategy):
	def splitamount(self, expense_amount: float, split_details: dict[str, int]) -> list[ExpenseSplit]:
		calculated_shares = {}
		return {uid: share for uid, share in split_details.items() if share > 0}

class PercentSplit(SplitStrategy):
	def splitamount(self, expense_amount: float, split_details: dict[str, int]) -> list[ExpenseSplit]:
		calculated_shares = {}
		return {uid: round(float(expense_amount*percent/100),2) for uid, percent in split_details.items() if percent > 0}

class User:
	def __init__(self, name: str, email: str, service: SplitwiseService):
		self.name = name
		self.email = email
		self.user_id = str(uuid.uuid4())
		self.created_at = datetime.now()
		self.service = service
		self.split_strategies = {
			SplitType.EQUAL: EqualSplit(),
			SplitType.EXACT: ExactSplit(),
			SplitType.PERCENT: PercentSplit()
		}

	def create_group(self, name: str) -> Group:
		group = Group(name)
		self.service.groups[group.group_id] = group
		self.service.add_group_member(group_id = group.group_id, user_id = self.user_id)
		return group

	def add_member_to_group(self, group_id: str, user_id: str) -> GroupMember:
		return self.service.add_group_member(group_id = group_id, user_id = user_id)

	def add_expense(self, description: str, amount: float, splittype: SplitType, 
					split_details: dict[str, int],category: Category, group_id: str | None = None) -> Expense:
		# Validations for expense
		self._validation_for_expense(amount = amount, split_details = split_details, group_id = group_id)

		# Calculating the shares based on the split type
		strategy = self.split_strategies[splittype]
		if not strategy:
			raise ValueError("Invalid Split Type")
		calculated_shares = strategy.splitamount(amount, split_details)

		#Checking the total sum from the shares equal to expense amount
		if sum(calculated_shares.values()) != amount:
			raise ValueError("Total value of the share doesn't add upto expense amount")

		# Creating Expense record and adding it to Expenses
		expense = Expense(paid_by = self.user_id, category = category, 
			description = description, amount = amount, splittype = splittype, group_id = group_id)
		self.service.expenses[expense.expense_id] = expense

		# Creating ExpenseSplit records and adding it to ExpenseSplits
		splits = [ExpenseSplit(expense_id = expense.expense_id, user_id = uid, amount_owed = share)
				for uid, share in calculated_shares.items()]
		for split in splits:
			self.service.expensesplits[split.split_id] = split

		# Appending to the Ledger and updating the balance
		self.write_ledger_and_balance(expense = expense, splits = splits, sign = +1)
		return expense

	def update_expense(self, expense_id: str, new_amount: float | None = None, new_splittype: SplitType | None = None,
					 	new_split_details: dict[str, int] | None = None, new_description: str | None = None) -> Expense:
		# Get expense record by expenseid
		expense = self.service.expenses[expense_id]
		# Check if the expense is alreaady deleted or not
		if expense.deleted_at is not None:
			raise ValueError(f"This Expense :{expense_id} is already deleted and can't update")
		# Check if only the Payer gets to update his expense
		if expense.paid_by != self.user_id:
			raise ValueError(f"User :{self.user_id} can't update someone else's expense")
		money_changed = new_amount is not None or new_split_details is not None or new_splittype is not None

		if money_changed:

			# Get Expense Split records from the expense_id and 
			old_splits = self._splits_for_expense(expense_id)

			splittype = new_splittype if new_splittype is not None else expense.splittype
			amount = new_amount if new_amount is not None else expense.amount
			if splittype == SplitType.EQUAL:
				split_details = (new_split_details if new_split_details is not None 
						else {split.user_id:0 for split in old_splits}
					)
			else:
				split_details = (new_split_details if new_split_details is not None 
						else {split.user_id:split.amount_owed for split in old_splits}
					)
			# Validations for expense
			self._validation_for_expense(amount = amount, split_details = split_details, group_id = expense.group_id)

			# Get the splits for new participants or amount & Calculating the shares based on the split type
			strategy = self.split_strategies[splittype]
			if not strategy:
				raise ValueError("Invalid Split Type")
			calculated_shares = strategy.splitamount(amount, split_details)
			print(calculated_shares)
			#Checking the total sum from the shares equal to expense amount
			if sum(calculated_shares.values()) != amount:
				raise ValueError("Total value of the share doesn't add upto expense amount")

			# Reverse the old splits
			self.write_ledger_and_balance(expense = expense,splits = old_splits, sign = -1)
			# Deleting the Old Expense Split records and compute new values
			for split in old_splits:
				del self.service.expensesplits[split.split_id]

			# Updating the amount and splittype of the expense record
			expense.amount = amount
			expense.splittype = splittype

			# Creating New ExpenseSplit records and adding it to Expensesplits
			new_splits = [ExpenseSplit(expense_id = expense.expense_id, user_id = uid, amount_owed = share)
				for uid, share in calculated_shares.items()]
			for split in new_splits:
				self.service.expensesplits[split.split_id] = split

			# Appending to the Ledger and updating the balance
			self.write_ledger_and_balance(expense = expense, splits = new_splits, sign = +1)

		if new_description is not None:
			expense.description = new_description

		if money_changed or new_description is not None:
			expense.version +=1

		return expense

	def delete_expense(self, expense_id: str) -> None:
		expense = self.service.expenses[expense_id]
		# Fetching the split records for the expense and deleting them
		splits = self._splits_for_expense(expense_id = expense_id)
		for split in splits:
			del self.service.expensesplits[split.split_id]

		#Reverse the splits
		self.write_ledger_and_balance(expense = expense, splits = splits, sign = -1)

		# Updating the version and assigning value to deleted_at
		expense.deleted_at = datetime.now()
		expense.version += 1

	def settlement(self, paid_to: str, amount: float, group_id: str | None = None) -> Settlement:
		paid_by = self.user_id
		# Check whether the amount to be settled is +ve number
		if amount <= 0:
			raise ValueError("Amount needs to be in positive number")
		amount_owed = self.service.get_balance(user_a = paid_to, user_b = paid_by, group_id = group_id)
		# Check whether amount_owed is either 0 or less than 0
		if amount_owed <= 0:
			raise ValueError(f"{paid_by} does not owe {paid_to} anything. Current balance :{amount_owed}")
		# Check whether the user trying to settle amount more than he owe
		if amount > amount_owed + 1e-6:
			raise ValueError(f"Trying to settle amount larger than the amount owed: Current balance: {amount_owed}")

		# Create Settlement records and add it to settlements data
		settlement = Settlement(paid_by = self.user_id, paid_to = paid_to, amount = amount, group_id = group_id)
		self.service.settlements[settlement.settlement_id] = settlement

		# Append Ledger records for settlement and update Balance
		self.add_ledger_entry(source_type = "SETTLEMENT", source_id = settlement.settlement_id, user_a = self.user_id,
			user_b = paid_to, amount = amount, group_id = group_id)
		return settlement

	'''# Showing balances by reading Ledger
	def show_balances(self, group_id: str | None = None) -> dict[str, float]:
		total:dict[str, float] = {}
		for entry in self.service.ledger:
			if group_id is not None and entry.group_id != group_id:
				continue
			if entry.user_id == self.user_id:
				total[entry.counterpart_id] = total.get(entry.counterpart_id, 0) + entry.amount

		return {uid:round(amt,2) for uid,amt in total.items() if abs(amt) > 1e-9}'''

	 # Showing balances by reading self.service.balances dict() along with user_to_balance_keys
	def show_balances(self, group_id: str | None = None) -> dict[str, float]:
		total: dict[str, float] = {}

		my_keys = self.service.users_to_balance_keys.get(self.user_id, set())

		for (a,b,key_group_id) in my_keys:
			amount = self.service.balances[(a,b,key_group_id)]
			if group_id is not None and key_group_id != group_id:
				continue
			counterpart = b if a == self.user_id else a 
			sign = 1 if a == self.user_id else -1
			total[counterpart] = total.get(counterpart,0) + sign*amount

		return {uid:amt for uid,amt in total.items() if abs(amt) > 1e-9}

	def show_net_balance(self, group_id: str | None = None) -> float:
		return sum(self.show_balances(group_id).values())

	def write_ledger_and_balance(self, expense: Expense, splits: list[ExpenseSplit], sign: int):
		payer = expense.paid_by
		for split in splits:
			if split.user_id == payer:
				continue
			else:
				self.add_ledger_entry(source_type = "EXPENSE", source_id = expense.expense_id, 
					user_a = payer, user_b = split.user_id, amount = sign*split.amount_owed, group_id = expense.group_id)

	def add_ledger_entry(self, source_type: str, source_id: str, user_a: str, user_b: str, amount: float, group_id: str):
		# Append Ledger in Both Directions/ Double Ledger Entry
		self.service.ledger.append(
			LedgerEntry(source_type = source_type, source_id = source_id, user_id = user_a, counterpart_id = user_b, 
				amount = amount, group_id = group_id)
			)
		self.service.ledger.append(
			LedgerEntry(source_type = source_type, source_id = source_id, user_id = user_b, counterpart_id = user_a,
				amount = -amount, group_id = group_id)
			)
		self.service.update_balance(user_a, user_b, group_id, amount)

	def _splits_for_expense(self, expense_id: str):
		return [split for split in self.service.expensesplits.values() if split.expense_id == expense_id]

	def _validation_for_expense(self, amount, split_details: dict[str, int], group_id: str | None=None):
		# Check whether the amount is less than 0
		if amount <= 0:
			raise ValueError("Amount should be greater than 0")

		# Check whether the participants are already in Users data or not
		for user_id in split_details:
			if user_id not in self.service.users.keys():
				raise ValueError(f"One of the User {user_id} is not present in the Users data")

		# Check whether all the participants of the expense are of same group if there is a group
		if group_id is not None:
			for uid in split_details:
				if not self.service.is_user_in_group(group_id = group_id, user_id = uid):
					raise ValueError(f"User :{uid} not in this Group :{group_id}")



