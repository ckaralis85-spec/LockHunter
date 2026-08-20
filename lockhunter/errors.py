"""The exception types more than one layer needs to catch by name.

Kept apart from the service that raises them so the phone server can catch a
profile failure without importing the profile service, and so that catching
the wrong class - the thing that makes an error message unhelpful - is a
single-file question.
"""


class ProfileApiError(RuntimeError):
    """A profile read through LPU's profile service failed with a message
    fit to show. Callers surface it; there is no fallback path."""

class ProfileKeyRejected(ProfileApiError):
    """LPU's profile service refused the token (HTTP 401/403, or the same
    status inside its JSON). v7.0.1: the token is Lock Hunter's own, so this
    means LPU revoked/rotated the app's access — nothing the member can type
    fixes it. Its own type so the silent startup refresh can say so ONCE per
    session instead of only in the status bar, which the catalog sync
    overwrites within seconds."""
