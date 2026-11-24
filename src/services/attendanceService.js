import apiClient from './api';

const listData = (data) => (Array.isArray(data) ? data : data.results || []);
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

function mapHistoryRecord(record) {
  return {
    id: record.id,
    lectureId: String(record.lecture),
    rollNo: record.roster_roll_number,
    name: record.roster_name,
    status: statusToUi[record.status] || record.status,
    remarks: record.remarks,
    date: record.lecture_date,
    subjectCode: record.subject_code || '',
    subjectName: record.subject_name || '',
    section: `Section ${record.section}`,
    facultyName: record.faculty_name || '',
  };
}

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
    const params = { ...filters };
    if (params.section?.startsWith('Section ')) params.section = params.section.slice(-1);
    const { data } = await apiClient.get('/attendance/', { params });
    return listData(data).map(mapHistoryRecord);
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
