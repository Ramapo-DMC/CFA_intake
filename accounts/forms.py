from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.validators import UnicodeUsernameValidator

from .roles import ROLE_CHOICES, ROLE_STAFF, role_of

User = get_user_model()


def _style(form):
    for field in form.fields.values():
        if not isinstance(field.widget, forms.RadioSelect):
            field.widget.attrs.setdefault("class", "form-control")


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(label="Email address")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class StaffForm(forms.ModelForm):
    """
    Add or edit a staff member or admin.

    Login works with either username or email, so neither may collide with any
    other account's username *or* email.
    """

    role = forms.ChoiceField(choices=ROLE_CHOICES, widget=forms.RadioSelect, initial=ROLE_STAFF)
    username = forms.CharField(
        required=False,
        max_length=150,
        validators=[UnicodeUsernameValidator()],
        help_text="Optional. Leave blank to use their email address.",
    )
    password1 = forms.CharField(label="Password", required=False, strip=False, widget=forms.PasswordInput)
    password2 = forms.CharField(label="Password again", required=False, strip=False, widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "username"]
        labels = {"email": "Email address"}

    def __init__(self, *args, editing_self=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.creating = self.instance.pk is None
        self.editing_self = editing_self
        self.fields["first_name"].required = True
        self.fields["email"].help_text = (
            "We'll email them a link to set their own password."
            if self.creating else
            "They can log in with this address and use it to reset a forgotten password."
        )
        if self.creating:
            self.fields["password1"].help_text = (
                "Only if they have no email address. Setting a password here means no invite is sent."
            )
        else:
            del self.fields["password1"]
            del self.fields["password2"]
            self.fields["username"].required = True
            self.fields["username"].help_text = "They can log in with this or their email address."
            self.initial["role"] = role_of(self.instance)
        if editing_self:
            # Admins can't demote themselves (and so lock themselves out).
            del self.fields["role"]
        self.fields["email"].widget.attrs["autocomplete"] = "off"
        for name in ("password1", "password2"):
            if name in self.fields:
                self.fields[name].widget.attrs["autocomplete"] = "new-password"
        _style(self)

    def _others(self):
        qs = User.objects.all()
        return qs.exclude(pk=self.instance.pk) if self.instance.pk else qs

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email:
            others = self._others()
            if others.filter(email__iexact=email).exists() or others.filter(username__iexact=email).exists():
                raise forms.ValidationError("Another account already uses this email address.")
        return email

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if username:
            others = self._others()
            if others.filter(username__iexact=username).exists() or others.filter(email__iexact=username).exists():
                raise forms.ValidationError("Another account already uses this username.")
        return username

    def clean(self):
        cleaned = super().clean()
        email = cleaned.get("email")
        username = cleaned.get("username")
        if "email" in self.errors or "username" in self.errors:
            return cleaned

        if self.creating:
            if not email and not username:
                raise forms.ValidationError("Give an email address, a username, or both.")
            if not username:
                # Blank username: use the email. Check it the same way.
                others = self._others()
                if others.filter(username__iexact=email).exists():
                    self.add_error("email", "Another account already uses this email address.")
                cleaned["username"] = email

            p1, p2 = cleaned.get("password1"), cleaned.get("password2")
            if not email and not p1:
                self.add_error("password1", "Without an email address we can't send an invite, so set a password for them.")
            if p1 or p2:
                if p1 != p2:
                    self.add_error("password2", "The two passwords don't match.")
                else:
                    self.instance.username = cleaned.get("username") or ""
                    self.instance.email = email or ""
                    self.instance.first_name = cleaned.get("first_name") or ""
                    self.instance.last_name = cleaned.get("last_name") or ""
                    try:
                        password_validation.validate_password(p1, self.instance)
                    except forms.ValidationError as e:
                        self.add_error("password1", e)
        else:
            old = User.objects.get(pk=self.instance.pk)
            # Usernames made from an email follow the email when it changes.
            if (email and old.email and username == old.username
                    and old.username.lower() == old.email.lower() and email != old.email.lower()):
                others = self._others()
                if not (others.filter(username__iexact=email).exists()):
                    cleaned["username"] = email
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["username"]
        if self.creating:
            password = self.cleaned_data.get("password1")
            if password:
                user.set_password(password)
            else:
                user.set_unusable_password()
        if commit:
            user.save()
        return user


class SetPasswordForm(forms.Form):
    password1 = forms.CharField(label="New password", strip=False, widget=forms.PasswordInput)
    password2 = forms.CharField(label="New password again", strip=False, widget=forms.PasswordInput)

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["password1"].help_text = password_validation.password_validators_help_text_html()
        for field in self.fields.values():
            field.widget.attrs["autocomplete"] = "new-password"
        _style(self)

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2:
            if p1 != p2:
                self.add_error("password2", "The two passwords don't match.")
            else:
                try:
                    password_validation.validate_password(p1, self.user)
                except forms.ValidationError as e:
                    self.add_error("password1", e)
        return cleaned

    def save(self):
        self.user.set_password(self.cleaned_data["password1"])
        self.user.save(update_fields=["password"])
        return self.user


class SiteForm(forms.Form):
    name = forms.CharField(label="Site name", max_length=120)

    def __init__(self, *args, site=None, **kwargs):
        self.site = site
        super().__init__(*args, **kwargs)
        _style(self)

    def clean_name(self):
        from donations.models import Site

        name = " ".join(self.cleaned_data["name"].split())
        others = Site.objects.all()
        if self.site is not None:
            others = others.exclude(pk=self.site.pk)
        if others.filter(name__iexact=name).exists():
            raise forms.ValidationError("There's already a site with that name.")
        return name
