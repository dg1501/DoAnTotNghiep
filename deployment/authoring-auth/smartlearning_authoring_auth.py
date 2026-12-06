from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import path, include
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
from django.contrib.auth.decorators import login_required
from urllib.parse import urlsplit


AUTHORING = "https://apps.ducduong.id.vn/authoring"


@require_GET
@never_cache
def session_status(request):
    authenticated = bool(request.user.is_authenticated)
    return JsonResponse(
        {"authenticated": authenticated},
        status=200 if authenticated else 401,
    )


@require_GET
@never_cache
@login_required
def session_login(request):
    target = request.GET.get("return_to", AUTHORING + "/home")
    parsed = urlsplit(target)

    if (
        parsed.scheme != "https"
        or parsed.netloc != "apps.ducduong.id.vn"
        or not (
            parsed.path == "/authoring"
            or parsed.path.startswith("/authoring/")
        )
    ):
        target = AUTHORING + "/home"

    return redirect(target)


urlpatterns = [
    path(
        "smartlearning/authoring/session/",
        session_status,
    ),
    path(
        "smartlearning/authoring/login/",
        session_login,
    ),
    path("", include("cms.urls")),
]
