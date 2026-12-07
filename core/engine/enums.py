from enum import Enum

class GroupType(Enum):
	TRIP = "trip"
	HOME = "home"
	COUPLE = "couple"

class Category(Enum):
	FOOD = "food"
	DINING = "dining"
	TRAVEL = "travel"
	FUEL = "fuel"
	ENTERTAINMENT = "entertainment"
	LODGING = "lodging"

class SplitType(Enum):
	EQUAL = "equal"
	EXACT = "exact"
	PERCENT = "percent"