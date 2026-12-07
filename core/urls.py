from django.urls import path
from . import views

urlpatterns = [
    path("users/", views.users_view),
    path("groups/", views.groups_view),
    path("groups/<uuid:group_id>/members/", views.add_group_member_view),
    path("expenses/", views.expenses_view),
    path("expenses/<uuid:expense_id>/", views.delete_expense_view),
    path("settle/", views.settle_view),
    path("balances/", views.balances_and_simplify_view),
]