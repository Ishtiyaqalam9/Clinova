from functools import wraps
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.contrib import messages
from django.http import HttpResponseForbidden


def group_required(*group_names):
    """Require user to be authenticated and in one of the given groups (or superuser)."""
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if user.is_superuser or user.groups.filter(name__in=group_names).exists():
                return view_func(request, *args, **kwargs)
            messages.error(request, 'You do not have permission to access this page.')
            return redirect('dashboard')
        return _wrapped
    return decorator


def doctor_required(view_func):
    return group_required('Doctor')(view_func)


def staff_role_required(view_func):
    """Doctor or Receptionist."""
    return group_required('Doctor', 'Receptionist')(view_func)
