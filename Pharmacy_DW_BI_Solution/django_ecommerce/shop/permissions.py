from functools import wraps
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render


def get_user_role(user) -> str:
    if not user or not user.is_authenticated:
        return 'ANONYMOUS'
    if user.is_superuser:
        return 'ADMIN'
    profile = getattr(user, 'profile', None)
    if profile:
        return profile.role
    if user.is_staff:
        return 'MANAGER'
    return 'CLIENT'


def is_manager_or_admin(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    profile = getattr(user, 'profile', None)
    return bool(profile and profile.role in ('ADMIN', 'MANAGER'))


def manager_required(view_func):
    """Restrict view to authenticated Manager / Admin users (HTTP 403 for Clients)."""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if is_manager_or_admin(request.user):
            return view_func(request, *args, **kwargs)
        if request.path.startswith('/finance/api/') or 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse(
                {'error': 'Accès refusé. Rôle Manager ou Administrateur requis.'},
                status=403,
            )
        return render(
            request,
            '403_role.html',
            {'role_label': get_user_role(request.user)},
            status=403,
        )

    return _wrapped
