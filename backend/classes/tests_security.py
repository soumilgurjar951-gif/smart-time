"""18-point security test suite for HOD-only class access (Module 3/7).

Every case asserts that the backend denies (401/403) or scopes correctly,
independent of any frontend navigation. The restriction lives in the backend.
"""

from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from classes.models import AcademicClass, ClassCoordinator, ClassFacultyAccess, Department
from faculty.models import FacultyProfile
from lectures.models import AcademicYear, Lecture, Section, Subject, TimeSlot, TimetableEntry
from attendance.models import AttendanceRoster


class SecurityHodOnlyTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = Department.objects.create(name="Computer Science & IT", code="CSIT")
        cls.year = AcademicYear.objects.get(name="3rd Year - Semester 5")
        cls.class_a = AcademicClass.objects.create(
            department=cls.department, year=3, semester=5, section="A", academic_year=cls.year
        )
        cls.class_b = AcademicClass.objects.create(
            department=cls.department, year=3, semester=5, section="B", academic_year=cls.year
        )
        cls.hod = User.objects.create_user(
            email="sec-hod@cdgi.local", full_name="Sec HOD", password="x", role=User.Role.HOD
        )
        cls.faculty_user = User.objects.create_user(
            email="sec-fac@cdgi.local", full_name="Sec Faculty", password="x", role=User.Role.FACULTY
        )
        cls.faculty = FacultyProfile.objects.create(
            user=cls.faculty_user,
            faculty_code="SEC1",
            employee_id="CSIT-SEC-1",
            full_name="Sec Faculty",
            email=cls.faculty_user.email,
            department="CSIT",
            profile_status=FacultyProfile.ProfileStatus.VERIFIED,
        )
        # A coordinator designation on the faculty (must grant nothing).
        ClassCoordinator.objects.create(
            faculty=cls.faculty, department_class=cls.class_a, assigned_by=cls.hod
        )
        # An active access grant (must also grant nothing).
        ClassFacultyAccess.objects.create(
            faculty=cls.faculty, department_class=cls.class_a, granted_by=cls.hod
        )
        # Seed a lecture owned by another faculty so scoping can be checked.
        cls.other_user = User.objects.create_user(
            email="sec-other@cdgi.local", full_name="Sec Other", password="x", role=User.Role.FACULTY
        )
        cls.other_faculty = FacultyProfile.objects.create(
            user=cls.other_user,
            faculty_code="SEC2",
            employee_id="CSIT-SEC-2",
            full_name="Sec Other",
            email=cls.other_user.email,
            department="CSIT",
            profile_status=FacultyProfile.ProfileStatus.VERIFIED,
        )
        cls.subject = Subject.objects.get(code="CSIT501")
        cls.slot = TimeSlot.objects.get(period_number=1)
        cls.section_a = Section.objects.get(code="A")
        cls.entry = TimetableEntry.objects.create(
            weekday=TimetableEntry.Weekday.MONDAY,
            section=cls.section_a,
            subject=cls.subject,
            faculty=cls.other_faculty,
            time_slot=cls.slot,
            classroom="CSIT-103",
            lecture_type=TimetableEntry.LectureType.THEORY,
            academic_year=cls.year,
        )
        cls.other_lecture = Lecture.objects.create(
            subject=cls.subject,
            assigned_faculty=cls.other_faculty,
            department="CSIT",
            semester=5,
            section="A",
            date=__import__("datetime").date(2026, 11, 16),
            start_time=cls.slot.start_time,
            end_time=cls.slot.end_time,
            classroom="CSIT-103",
            lecture_type=Lecture.LectureType.THEORY,
        )
        AttendanceRoster.objects.create(
            roll_number="SEC01", full_name="Sec Student", section="A"
        )

    def auth(self, user):
        self.client.force_authenticate(user=user)

    # 1
    def test_01_anonymous_classes_401(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get("/api/classes/").status_code, status.HTTP_401_UNAUTHORIZED)

    # 2
    def test_02_anonymous_attendance_roster_401(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get("/api/attendance/roster/").status_code, status.HTTP_401_UNAUTHORIZED)

    # 3
    def test_03_faculty_classes_list_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(self.client.get("/api/classes/").status_code, status.HTTP_403_FORBIDDEN)

    # 4
    def test_04_faculty_class_dashboard_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/dashboard/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 5
    def test_05_faculty_class_timetable_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/timetable/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 6
    def test_06_faculty_class_attendance_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/attendance/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 7
    def test_07_faculty_class_reports_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/reports/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 8
    def test_08_faculty_faculty_access_list_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/faculty-access/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 9
    def test_09_faculty_coordinator_endpoint_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/coordinator/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 10
    def test_10_faculty_reports_overview_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(self.client.get("/api/reports/overview/").status_code, status.HTTP_403_FORBIDDEN)

    # 11
    def test_11_faculty_attendance_reports_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(self.client.get("/api/attendance/reports/").status_code, status.HTTP_403_FORBIDDEN)

    # 12
    def test_12_faculty_attendance_roster_403(self):
        self.auth(self.faculty_user)
        self.assertEqual(self.client.get("/api/attendance/roster/?section=A").status_code, status.HTTP_403_FORBIDDEN)

    # 13
    def test_13_faculty_assistant_section_query_denied(self):
        self.auth(self.faculty_user)
        response = self.client.post(
            "/api/assistant/query/", {"message": "B section ka schedule dikhao"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        text = response.json()["text"]
        self.assertTrue(
            "HOD" in text or "sirf HOD" in text or "faculty_scope" in text.lower(),
            text,
        )

    # 14
    def test_14_faculty_cannot_fetch_other_lecture_roster(self):
        self.auth(self.faculty_user)
        self.assertEqual(
            self.client.get(f"/api/attendance/lecture-roster/?lecture={self.other_lecture.pk}").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 15
    def test_15_faculty_lectures_only_own(self):
        self.auth(self.faculty_user)
        data = self.client.get("/api/lectures/").json()
        rows = data.get("results", data)
        self.assertTrue(all(r["assigned_faculty"] == self.faculty.id for r in rows))

    # 16
    def test_16_faculty_timetable_entries_only_own(self):
        self.auth(self.faculty_user)
        data = self.client.get("/api/lectures/timetable/entries/").json()
        rows = data.get("results", data)
        self.assertTrue(all(r["faculty"] == self.faculty.id for r in rows))

    # 17
    def test_17_coordinator_designation_grants_no_access(self):
        # Even with coordinator + grant rows, section data stays denied.
        self.auth(self.faculty_user)
        self.assertEqual(self.client.get("/api/classes/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/dashboard/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # 18
    def test_18_hod_retains_full_access(self):
        self.auth(self.hod)
        self.assertEqual(self.client.get("/api/classes/").status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.get(f"/api/classes/{self.class_a.id}/dashboard/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(self.client.get("/api/reports/overview/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/attendance/reports/").status_code, status.HTTP_200_OK)