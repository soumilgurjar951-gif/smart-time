"""
Celery tasks for attendance-related automations.
"""

from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="attendance.celery_tasks.generate_weekly_attendance_report")
def generate_weekly_attendance_report() -> None:
    """
    Automation 11 — Weekly Monday at 06:00.
    Sends the HOD a brief attendance summary for the past week.
    """
    from datetime import timedelta

    from django.db.models import Count, Q
    from django.utils import timezone

    from accounts.models import User
    from attendance.models import AttendanceRecord
    from notifications.helpers import notify
    from notifications.models import Notification
    from classes.models import AcademicClass

    today = timezone.localdate()
    week_start = today - timedelta(days=7)

    qs = AttendanceRecord.objects.filter(lecture__date__range=(week_start, today))
    class_ids = list(
        qs.exclude(lecture__academic_class__isnull=True)
        .values_list("lecture__academic_class_id", flat=True)
        .distinct()
    )

    hods = User.objects.filter(role=User.Role.HOD, is_active=True)
    for class_id in class_ids:
        class_obj = AcademicClass.objects.filter(pk=class_id).first()
        cls_records = qs.filter(lecture__academic_class_id=class_id)
        totals = cls_records.aggregate(
            total=Count("id"),
            present=Count("id", filter=Q(status=AttendanceRecord.Status.PRESENT)),
            absent=Count("id", filter=Q(status=AttendanceRecord.Status.ABSENT)),
            on_leave=Count("id", filter=Q(status=AttendanceRecord.Status.ON_LEAVE)),
        )
        total = totals["total"] or 1
        pct = round((totals["present"] / total) * 100, 1)
        by_subject = cls_records.values("lecture__subject__code").annotate(
            total=Count("id"),
            present=Count("id", filter=Q(status=AttendanceRecord.Status.PRESENT)),
        )
        subject_lines = [
            f"  {row['lecture__subject__code']}: {row['present']}/{row['total']} present"
            for row in by_subject
        ]
        message = (
            f"{class_obj.display_name if class_obj else class_id} — weekly attendance "
            f"{week_start} to {today}:\n"
            f"Overall: {totals['present']}/{totals['total']} present ({pct}%), "
            f"{totals['absent']} absent, {totals['on_leave']} on leave\n"
            + "\n".join(subject_lines)
        )
        for hod in hods:
            notify(
                recipient=hod,
                title=f"Weekly attendance report — {class_obj.display_name if class_obj else class_id} "
                f"({week_start} – {today})",
                message=message,
                notification_type=Notification.NotificationType.ATTENDANCE,
                department_class=class_id,
            )

    orphans = qs.filter(lecture__academic_class__isnull=True)
    orphan_totals = orphans.aggregate(
        total=Count("id"),
        present=Count("id", filter=Q(status=AttendanceRecord.Status.PRESENT)),
    )
    first_hod = hods.first()
    if first_hod:
        notify(
            recipient=first_hod,
            title=f"Weekly attendance report ({week_start} – {today})",
            message=(
                f"Records not linked to a class unit: "
                f"{orphan_totals['total']} (present {orphan_totals['present']})."
            ),
            notification_type=Notification.NotificationType.ATTENDANCE,
        )


@shared_task(name="attendance.celery_tasks.send_end_of_day_attendance_status")
def send_end_of_day_attendance_status() -> int:
    """
    Automation 12 — Daily at 17:00 IST (end of day).
    Notifies the HOD of lectures whose attendance is still pending or
    partially submitted, so nothing silently becomes absent.
    """
    from django.utils import timezone

    from accounts.models import User
    from attendance.models import AttendanceRecord, AttendanceRoster
    from lectures.models import Lecture
    from notifications.helpers import notify
    from notifications.models import Notification

    today = timezone.localdate()
    lectures_today = Lecture.objects.filter(date=today).exclude(
        status=Lecture.Status.CANCELLED
    )
    hods = list(User.objects.filter(role=User.Role.HOD, is_active=True))
    if not hods:
        return 0

    pending_lines = []
    for lec in lectures_today.select_related("subject", "assigned_faculty"):
        total_roster = AttendanceRoster.objects.filter(
            department=lec.department, semester=lec.semester, section=lec.section, is_active=True
        ).count()
        marked = AttendanceRecord.objects.filter(lecture=lec).count()
        correction = AttendanceRecord.objects.filter(
            lecture=lec, status=AttendanceRecord.Status.CORRECTION_REQUESTED
        ).count()
        if marked < total_roster or correction:
            pending_lines.append(
                f"• {lec.subject.code} (Sec {lec.section}) — {marked}/{total_roster} marked"
                + (f", {correction} correction(s) pending" if correction else "")
            )

    if not pending_lines:
        return 0

    for hod in hods:
        notify(
            recipient=hod,
            title=f"End-of-day attendance status — {today.strftime('%d %b %Y')}",
            message="Lectures still needing attention:\n" + "\n".join(pending_lines),
            notification_type=Notification.NotificationType.ATTENDANCE,
        )
    logger.info("End-of-day attendance status sent to %d HOD(s).", len(hods))
    return len(hods)