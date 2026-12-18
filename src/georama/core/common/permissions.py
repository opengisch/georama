from guardian.compat import get_user_model
from guardian.shortcuts import (
    get_objects_for_user as guardian_get_objects_for_user,  # noqa: TID251
)

from georama.core.models.organisation import Organisation


def get_objects_for_user(user, perms, klass, organisation: Organisation | None, **kwargs):
    """Guardian's `get_objects_for_user`, restricted to the active members of the organisation.

    Object permissions only count for superusers and users with an active membership of the
    organisation. Everybody else is treated as guardian's anonymous user.
    """
    is_active_member = (
        user.is_authenticated
        and user.memberships.filter(organisation=organisation, is_active=True).exists()
    )
    if not (user.is_superuser or is_active_member):
        user = get_user_model().get_anonymous()
    return guardian_get_objects_for_user(user, perms, klass, **kwargs)
