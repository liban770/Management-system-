from .navigation import nav_for


def ui(request):
    if not request.user.is_authenticated:
        return {}
    from apps.institutions.models import InstitutionProfile
    return {
        "nav": nav_for(request.user, request.path),
        "institution": InstitutionProfile.get(),
    }
