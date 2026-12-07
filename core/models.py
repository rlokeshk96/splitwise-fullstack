import uuid
from django.db import models

class AppUser(models.Model):
    user_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

class Group(models.Model):
    group_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group_name = models.CharField(max_length=100)
    group_type = models.CharField(max_length=20, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class GroupMember(models.Model):
    membership_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(AppUser, on_delete=models.CASCADE)

    class Meta:
        unique_together = ("group", "user")

class Expense(models.Model):
    expense_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    description = models.CharField(max_length=255)
    paid_by = models.ForeignKey(AppUser, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2) # Better than float for money!
    category = models.CharField(max_length=30)
    splittype = models.CharField(max_length=20)
    group = models.ForeignKey(Group, on_delete=models.CASCADE, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    version = models.IntegerField(default=0)
    deleted_at = models.DateTimeField(null=True, blank=True)

class ExpenseSplit(models.Model):
    split_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="splits")
    user = models.ForeignKey(AppUser, on_delete=models.CASCADE)
    amount_owed = models.DecimalField(max_digits=10, decimal_places=2)

class Balance(models.Model):
    user_a = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="balances_as_a")
    user_b = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="balances_as_b")
    group = models.ForeignKey(Group, on_delete=models.CASCADE, null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        unique_together = ("user_a", "user_b", "group")

class Settlement(models.Model):
    settlement_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    paid_by = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="settlements_paid")
    paid_to = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="settlements_received")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    group = models.ForeignKey(Group, on_delete=models.CASCADE, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)