import logging

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.http import require_POST

from .emails import send_account_email, send_invite, send_password_reset
from .forms import ForgotPasswordForm, SetPasswordForm, StaffForm
from .roles import ADMIN_GROUP, admin_required, managed_users, role_of, set_role

logger = logging.getLogger("donations.accounts")
User = get_user_model()

BACKEND = "accounts.backends.UsernameOrEmailBackend"


# ---------------------------------------------------------------------------
# Forgot password, activation and reset links (no login needed)
# ---------------------------------------------------------------------------

def forgot_password(request):
    if request.method == "POST":
        form = ForgotPasswordForm(request.POST)
        if form.is_valid():
            user = User.objects.filter(email__iexact=form.cleaned_data["email"], is_active=True).first()
            if user is not None:
                send_password_reset(request, user)
            # Same answer whether or not the address is on file.
            return render(request, "accounts/forgot_password_sent.html", {"email": form.cleaned_data["email"]})
    else:
        form = ForgotPasswordForm()
    return render(request, "accounts/forgot_password.html", {"form": form})


def _user_from_link(uidb64, token):
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)), is_active=True)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return None
    return user if default_token_generator.check_token(user, token) else None


def _set_password_from_link(request, uidb64, token, activating):
    user = _user_from_link(uidb64, token)
    if user is None:
        return render(request, "accounts/link_invalid.html", {"activating": activating}, status=400)
    if request.method == "POST":
        form = SetPasswordForm(user, request.POST)
        if form.is_valid():
            form.save()
            login(request, user, backend=BACKEND)
            messages.success(request, "Your account is ready. Welcome!" if activating else "Your password has been changed.")
            return redirect("home")
    else:
        form = SetPasswordForm(user)
    return render(request, "accounts/set_password.html", {
        "form": form, "activating": activating, "account": user,
    })


def activate(request, uidb64, token):
    return _set_password_from_link(request, uidb64, token, activating=True)


def password_reset_confirm(request, uidb64, token):
    return _set_password_from_link(request, uidb64, token, activating=False)


# ---------------------------------------------------------------------------
# Manage Staff (admins only; superusers are never shown)
# ---------------------------------------------------------------------------

def _managed(pk):
    return get_object_or_404(managed_users(), pk=pk)


@admin_required
def staff_list(request):
    people = managed_users().prefetch_related("groups").order_by("first_name", "last_name", "username")
    rows = [{
        "user": u,
        "is_admin": any(g.name == ADMIN_GROUP for g in u.groups.all()),
        "pending": not u.has_usable_password(),
    } for u in people]
    return render(request, "accounts/staff_list.html", {"rows": rows})


@admin_required
def staff_create(request):
    if request.method == "POST":
        form = StaffForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                set_role(user, form.cleaned_data["role"])
            name = user.get_full_name() or user.username
            if user.has_usable_password():
                messages.success(request, f"{name} was added. They can log in now with the password you set.")
            else:
                sent, note = send_invite(request, user, request.user)
                (messages.success if sent else messages.warning)(
                    request, f"{name} was added. " + (f"Invite: {note}" if sent else
                    note + " Use “Send invite” on their page to try again."))
            return redirect("staff-list")
    else:
        form = StaffForm()
    return render(request, "accounts/staff_form.html", {"form": form, "creating": True})


@admin_required
def staff_edit(request, pk):
    person = _managed(pk)
    editing_self = person.pk == request.user.pk
    old_email = person.email
    if request.method == "POST":
        form = StaffForm(request.POST, instance=person, editing_self=editing_self)
        if form.is_valid():
            with transaction.atomic():
                person = form.save()
                if not editing_self:
                    set_role(person, form.cleaned_data["role"])
            messages.success(request, f"Saved changes to {person.get_full_name() or person.username}.")
            if person.email and person.email != old_email and not person.has_usable_password():
                # Pending invite went to the old address; send it to the new one.
                sent, note = send_invite(request, person, request.user)
                (messages.info if sent else messages.warning)(request, f"New invite: {note}")
            return redirect("staff-edit", pk=person.pk)
    else:
        form = StaffForm(instance=person, editing_self=editing_self)
    return render(request, "accounts/staff_form.html", {
        "form": form,
        "creating": False,
        "person": person,
        "editing_self": editing_self,
        "pending": not person.has_usable_password(),
        "role": role_of(person),
    })


@admin_required
@require_POST
def staff_send_email(request, pk):
    person = _managed(pk)
    if not person.email:
        messages.error(request, "They have no email address. Add one, or set a password for them instead.")
    else:
        sent, note = send_account_email(request, person, request.user)
        (messages.success if sent else messages.warning)(request, note)
    return redirect("staff-edit", pk=person.pk)


@admin_required
def staff_set_password(request, pk):
    person = _managed(pk)
    if request.method == "POST":
        form = SetPasswordForm(person, request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, f"Password set for {person.get_full_name() or person.username}. Let them know what it is.")
            return redirect("staff-edit", pk=person.pk)
    else:
        form = SetPasswordForm(person)
    return render(request, "accounts/staff_set_password.html", {"form": form, "person": person})


@admin_required
@require_POST
def staff_delete(request, pk):
    person = _managed(pk)
    if person.pk == request.user.pk:
        messages.error(request, "You can't delete your own account. Ask another admin.")
        return redirect("staff-edit", pk=person.pk)
    name = person.get_full_name() or person.username
    person.delete()
    logger.info("User %s deleted account %r", request.user.username, name)
    messages.success(request, f"{name}'s account was deleted.")
    return redirect("staff-list")
