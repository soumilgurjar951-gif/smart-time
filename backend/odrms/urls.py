from django.http import HttpResponse
from django.conf import settings
from django.conf.urls.static import static
import os

# Serve the built SPA (dist/) for non-API routes in DEBUG mode so a single
# `runserver` serves both frontend and backend.
_FRONTEND_DIST = os.path.join(settings.BASE_DIR.parent, "dist")
_FRONTEND_INDEX = os.path.join(_FRONTEND_DIST, "index.html")


def _serve_spa(request, path=""):
    if os.path.exists(_FRONTEND_INDEX):
        with open(_FRONTEND_INDEX, "rb") as f:
            return HttpResponse(f.read(), content_type="text/html")
    return HttpResponse(
        "Frontend not built. Run `npm run build` at the project root.", status=503
    )
from django.contrib import admin
from django.urls import include, path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])
def health(_request):
    return Response(
        {
            "success": True,
            "service": "ODRMS API",
            "department": "CSIT",
            "year": 3,
            "semester": 5,
            "sections": ["A", "B"],
        }
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    path("api/auth/", include("accounts.urls")),
    path("api/faculty/", include("faculty.urls")),
    path("api/lectures/", include("lectures.urls")),
    path("api/attendance/", include("attendance.urls")),
    path("api/tasks/", include("tasks.urls")),
    path("api/achievements/", include("achievements.urls")),
    path("api/resources/", include("resources.urls")),
    path("api/reports/", include("reports.urls")),
    path("api/notifications/", include("notifications.urls")),
    path("api/assistant/", include("assistant.urls")),
    path("api/", include("classes.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    # Serve built frontend assets (js/css) from dist/assets/.
    urlpatterns += static("/assets/", document_root=os.path.join(_FRONTEND_DIST, "assets"))
    # SPA fallback: serve the built frontend for any non-API, non-admin route.
    from django.urls import re_path

    urlpatterns += [re_path(r"^(?!api/|admin/|media/|assets/).*$", _serve_spa)]
