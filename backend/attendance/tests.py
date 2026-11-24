"""Lecture-wise attendance session tests (Module 4 + Module 5).

Covers: the four session statuses (Present / Absent / Pending /
Correction-Requested), pending never becoming absent (by submission, report
or bulk action), the correction request → HOD resolve workflow with audit
history for every modification, and the narrowly scoped lecture-roster
endpoint (own assigned lecture only).
"""

from datetime import date, time

from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from attendance.models import AttendanceRecord, AttendanceRoster
from classes.models import Department
from faculty.models import FacultyProfile
from lectures.models import AcademicYear, Lecture, Section, Subject, TimeSlot, TimetableEntry
from notifications.models import AuditLog


class AttendanceSessionBaseTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = Department.objects.create(name="Computer Science & IT", code="CSIT")
        cls.year = AcademicYear.objects.get(name="3rd Year - Semester 5")
        cls.section_a = Section.objects.get(code="A")
        cls.subject = Subject.objects.get(code="CSIT501") if Subject.objects.filter(code="CSIT501").exists() else Subject.objects.create(
            code="CSIT501", name="Computer Networking"
        )
        cls.slot = TimeSlot.objects.get(period_number=1)

        cls.hod = User.objects.create_user(
            email="hod-att@cdgi.local", full_name="HOD Att", password="x", role=User.Role.HOD
        )
        cls.faculty_user = User.objects.create_user(
            email="fac-att@cdgi.local", full_name="Faculty Att", password="x", role=User.Role.FACULTY
        )
        cls.faculty = FacultyProfile.objects.create(
            user=cls.faculty_user,
            faculty_code="ATT1",
            employee_id="CSIT-ATT-1",
            full_name="Faculty Att",
            email=cls.faculty_user.email,
            department="CSIT",
            designation="Assistant Professor",
            profile_status=FacultyProfile.ProfileStatus.VERIFIED,
        )

        cls.entry = TimetableEntry.objects.create(
            weekday=TimetableEntry.Weekday.MONDAY,
            section=cls.section_a,
            subject=cls.subject,
            faculty=cls.faculty,
            time_slot=cls.slot,
            classroom="CSIT-101",
            lecture_type=TimetableEntry.LectureType.THEORY,
            academic_year=cls.year,
        )
        cls.lecture = Lecture.objects.create(
            subject=cls.subject,
            assigned_faculty=cls.faculty,
            department="CSIT",
            semester=5,
            section="A",
            date=date(2026, 11, 16),
            start_time=cls.slot.start_time,
            end_time=cls.slot.end_time,
            classroom="CSIT-101",
            lecture_type=Lecture.LectureType.THEORY,
            timetable_entry=cls.entry,
        )
        cls.roster = [
            AttendanceRoster.objects.create(
                roll_number=f"CSITA0{i}", full_name=f"Student A0{i}", section="A"
            )
            for i in range(1, 4)
        ]

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def bulk(self, entries, lecture=None):
        return self.client.post(
            "/api/attendance/bulk/",
            {"lecture": (lecture or self.lecture).pk, "entries": entries},
            format="json",
        )


class PendingNeverBecomesAbsentTests(AttendanceSessionBaseTestCase):
    def test_unmarked_rows_stay_pending_in_lecture_roster(self):
        """A partial submission leaves the rest PENDING, never ABSENT."""
        self.authenticate(self.faculty_user)
        response = self.bulk(
            [{"roster": self.roster[0].pk, "status": "PRESENT"}]
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = self.client.get(
            f"/api/attendance/lecture-roster/?lecture={self.lecture.pk}"
        ).json()
        statuses = {r["roll_number"]: r["status"] for r in data["records"]}
        self.assertEqual(statuses["CSITA01"], "PRESENT")
        self.assertEqual(statuses["CSITA02"], "PENDING")
        self.assertEqual(statuses["CSITA03"], "PENDING")
        self.assertNotIn("CSITA02", [s for s in statuses if statuses[s] == "ABSENT"])

        session = data["session"]
        self.assertEqual(session["submission_status"], "PARTIALLY_SUBMITTED")
        self.assertEqual(session["marked"], 1)
        self.assertEqual(session["pending"], 2)

    def test_reports_never_count_pending_as_absent(self):
        self.authenticate(self.hod)
        self.bulk([{"roster": self.roster[0].pk, "status": "PRESENT"}])
        report = self.client.get("/api/attendance/reports/").json()
        summary = report["summary"]
        self.assertEqual(summary["total"], 1)
        self.assertEqual(summary["present"], 1)
        self.assertEqual(summary["absent"], 0)
        self.assertNotIn("pending", [k for k, v in summary.items() if v and k == "absent"])

    def test_explicit_pending_status_round_trips(self):
        self.authenticate(self.faculty_user)
        response = self.bulk(
            [{"roster": self.roster[0].pk, "status": "PENDING"}]
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        record = AttendanceRecord.objects.get(
            lecture=self.lecture, roster=self.roster[0]
        )
        self.assertEqual(record.status, AttendanceRecord.Status.PENDING)

        # Re-submitting a partial register never flips pending to absent.
        self.bulk([{"roster": self.roster[1].pk, "status": "PRESENT"}])
        record.refresh_from_db()
        self.assertEqual(record.status, AttendanceRecord.Status.PENDING)

    def test_bulk_rejects_correction_requested_status(self):
        self.authenticate(self.faculty_user)
        response = self.bulk(
            [{"roster": self.roster[0].pk, "status": "CORRECTION_REQUESTED"}]
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class CorrectionWorkflowTests(AttendanceSessionBaseTestCase):
    def setUp(self):
        self.authenticate(self.faculty_user)
        self.bulk([{"roster": self.roster[0].pk, "status": "PRESENT"}])
        self.record = AttendanceRecord.objects.get(
            lecture=self.lecture, roster=self.roster[0]
        )

    def test_faculty_requests_correction_with_reason(self):
        response = self.client.post(
            f"/api/attendance/{self.record.pk}/request-correction/",
            {"reason": "Student was present but marked absent on paper"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, AttendanceRecord.Status.CORRECTION_REQUESTED)
        self.assertIn("paper", self.record.correction_reason)

    def test_correction_request_requires_reason(self):
        response = self.client.post(
            f"/api/attendance/{self.record.pk}/request-correction/", {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_faculty_cannot_resolve_own_correction(self):
        self.client.post(
            f"/api/attendance/{self.record.pk}/request-correction/",
            {"reason": "wrong mark"},
            format="json",
        )
        response = self.client.post(
            f"/api/attendance/{self.record.pk}/resolve-correction/",
            {"status": "ABSENT"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, AttendanceRecord.Status.CORRECTION_REQUESTED)

    def test_hod_resolves_correction(self):
        self.client.post(
            f"/api/attendance/{self.record.pk}/request-correction/",
            {"reason": "wrong mark"},
            format="json",
        )
        self.authenticate(self.hod)
        response = self.client.post(
            f"/api/attendance/{self.record.pk}/resolve-correction/",
            {"status": "ON_LEAVE", "remarks": "Medical leave sanctioned"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, AttendanceRecord.Status.ON_LEAVE)
        self.assertEqual(self.record.correction_reason, "")

    def test_resubmission_cannot_overwrite_pending_correction(self):
        self.client.post(
            f"/api/attendance/{self.record.pk}/request-correction/",
            {"reason": "wrong mark"},
            format="json",
        )
        # The assigned faculty re-submits the whole register: the flagged row
        # must stay untouched (only the HOD resolve path may change it).
        self.bulk([{"roster": self.roster[0].pk, "status": "ABSENT"}])
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, AttendanceRecord.Status.CORRECTION_REQUESTED)

    def test_plain_serializer_write_cannot_touch_correction_row(self):
        self.client.post(
            f"/api/attendance/{self.record.pk}/request-correction/",
            {"reason": "wrong mark"},
            format="json",
        )
        response = self.client.patch(
            f"/api/attendance/{self.record.pk}/",
            {"status": "ABSENT"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_every_modification_is_audited(self):
        # The register was submitted through the bulk endpoint.
        actions = set(
            AuditLog.objects.filter(entity_type="Lecture", entity_id=self.lecture.pk)
            .values_list("action", flat=True)
        )
        self.assertIn("attendance_bulk_submitted", actions)

        self.client.post(
            f"/api/attendance/{self.record.pk}/request-correction/",
            {"reason": "wrong mark"},
            format="json",
        )
        self.authenticate(self.hod)
        self.client.post(
            f"/api/attendance/{self.record.pk}/resolve-correction/",
            {"status": "ABSENT"},
            format="json",
        )
        record_actions = set(
            AuditLog.objects.filter(entity_type="AttendanceRecord", entity_id=self.record.pk)
            .values_list("action", flat=True)
        )
        self.assertEqual(
            record_actions,
            {"attendance_correction_requested", "attendance_correction_resolved"},
        )
        # The audit row keeps the previous status for the history trail.
        request_log = AuditLog.objects.get(action="attendance_correction_requested")
        self.assertEqual(request_log.metadata.get("previous_status"), "PRESENT")

    def test_bulk_submission_writes_lecture_audit(self):
        log = AuditLog.objects.filter(
            action="attendance_bulk_submitted", entity_type="Lecture", entity_id=self.lecture.pk
        ).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.metadata["section"], "A")


class LectureRosterScopingTests(AttendanceSessionBaseTestCase):
    def test_faculty_only_fetches_own_lecture_roster(self):
        # A lecture assigned to somebody else.
        other_user = User.objects.create_user(
            email="other-att@cdgi.local", full_name="Other", password="x", role=User.Role.FACULTY
        )
        other_faculty = FacultyProfile.objects.create(
            user=other_user,
            faculty_code="ATT2",
            employee_id="CSIT-ATT-2",
            full_name="Other",
            email=other_user.email,
            department="CSIT",
            designation="Professor",
            profile_status=FacultyProfile.ProfileStatus.VERIFIED,
        )
        other_lecture = Lecture.objects.create(
            subject=self.subject,
            assigned_faculty=other_faculty,
            department="CSIT",
            semester=5,
            section="A",
            date=date(2026, 11, 16),
            start_time=time(10, 0),
            end_time=time(10, 45),
            classroom="CSIT-103",
            lecture_type=Lecture.LectureType.THEORY,
        )
        self.authenticate(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/attendance/lecture-roster/?lecture={other_lecture.pk}").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f"/api/attendance/lecture-roster/?lecture={self.lecture.pk}").status_code,
            status.HTTP_200_OK,
        )

    def test_roster_endpoint_never_exposes_section_list(self):
        """No `section` parameter exists — only one lecture at a time."""
        self.authenticate(self.faculty_user)
        response = self.client.get("/api/attendance/lecture-roster/")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_section_roster_is_hod_only(self):
        self.authenticate(self.faculty_user)
        self.assertEqual(
            self.client.get("/api/attendance/roster/?section=A").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.authenticate(self.hod)
        self.assertEqual(
            self.client.get("/api/attendance/roster/?section=A").status_code,
            status.HTTP_200_OK,
        )
