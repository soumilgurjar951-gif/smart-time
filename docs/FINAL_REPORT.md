# ODRMS — Complete Department Management System (CSIT)

**Status:** Phases 1, 2, 4, 5, 6, 7 implemented and verified. Phase 3 (official
timetable import) is schema-ready but **blocked on the two official timetable
images** (Section A + Section B). No data has been invented.

**Repository:** `D:\smart-time` · **Branch:** `main` · **Last pushed:** `7d967c2`

---

## 1. HOD-only class access (Module 3) — Phase 1

### Backend
- `backend/classes/permissions.py` — rewritten chokepoint:
  `accessible_class_ids`, `user_can_access_class`, `class_permissions_for`,
  `assert_class_access` now return all/True only for an authenticated HOD;
  empty/False for everyone else. `ClassCoordinator` / `ClassFacultyAccess`
  rows are retained as administrative history but confer **no** access.
- `backend/classes/views.py` — `ClassViewSet` and `DepartmentViewSet` list is
  HOD-only (403 for faculty); `faculty-access` GET is HOD-only; access-request
  approve/reject are HOD-only; coordinator docstrings updated.
- `backend/lectures/views.py` — `LectureViewSet` and `TimetableEntryViewSet`
  return only the caller's own assigned rows for non-HOD.
- `backend/attendance/views.py` — `AttendanceRosterViewSet` is `IsHOD`;
  `AttendanceRecordViewSet` queryset scoped to the caller's own lectures;
  `reports` action HOD-only; new `LectureRosterView` (narrow submission
  payload, bound to one assigned lecture); audit logging added.
- `backend/attendance/urls.py` — registered `lecture-roster/` before the router.
- `backend/assistant/services.py` + `backend/assistant/answers.py` — identical
  restrictions mirrored in the chatbot (`is_hod()` gate, personal answer paths,
  `_deny_section` for section queries).

### Frontend
- `src/App.jsx` — `RequireHOD` wrapper gating `/classes` and `/reports`.
- `src/components/layout/Sidebar.jsx` — faculty menu no longer shows "My
  Classes" or "Department Reports"; badge changed to "Assigned only".
- `src/services/attendanceService.js` — `getAttendanceForLecture` now single-calls
  `/attendance/lecture-roster/`.
- `src/pages/attendance/AttendanceManagement.jsx` — history tab + history block
  hidden for non-HOD; role-aware subtitle.

### Tests
- `backend/classes/tests.py` + `backend/assistant/tests.py` — 15 tests rewritten
  to assert the new deny-by-default policy (not deleted).
- `backend/classes/tests_security.py` — **18-point security test suite**, all
  green.

### Verification
- Backend: `manage.py test` → **169/169 OK**.
- Live API: faculty receives 403 on every class/report/roster endpoint; HOD
  200. Browser: faculty redirected from `/classes` and `/reports`; HOD sees
  both; attendance page loads roster via `lecture-roster` only.

---

## 2. Lecture-wise attendance + audit (Module 4/5) — Phase 2

### Backend
- `backend/attendance/models.py` — `AttendanceRecord.Status` extended with
  `PENDING` and `CORRECTION_REQUESTED`; `correction_reason` field added.
- Migration `0003_attendancerecord_correction_reason_and_more`.
- `backend/attendance/views.py`:
  - `POST /api/attendance/{id}/request-correction/` (faculty of the lecture or
    HOD) → `CORRECTION_REQUESTED` + reason + audit
    `attendance_correction_requested`.
  - `POST /api/attendance/{id}/resolve-correction/` (HOD only) → final status
    + audit `attendance_correction_resolved`.
  - Bulk submission skips rows locked in `CORRECTION_REQUESTED` for faculty;
    bulk audit row `attendance_bulk_submitted`.
  - `LectureRosterView` now returns `session` (submission status, counts) and
    marks unmarked rows as `PENDING` (never absent).
- `backend/attendance/serializers.py` — status validation; correction status
  cannot be set through plain writes/bulk.

### Frontend
- `src/services/attendanceService.js` — status maps include Pending / Correction
  Requested; `requestCorrection` / `resolveCorrection` methods; save defaults
  unselected rows to `PENDING`.
- `src/pages/attendance/AttendanceManagement.jsx` — session status badge, Pending
  status, "Flag" (request correction) button, HOD "Resolve" button, correction
  reason display.

### Guarantee
- **Pending never auto-becomes absent.** No job, report or bulk action converts
  `PENDING`/unmarked rows to `ABSENT`. Verified by 15 attendance tests.

---

## 3. Timetable schema (Module 2) — Phase 3 (partial)

### Backend
- `backend/lectures/models.py` — added `batch` and `block` fields to
  `TimetableEntry` and `Lecture`; migration `0004_...`.
- `backend/lectures/serializers.py` — exposed `batch`/`block`.
- `backend/assistant/services.py` + `answers.py` — payloads and answer text
  surface `batch` when present.
- `TimeSlot` already supports periods 0–8 (9 slots); period 0 is the
  12:20–13:00 break.

### Blocked
- Official Section B image (9 slots, slot 5 = 11:40–12:20 lunch, metadata:
  Chameli Devi/CSIT V Sem, Session Jul–Dec 2026, Coordinator Prof. Shivani
  Choubey, Southwest Block III Floor Room 319, effective 16 Sep 2026) and the
  separate Section A official image were **never attached**. Per the no-invention
  rule, no timetable rows, slot times or subject assignments have been created
  from guesswork. The existing seed/demo rows remain untouched.

---

## 4. AI Department Assistant (Module 6)

- `backend/assistant/models.py` — new `AIActionLog` model + migration
  `0001_initial` (user, message, intent, tool, result, result_summary,
  hinglish, timestamp).
- `backend/assistant/views.py` — every query and context call is now audit-logged
  with resolved intent and outcome (OK / DENIED).
- Permission parity enforced: section queries, attendance aggregates, free-rooms,
  faculty-subject, compare-sections all return the faculty-scope denial for
  non-HOD; personal paths (`_personal_current_answer`, `_personal_next_answer`)
  and `_help_answer(user, parsed)` provide role-aware replies.
- `is_hod()` is the single gate; `visible_class_ids` / `detail_class_ids` /
  `scoped_classes` / `can_view_class` are HOD-only.

### AI tools (intents)
`current_class`, `next_class`, `time_remaining`, `timetable_today/tomorrow/full/weekday`,
`attendance_status/percentage/low_attendance/week`, `cancelled_check`, `free_rooms`,
`faculty_of_subject`, `compare_sections`, `updates`, `tasks`, `digest`, `help`.

---

## 5. Background automation (Module 8)

- Reused existing Celery infra (no duplicate scheduler). New entries in
  `backend/odrms/celery.py` beat schedule:
  - `midday-lecture-reminder` (12:00) — `lectures.celery_tasks.send_midday_lecture_reminder`
  - `end-of-day-attendance-status` (17:00) —
    `attendance.celery_tasks.send_end_of_day_attendance_status`
- Existing jobs retained: daily lecture schedule (07:00), deadline reminders
  (08:00), HOD pending summary (08:15), overdue tasks (09:00), weekly attendance
  report (Mon 06:00), nightly DB backup (02:00).

---

## 6. HOD-only reports + export (Module 10)

- `backend/reports/views.py` — `ReportBaseView.permission_classes` now includes
  `IsHOD`; attendance report no longer requires an `AccessGrant` for the HOD.
- Frontend `ReportsAnalytics.jsx` — CSV export (`handleExportCSV`) and PDF via
  `window.print()` ("Print Official PDF"), using live API data.

---

## 7. Security test suite + verification

- `backend/classes/tests_security.py` — 18 tests (anonymous 401, faculty 403 on
  every class/report/roster endpoint, assistant section-query denial, own-rows
  scoping, coordinator grants nothing, HOD full access).
- Full backend suite: **169/169 OK**.
- Frontend: `npm run build` ✓, `npm run lint` (no new warnings).

---

## Files modified (summary)

Backend: `classes/permissions.py`, `classes/views.py`, `classes/tests.py`,
`classes/tests_security.py`, `lectures/views.py`, `lectures/models.py`,
`lectures/serializers.py`, `attendance/views.py`, `attendance/urls.py`,
`attendance/models.py`, `attendance/serializers.py`, `attendance/tests.py`,
`assistant/services.py`, `assistant/answers.py`, `assistant/views.py`,
`assistant/models.py`, `assistant/migrations/0001_initial.py`,
`reports/views.py`, `reports/tests.py`, `odrms/celery.py`,
`lectures/celery_tasks.py`, `attendance/celery_tasks.py`.

Frontend: `src/App.jsx`, `src/components/layout/Sidebar.jsx`,
`src/services/attendanceService.js`,
`src/pages/attendance/AttendanceManagement.jsx`.

Migrations added: `attendance.0003`, `lectures.0004`, `assistant.0001`.

---

## Known limitations

1. **Phase 3 data import blocked** — both official timetable images were never
   attached. No Section A/B timetable rows, slot remaps or subject assignments
   have been created. The `batch`/`block` columns and 9-slot structure are
   schema-ready. **Please attach both official images to proceed.**
2. Celery is not installed in the local venv; automation tasks compile but were
   not executed live. Redis + celery + django-celery-beat are required to run
   them.
3. Pending marks are never auto-converted to absent, but a lecture with zero
   submissions shows `NOT_SUBMITTED` (not individual absences) — by design.
4. PDF export uses the browser print dialog; a server-side PDF generator is
   not included.

---

## Test results

- `manage.py test` → **169 passed, 0 failed** (≈270 s).
- `npm run build` → ✓ (4.15 s).
- `npm run lint` → no new warnings.

---

## Pending approvals

1. Attach the two official timetable images (Section A + Section B) so Phase 3
   can import the real master timetables.
2. Approve commit + push of the accumulated change set (logo removal + Phases
   1–7) to `main`.
