import apiClient from './api';

const statusToUi = {
  PRESENT: 'Present',
  ABSENT: 'Absent',
  ON_LEAVE: 'On Leave',
  PENDING: 'Pending',
  CORRECTION_REQUESTED: 'Correction Requested',
};
const statusToApi = {
  Present: 'PRESENT',
  Absent: 'ABSENT',
  'On Leave': 'ON_LEAVE',
  Pending: 'PENDING',
  'Correction Requested': 'CORRECTION_REQUESTED',
};

export const attendanceService = {
  async getAttendanceForLecture(lecture) {
    // Narrowly scoped submission payload (Module 5): the backend only returns
    // this lecture's roster if the caller is the HOD or the faculty member the
    // lecture is assigned to. No section roster endpoint is used any more.
    const { data } = await apiClient.get('/attendance/lecture-roster/', {
      params: { lecture: lecture.id },
    });
    const records = data.records.map((row) => ({
      id: row.roster,
      roster: row.roster,
      recordId: row.id || null,
      rollNo: row.roll_number,
      name: row.full_name,
      section: lecture.section,
      status: statusToUi[row.status] || 'Pending',
      remarks: row.remarks || '',
      correctionReason: row.correction_reason || '',
    }));
    const presentCount = records.filter((record) => record.status === 'Present').length;
    const absentCount = records.filter((record) => record.status === 'Absent').length;
    const onLeaveCount = records.filter((record) => record.status === 'On Leave').length;
    const pendingCount = records.filter(
      (record) => record.status === 'Pending' || record.status === 'Correction Requested'
    ).length;
    return {
      lectureId: String(lecture.id),
      subjectCode: lecture.subjectCode,
      subjectName: lecture.subjectName,
      facultyName: lecture.facultyName,
      section: lecture.section,
      date: lecture.date,
      timeSlot: lecture.timeSlot,
      submissionStatus: data.session?.submission_status || 'NOT_SUBMITTED',
      correctionRequested: data.session?.correction_requested || 0,
      totalStudents: records.length,
      presentCount,
      absentCount,
      onLeaveCount,
      pendingCount,
      attendanceRate: records.length ? Number(((presentCount / records.length) * 100).toFixed(1)) : 0,
      records,
    };
  },

  async saveLectureAttendance(attendanceData) {
    const entries = attendanceData.records
      // Rows awaiting a HOD correction decision are locked — not re-submitted.
      .filter((record) => record.status !== 'Correction Requested')
      .map((record) => {
        // Unselected rows are submitted as PENDING — never silently Absent.
        const status = statusToApi[record.status] || 'PENDING';
        return {
          roster: Number(record.roster ?? record.id),
          status,
          remarks: record.remarks || '',
        };
      });
    const { data } = await apiClient.post('/attendance/bulk/', {
      lecture: Number(attendanceData.lectureId),
      entries,
    });
    return data;
  },

  async requestCorrection(recordId, reason) {
    const { data } = await apiClient.post(`/attendance/${recordId}/request-correction/`, {
      reason,
    });
    return data;
  },

  async resolveCorrection(recordId, status, remarks = '') {
    const { data } = await apiClient.post(`/attendance/${recordId}/resolve-correction/`, {
      status: statusToApi[status] || status,
      remarks,
    });
    return data;
  },

  async getAttendanceHistory(filters = {}) {
    const params = {};
    if (filters.section?.startsWith('Section ')) params.section = filters.section.slice(-1);
    // Use the aggregated per-lecture report: the raw record list is paginated
    // and returns one row per student, which produced duplicate rows and
    // blank Present/Total counts in the history table.
    const { data } = await apiClient.get('/attendance/reports/', { params });
    const rows = data.by_lecture || [];
    return rows.map((row, index) => ({
      id: `${row.lecture_id}-${index}`,
      lectureId: String(row.lecture_id),
      date: row['lecture__date'],
      subjectCode: row['lecture__subject__code'] || '',
      subjectName: row['lecture__subject__name'] || '',
      section: `Section ${row['lecture__section']}`,
      facultyName: row['lecture__assigned_faculty__full_name'] || '',
      presentCount: row.present,
      totalStudents: row.total,
      attendanceRate: row.total
        ? Number(((row.present / row.total) * 100).toFixed(1))
        : 0,
    }));
  },

  async getSectionSummary() {
    const { data } = await apiClient.get('/attendance/reports/');
    const rows = data.by_lecture || [];
    const summaryFor = (section) => {
      const lectures = rows.filter((row) => row['lecture__section'] === section);
      const present = lectures.reduce((sum, row) => sum + row.present, 0);
      const total = lectures.reduce((sum, row) => sum + row.total, 0);
      return {
        totalSessions: lectures.length,
        averageRate: total ? Number(((present / total) * 100).toFixed(1)) : 0,
      };
    };
    return {
      sectionA: summaryFor('A'),
      sectionB: summaryFor('B'),
      overallRate: data.summary?.present_percentage || 0,
    };
  },
};

export default attendanceService;
