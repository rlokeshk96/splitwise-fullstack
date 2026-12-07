from decimal import Decimal
import heapq
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import AppUser, Group, GroupMember, Expense, ExpenseSplit, Balance, Settlement
from .engine.helpers import EqualSplit, ExactSplit, PercentSplit
from .engine.enums import SplitType

STRATEGIES = {
    SplitType.EQUAL.value: EqualSplit(),
    SplitType.EXACT.value: ExactSplit(),
    SplitType.PERCENT.value: PercentSplit(),
}

def _update_canonical_balance(user_a_id, user_b_id, group_id, delta_amount):
    """Maintains canonical (user_a < user_b) pairwise balances in PostgreSQL."""
    u_a, u_b = str(user_a_id), str(user_b_id)
    a, b, sign = (u_a, u_b, 1) if u_a < u_b else (u_b, u_a, -1)
    bal, _ = Balance.objects.get_or_create(user_a_id=a, user_b_id=b, group_id=group_id)
    bal.amount += Decimal(str(sign * delta_amount))
    bal.save()

@api_view(["GET", "POST"])
def users_view(request):
    if request.method == "GET":
        return Response(list(AppUser.objects.values("user_id", "name", "email")))
    user = AppUser.objects.create(name=request.data["name"].strip(), email=request.data["email"].strip())
    return Response({"user_id": user.user_id, "name": user.name, "email": user.email}, status=201)

@api_view(["GET", "POST"])
@transaction.atomic
def groups_view(request):
    if request.method == "GET":
        groups = Group.objects.all().order_by("-created_at")
        data = []
        for g in groups:
            members = list(GroupMember.objects.filter(group=g).values("user_id", "user__name"))
            data.append({"group_id": g.group_id, "group_name": g.group_name, "members": members})
        return Response(data)

    member_ids = request.data.get("member_ids", [])
    if not member_ids:
        return Response({"error": "Select at least one member for the group"}, status=400)

    group = Group.objects.create(group_name=request.data["group_name"].strip())
    for uid in member_ids:
        GroupMember.objects.get_or_create(group=group, user_id=uid)
    return Response({"group_id": group.group_id, "group_name": group.group_name}, status=201)

@api_view(["POST"])
def add_group_member_view(request, group_id):
    user_id = request.data["user_id"]
    if GroupMember.objects.filter(group_id=group_id, user_id=user_id).exists():
        return Response({"error": "User already in group"}, status=400)
    GroupMember.objects.create(group_id=group_id, user_id=user_id)
    return Response({"status": "Member added"}, status=201)

@api_view(["GET", "POST"])
@transaction.atomic
def expenses_view(request):
    if request.method == "GET":
        group_id = request.query_params.get("group_id")
        qs = Expense.objects.filter(deleted_at__isnull=True).order_by("-created_at")
        if group_id:
            qs = qs.filter(group_id=group_id)
        result = []
        for e in qs:
            splits = list(e.splits.values("user_id", "user__name", "amount_owed"))
            result.append({
                "expense_id": e.expense_id,
                "description": e.description,
                "amount": float(e.amount),
                "paid_by": e.paid_by_id,
                "paid_by_name": e.paid_by.name,
                "category": e.category,
                "splittype": e.splittype,
                "group_id": e.group_id,
                "version": e.version,
                "created_at": e.created_at,
                "splits": splits,
            })
        return Response(result)

    data = request.data
    amount = float(data["amount"])
    splittype = data["splittype"]
    split_details = data["split_details"]
    payer_id = str(data["paid_by"])
    group_id = data.get("group_id") or None

    if amount <= 0:
        return Response({"error": "Amount must be > 0"}, status=400)
    if not split_details:
        return Response({"error": "Select at least one participant to split with"}, status=400)

    if group_id:
        member_ids = set(str(u) for u in GroupMember.objects.filter(group_id=group_id).values_list("user_id", flat=True))
        if not set(split_details.keys()).issubset(member_ids) or payer_id not in member_ids:
            return Response({"error": "All participants must be members of the group"}, status=400)

    shares = STRATEGIES[splittype].splitamount(amount, split_details)
    if round(sum(shares.values()), 2) != round(amount, 2):
        return Response({"error": "Shares do not sum to expense amount"}, status=400)

    expense = Expense.objects.create(
        description=data["description"].strip(),
        paid_by_id=payer_id,
        amount=Decimal(str(amount)),
        category=data.get("category", "food"),
        splittype=splittype,
        group_id=group_id,
    )

    for uid, share in shares.items():
        ExpenseSplit.objects.create(expense=expense, user_id=uid, amount_owed=Decimal(str(share)))
        if str(uid) != payer_id:
            _update_canonical_balance(payer_id, uid, group_id, share)

    return Response({"expense_id": expense.expense_id}, status=201)

@api_view(["PUT", "DELETE"])
@transaction.atomic
def expense_detail_view(request, expense_id):
    expense = Expense.objects.get(expense_id=expense_id)
    if expense.deleted_at is not None:
        return Response({"error": "Cannot modify a deleted expense"}, status=400)

    # Guard: Enforce non-payer edit/delete protection from helpers.py
    actor_id = request.data.get("actor_id") or request.query_params.get("actor_id")
    if actor_id and str(expense.paid_by_id) != str(actor_id):
        return Response({"error": f"Only {expense.paid_by.name} (the payer) can modify this expense"}, status=403)

    if request.method == "DELETE":
        for split in expense.splits.all():
            if str(split.user_id) != str(expense.paid_by_id):
                _update_canonical_balance(expense.paid_by_id, split.user_id, expense.group_id, -float(split.amount_owed))
        expense.splits.all().delete()
        expense.deleted_at = timezone.now()
        expense.version += 1
        expense.save()
        return Response({"status": "Deleted and reversed"})

    # PUT: Atomic Update (reverse old splits -> validate & apply new splits -> increment version)
    data = request.data
    new_amount = float(data["amount"])
    new_splittype = data["splittype"]
    new_split_details = data["split_details"]
    payer_id = str(expense.paid_by_id)

    if new_amount <= 0 or not new_split_details:
        return Response({"error": "Invalid amount or participants"}, status=400)

    shares = STRATEGIES[new_splittype].splitamount(new_amount, new_split_details)
    if round(sum(shares.values()), 2) != round(new_amount, 2):
        return Response({"error": "Updated shares do not sum to expense amount"}, status=400)

    # 1. Reverse old ledger impact
    for old_split in expense.splits.all():
        if str(old_split.user_id) != payer_id:
            _update_canonical_balance(payer_id, old_split.user_id, expense.group_id, -float(old_split.amount_owed))
    expense.splits.all().delete()

    # 2. Apply updated fields & new splits
    expense.description = data.get("description", expense.description).strip()
    expense.amount = Decimal(str(new_amount))
    expense.category = data.get("category", expense.category)
    expense.splittype = new_splittype
    expense.version += 1
    expense.save()

    for uid, share in shares.items():
        ExpenseSplit.objects.create(expense=expense, user_id=uid, amount_owed=Decimal(str(share)))
        if str(uid) != payer_id:
            _update_canonical_balance(payer_id, uid, expense.group_id, share)

    return Response({"status": "Expense updated", "version": expense.version})

@api_view(["GET", "POST"])
@transaction.atomic
def settle_view(request):
    if request.method == "GET":
        group_id = request.query_params.get("group_id")
        qs = Settlement.objects.all().order_by("-created_at")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response([
            {
                "settlement_id": s.settlement_id,
                "paid_by": s.paid_by_id,
                "paid_by_name": s.paid_by.name,
                "paid_to": s.paid_to_id,
                "paid_to_name": s.paid_to.name,
                "amount": float(s.amount),
                "created_at": s.created_at,
            }
            for s in qs
        ])

    paid_by = str(request.data["paid_by"])
    paid_to = str(request.data["paid_to"])
    amount = float(request.data["amount"])
    group_id = request.data.get("group_id") or None

    if amount <= 0:
        return Response({"error": "Settlement must be positive"}, status=400)

    a, b, sign = (paid_to, paid_by, 1) if paid_to < paid_by else (paid_by, paid_to, -1)
    bal = Balance.objects.filter(user_a_id=a, user_b_id=b, group_id=group_id).first()
    owed = sign * float(bal.amount) if bal else 0.0

    if amount > owed + 1e-6:
        return Response({"error": f"Overpayment: only ₹{owed:.2f} is owed"}, status=400)

    Settlement.objects.create(
        paid_by_id=paid_by,
        paid_to_id=paid_to,
        amount=Decimal(str(amount)),
        group_id=group_id,
    )
    _update_canonical_balance(paid_by, paid_to, group_id, amount)
    return Response({"status": "Settled", "amount": amount}, status=201)

@api_view(["GET"])
def balances_and_simplify_view(request):
    group_id = request.query_params.get("group_id") or None
    qs = Balance.objects.all()
    if group_id:
        qs = qs.filter(group_id=group_id)

    net = {}
    for b in qs:
        amt = float(b.amount)
        if abs(amt) < 1e-9:
            continue
        net[str(b.user_a_id)] = net.get(str(b.user_a_id), 0) + amt
        net[str(b.user_b_id)] = net.get(str(b.user_b_id), 0) - amt

    creditors, debtors, transactions = [], [], []
    for uid, amt in net.items():
        if amt > 1e-9:
            heapq.heappush(creditors, (-amt, uid))
        elif amt < -1e-9:
            heapq.heappush(debtors, (amt, uid))

    while creditors and debtors:
        c_amt, c_id = heapq.heappop(creditors)
        d_amt, d_id = heapq.heappop(debtors)
        c_amt, d_amt = -c_amt, -d_amt
        settle_amt = round(min(c_amt, d_amt), 2)
        transactions.append({"from": d_id, "to": c_id, "amount": settle_amt})
        if c_amt - settle_amt > 1e-9:
            heapq.heappush(creditors, (-(c_amt - settle_amt), c_id))
        if d_amt - settle_amt > 1e-9:
            heapq.heappush(debtors, (-(d_amt - settle_amt), d_id))

    return Response({"net_balances": net, "simplified_debts": transactions})