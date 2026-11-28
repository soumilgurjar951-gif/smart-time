from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from accounts.permissions import IsProfileApproved
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsHOD
from attendance.models import AttendanceRecord, AttendanceRoster
from attendance.serializers import AttendanceRecordSerializer, AttendanceRosterSerializer, BulkAttendanceSerializer
from lectures.models import Lecture
from notifications.helpers import audit


def _can_mark_lecture(user, lecture: Lecture) -> bool:
    """Narrow submission scope (Module 5): the HOD, or the faculty member the
    lecture is actually assigned to. Nothing else is submittable."""
    if getattr(user, "is_hod", False):
        return True
    profile = getattr(user, "faculty_profile", None)
    return bool(profile and lecture.assigned_faculty_id == profile.id)


def _audit_attendance(request, record: AttendanceRecord, action: str, metadata: dict | None = None):
    """Immutable audit trail for every attendance write (Module 4)."""
    payload = {
        "lecture_id": record.lecture_id,
        "section": record.lecture.section,
        "subject_code": record.lecture.subject.code if record.lecture.subject_id else None,
        "roster_id": record.roster_id,
        "roll_number": record.roster.roll_number,
        "status": record.status,
        **(metadata or {}),
    }
    audit(
        actor=getattr(request, "user", None),
        action=action,
        entity_type="AttendanceRecord",
        entity_id=record.pk,
        metadata=payload,
    )


class AttendanceRosterViewSet(viewsets.ModelViewSet):
    """Section rosters = student lists = class data → HOD only (Module 3).

    Faculty never receive a section roster through this endpoint. Their
    narrowly scoped submission flow uses ``GET /api/attendance/lecture-roster/``
    which returns the rows of one assigned lecture only.
    """

    queryset = AttendanceRoster.objects.all()
    serializer_class = AttendanceRosterSerializer
    permission_classes = [IsHOD]
    filterset_fields = ["section", "is_active"]
    search_fields = ["roll_number", "full_name"]


class AttendanceRecordViewSet(viewsets.ModelViewSet):
    serializer_class = AttendanceRecordSerializer
    permission_classes = [IsAuthenticated, IsProfileApproved]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_fields = ["lecture", "status", "roster"]
    search_fields = ["roster__roll_number", "roster__full_name", "lecture__subject__code"]

    def get_queryset(self):
        qs = AttendanceRecord.objects.select_related(
            "lecture",
            "lecture__subject",
            "lecture__assigned_faculty",
            "roster",
            "marked_by",
        )
        params = self.request.query_params
        if params.get("date"):
            qs = qs.filter(lecture__date=params["date"])
        if params.get("subject"):
            qs = qs.filter(lecture__subject_id=params["subject"])
        if params.get("section"):
            qs = qs.filter(lecture__section=params["section"])
        user = self.request.user
        if getattr(user, "is_hod", False):
            return qs
        profile = getattr(user, "faculty_profile", None)
        if not profile:
            return qs.none()
        # Class attendance is HOD-only (Module 3). A faculty member reads back
        # only the rows of lectures assigned to them — the minimum needed to
        # review and correct their own submission. No class-wide browsing, no
        # other faculty's lectures, no reports.
        return qs.filter(lecture__assigned_faculty=profile)

    def create(self, request, *args, **kwargs):
        lecture_id = request.data.get("lecture")
        try:
            lecture = Lecture.objects.get(pk=lecture_id)
        except (Lecture.DoesNotExist, ValueError, TypeError) as exc:
            raise ValidationError({"lecture": "Valid lecture is required."}) from exc
        if not _can_mark_lecture(request.user, lecture):
            raise PermissionDenied("You can only mark attendance for your assigned lectures.")
        if request.data.get("status") == AttendanceRecord.Status.CORRECTION_REQUESTED:
            raise ValidationError(
                {"status": "Use the request-correction endpoint to flag a mark for review."}
            )
        return super().create(request, *args, **kwargs)

    @action(detail=True, methods=["post"], url_path="request-correction")
    def request_correction(self, request, pk=None):
        """Flag one mark as needing correction (Module 4).

        Allowed for the HOD or the faculty member the lecture is assigned to.
        The record moves to CORRECTION_REQUESTED with the reason stored on the
        row; the original submitted status stays in the audit trail. A pending
        or requested-correction mark is never treated as absent anywhere.
        """
        record = self.get_object()
        if not _can_mark_lecture(request.user, record.lecture):
            raise PermissionDenied("You can only request corrections for your own lectures.")
        if record.status == AttendanceRecord.Status.CORRECTION_REQUESTED:
            raise ValidationError({"detail": "A correction is already pending for this mark."})
        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            raise ValidationError({"reason": "A reason is required to request a correction."})
        previous_status = record.status
        record.status = AttendanceRecord.Status.CORRECTION_REQUESTED
        record.correction_reason = reason[:255]
        record.save(update_fields=["status", "correction_reason", "updated_at"])
        _audit_attendance(
            request,
            record,
            "attendance_correction_requested",
            metadata={"previous_status": previous_status, "reason": record.correction_reason},
        )
        return Response(self.serializer_class(record).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="resolve-correction")
    def resolve_correction(self, request, pk=None):
        """HOD-only final decision on a requested correction (Module 4)."""
        if not getattr(request.user, "is_hod", False):
            raise PermissionDenied("Only the HOD can resolve attendance corrections.")
        record = self.get_object()
        if record.status != AttendanceRecord.Status.CORRECTION_REQUESTED:
            raise ValidationError({"detail": "This mark has no pending correction."})
        new_status = request.data.get("status")
        if new_status not in {
            AttendanceRecord.Status.PRESENT,
            AttendanceRecord.Status.ABSENT,
            AttendanceRecord.Status.ON_LEAVE,
            AttendanceRecord.Status.PENDING,
        }:
            raise ValidationError({"status": "Provide a final status: PRESENT, ABSENT, ON_LEAVE or PENDING."})
        previous_status = record.status
        record.status = new_status
        record.correction_reason = ""
        if request.data.get("remarks"):
            record.remarks = str(request.data.get("remarks"))[:255]
        record.save(update_fields=["status", "correction_reason", "remarks", "updated_at"])
        _audit_attendance(
            request,
            record,
            "attendance_correction_resolved",
            metadata={
                "requested_status": previous_status,
                "final_status": new_status,
                "marked_by": record.marked_by_id,
            },
        )
        return Response(self.serializer_class(record).data, status=status.HTTP_200_OK)

    def perform_create(self, serializer):
        instance = serializer.save(marked_by=self.request.user)
        _audit_attendance(self.request, instance, "attendance_marked")

    def perform_update(self, serializer):
        lecture = serializer.instance.lecture
        if not _can_mark_lecture(self.request.user, lecture):
            raise PermissionDenied("You can only update attendance for your assigned lectures.")
        previous_status = serializer.instance.status
        instance = serializer.save(marked_by=self.request.user)
        _audit_attendance(
            self.request,
            instance,
            "attendance_corrected" if previous_status != instance.status else "attendance_updated",
            metadata={"previous_status": previous_status},
        )

    @action(detail=False, methods=["get"], url_path="reports")
    def reports(self, request):
        """Aggregated attendance reporting → HOD only (Module 3 + Module 10)."""
        if not getattr(request.user, "is_hod", False):
            raise PermissionDenied("Only the HOD can view class attendance reports.")
        qs = self.filter_queryset(self.get_queryset())
        summary = qs.aggregate(
            total=Count("id"),
            present=Count("id", filter=Q(status=AttendanceRecord.Status.PRESENT)),
            absent=Count("id", filter=Q(status=AttendanceRecord.Status.ABSENT)),
            on_leave=Count("id", filter=Q(status=AttendanceRecord.Status.ON_LEAVE)),
            pending=Count("id", filter=Q(status=AttendanceRecord.Status.PENDING)),
            correction_requested=Count(
                "id", filter=Q(status=AttendanceRecord.Status.CORRECTION_REQUESTED)
            ),
        )
        total = summary["total"] or 0
        by_lecture = (
            qs.values(
                "lecture_id",
                "lecture__date",
                "lecture__section",
                "lecture__subject__code",
                "lecture__subject__name",
                "lecture__assigned_faculty__full_name",
            )
            .annotate(
                total=Count("id"),
                present=Count("id", filter=Q(status=AttendanceRecord.Status.PRESENT)),
                absent=Count("id", filter=Q(status=AttendanceRecord.Status.ABSENT)),
                on_leave=Count("id", filter=Q(status=AttendanceRecord.Status.ON_LEAVE)),
            )
            .order_by("lecture__date")
        )
        return Response(
            {
                "summary": {
                    **summary,
                    "present_percentage": round((summary["present"] / total) * 100, 2) if total else 0,
                },
                "by_lecture": list(by_lecture),
            }
        )


class BulkAttendanceView(APIView):
    """
    POST /api/attendance/bulk/
    Submit attendance for an entire lecture in one request.

    Body:
        {
          "lecture": <int>,
          "entries": [
            {"roster": <int>, "status": "PRESENT|ABSENT|ON_LEAVE", "remarks": ""},
            ...
          ]
        }
    """

    permission_classes = [IsAuthenticated, IsProfileApproved]

    def post(self, request):
        serializer = BulkAttendanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        lecture = serializer.validated_data["lecture_obj"]
        if not _can_mark_lecture(request.user, lecture):
            raise PermissionDenied("You can only mark attendance for your assigned lectures.")

        entries = serializer.validated_data["entries"]
        created = []
        updated = []

        with transaction.atomic():
            for entry in entries:
                roster = entry["roster"]
                att_status = entry["status"]
                remarks = entry.get("remarks", "")
                existing = AttendanceRecord.objects.filter(
                    lecture=lecture, roster=roster
                ).first()
                # A pending correction is only resolvable by the HOD through
                # resolve-correction — a plain resubmission never overwrites it.
                if (
                    existing is not None
                    and existing.status == AttendanceRecord.Status.CORRECTION_REQUESTED
                    and not getattr(request.user, "is_hod", False)
                ):
                    continue
                obj, was_created = AttendanceRecord.objects.update_or_create(
                    lecture=lecture,
                    roster=roster,
                    defaults={"status": att_status, "remarks": remarks, "marked_by": request.user},
                )
                if was_created:
                    created.append(obj.id)
                else:
                    updated.append(obj.id)

        # One audit row per submission (Module 4) — HOD can review who marked
        # what, when, for which lecture.
        audit(
            actor=request.user,
            action="attendance_bulk_submitted",
            entity_type="Lecture",
            entity_id=lecture.pk,
            metadata={
                "section": lecture.section,
                "date": str(lecture.date),
                "subject_code": lecture.subject.code if lecture.subject_id else None,
                "created": len(created),
                "updated": len(updated),
            },
        )

        return Response(
            {
                "lecture": lecture.id,
                "created": len(created),
                "updated": len(updated),
                "total": len(created) + len(updated),
            },
            status=status.HTTP_200_OK,
        )


class LectureRosterView(APIView):
    """Narrowly scoped attendance-submission payload (Module 5).

    GET /api/attendance/lecture-roster/?lecture=<id>

    Returns only the minimum information required to submit attendance for ONE
    lecture: the faculty member's own assigned lecture (any lecture for the
    HOD), its roster rows and any marks already recorded for it. No section
    roster, no other lecture and no other student list is reachable through
    this endpoint — it is the sole student-data path left for faculty, and it
    is bound to a lecture the backend verified they teach.
    """

    permission_classes = [IsAuthenticated, IsProfileApproved]

    def get(self, request):
        lecture_id = request.query_params.get("lecture")
        try:
            lecture = Lecture.objects.get(pk=lecture_id)
        except (Lecture.DoesNotExist, ValueError, TypeError) as exc:
            raise ValidationError({"lecture": "Valid lecture is required."}) from exc

        if not _can_mark_lecture(request.user, lecture):
            raise PermissionDenied("You can only fetch the roster of your own assigned lectures.")

        marks = {
            record.roster_id: record
            for record in AttendanceRecord.objects.filter(lecture=lecture).select_related("roster")
        }
        roster_qs = AttendanceRoster.objects.filter(
            department=lecture.department,
            semester=lecture.semester,
            section=lecture.section,
            is_active=True,
        ).order_by("roll_number")

        students = list(roster_qs)
        total_students = len(students)
        marked_count = sum(1 for s in students if s.pk in marks)
        correction_count = sum(
            1 for s in students
            if s.pk in marks and marks[s.pk].status == AttendanceRecord.Status.CORRECTION_REQUESTED
        )
        pending_count = sum(
            1 for s in students
            if s.pk not in marks or marks[s.pk].status in {
                AttendanceRecord.Status.PENDING,
                AttendanceRecord.Status.CORRECTION_REQUESTED,
            }
        )
        # Lecture-wise session submission status (Module 4). Unmarked rows stay
        # PENDING — they are never auto-marked absent by this or any job.
        if marked_count == 0:
            session_status = "NOT_SUBMITTED"
        elif correction_count:
            session_status = "CORRECTION_PENDING"
        elif pending_count:
            session_status = "PARTIALLY_SUBMITTED"
        else:
            session_status = "SUBMITTED"

        return Response(
            {
                "lecture": {
                    "id": lecture.pk,
                    "date": str(lecture.date),
                    "section": lecture.section,
                    "subject_code": lecture.subject.code if lecture.subject_id else None,
                    "subject_name": lecture.subject.name if lecture.subject_id else None,
                    "faculty_name": lecture.assigned_faculty.full_name
                    if lecture.assigned_faculty_id
                    else None,
                    "start_time": lecture.start_time,
                    "end_time": lecture.end_time,
                    "classroom": lecture.classroom,
                    "lecture_type": lecture.lecture_type,
                    "status": lecture.status,
                },
                "session": {
                    "submission_status": session_status,
                    "total_students": total_students,
                    "marked": marked_count,
                    "pending": pending_count,
                    "correction_requested": correction_count,
                },
                "records": [
                    {
                        "id": marks[student.pk].pk if student.pk in marks else None,
                        "roster": student.pk,
                        "roll_number": student.roll_number,
                        "full_name": student.full_name,
                        "status": marks[student.pk].status if student.pk in marks else AttendanceRecord.Status.PENDING,
                        "remarks": marks[student.pk].remarks if student.pk in marks else "",
                        "correction_reason": marks[student.pk].correction_reason if student.pk in marks else "",
                    }
                    for student in students
                ],
            }
        )
