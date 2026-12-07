from .enums import GroupType, Category, SplitType
from dataclasses import dataclass, field
from datetime import datetime
import uuid

@dataclass
class Group:
	group_name:str 
	group_type: GroupType | None = None
	group_id: str = field(default_factory = lambda: str(uuid.uuid4()))
	created_at: datetime = field(default_factory = datetime.now)

@dataclass
class GroupMember:
	user_id: str 
	group_id: str 
	membership_id: str = field(default_factory = lambda: str(uuid.uuid4()))

@dataclass
class Expense:
	description: str
	paid_by: str
	amount: float
	category: Category
	splittype: SplitType
	group_id: str | None = None
	expense_id: str = field(default_factory = lambda: str(uuid.uuid4()))
	created_at: datetime = field(default_factory = datetime.now)
	version: int = 0
	deleted_at: datetime | None = None

@dataclass
class ExpenseSplit:
	expense_id: str 
	user_id: str
	amount_owed: float
	split_id: str = field(default_factory = lambda: str(uuid.uuid4()))

@dataclass
class Settlement:
	paid_by: str
	paid_to: str
	amount: float
	group_id: str | None = None
	settlement_id: str = field(default_factory = lambda: str(uuid.uuid4()))

@dataclass
class LedgerEntry:
	source_type: str
	source_id: str
	user_id: str 
	counterpart_id: str
	amount: float
	group_id: str | None = None	
	entry_id: str = field(default_factory = lambda: str(uuid.uuid4()))

@dataclass
class Balance:
	owed_by: str
	owed_to: str
	group_id: str 
	amount: float