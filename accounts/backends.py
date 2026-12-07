from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class UsernameOrEmailBackend(ModelBackend):
    """
    Log in with either a username or an email address.

    The username is tried first, so an account whose username happens to be
    someone's email still works. Email matching ignores case; emails are unique
    (see the accounts migration), so at most one account can match.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        identifier = username.strip()
        User = get_user_model()
        user = User.objects.filter(username=identifier).first()
        if user is None and "@" in identifier:
            user = User.objects.filter(email__iexact=identifier).first()
        if user is None:
            # Spend the same time hashing as a real check would.
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
