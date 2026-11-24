from django.urls import include, path
from rest_framework.routers import SimpleRouter

from attendance.views import (
    AttendanceRecordViewSet,
    AttendanceRosterViewSet,
    BulkAttendanceView,
    LectureRosterView,
)

router = SimpleRouter()
router.register("roster", AttendanceRosterViewSet, basename="attendance-roster")
router.register("", AttendanceRecordViewSet, basename="attendance")

urlpatterns = [
    path("bulk/", BulkAttendanceView.as_view(), name="attendance-bulk"),
    # Must precede the router: "lecture-roster" would otherwise be swallowed
    # by the detail route as a primary key.
    path("lecture-roster/", LectureRosterView.as_view(), name="attendance-lecture-roster"),
    path("", include(router.urls)),
]
