import { IconLock } from "@tabler/icons-react";
import { EmptyState } from "./EmptyState";
import type { Semester, ScheduleCourse } from "../../lib/api";

const DAYS = ["M", "T", "W", "R", "F"] as const;
const DAY_LABELS: Record<string, string> = {
  M: "Mon",
  T: "Tue",
  W: "Wed",
  R: "Thu",
  F: "Fri",
};

// Covers the seed catalog's 9:00-14:15 range with room on both sides —
// wide enough for any realistic weekday course time.
const GRID_START_MIN = 8 * 60;
const GRID_END_MIN = 18 * 60;
const GRID_RANGE_MIN = GRID_END_MIN - GRID_START_MIN;

function timeToMinutes(isoTime: string): number {
  const [h, m] = isoTime.split(":").map(Number);
  return h * 60 + m;
}

function blockColorClass(course: ScheduleCourse): string {
  if (course.is_flagged || course.is_locked) return "calendar-block--attention";
  if (course.category === "major") return "calendar-block--success";
  return "calendar-block--other";
}

interface SemesterCalendarGridProps {
  semester: Semester;
  onCourseClick?: (course: ScheduleCourse) => void;
}

export function SemesterCalendarGrid({ semester, onCourseClick }: SemesterCalendarGridProps) {
  if (semester.courses.length === 0) {
    return (
      <div className="calendar-grid-wrap">
        {semester.feasible === false ? (
          <EmptyState tone="attention" title={`Nothing planned for ${semester.term}`}>
            No valid set of courses fits this semester with the requirements and
            prerequisites still open. Use Add a course to pick one yourself.
          </EmptyState>
        ) : (
          <EmptyState title={`Nothing planned for ${semester.term}`}>
            This semester has no courses yet. Use Add a course to start it.
          </EmptyState>
        )}
      </div>
    );
  }

  return (
    <div className="calendar-grid-wrap">
      {semester.is_flagged && semester.flag_reason && (
        <p className="calendar-grid-caption">{semester.flag_reason}</p>
      )}

      <div className="calendar-grid">
        <div className="calendar-grid-days">
          {DAYS.map((day) => (
            <div className="calendar-grid-day-label" key={day}>
              {DAY_LABELS[day]}
            </div>
          ))}
        </div>

        <div className="calendar-grid-body">
          {DAYS.map((day) => (
            <div className="calendar-grid-day-col" key={day}>
              {semester.courses.flatMap((course) =>
                course.meetings
                  .map((meeting, meetingIndex) => ({ meeting, meetingIndex }))
                  .filter(({ meeting }) => meeting.days.includes(day))
                  .map(({ meeting, meetingIndex }) => {
                    const startMin = timeToMinutes(meeting.start_time);
                    const endMin = timeToMinutes(meeting.end_time);
                    const top = ((startMin - GRID_START_MIN) / GRID_RANGE_MIN) * 100;
                    const height = ((endMin - startMin) / GRID_RANGE_MIN) * 100;
                    return (
                      <button
                        type="button"
                        key={`${course.course_id}-${meetingIndex}-${day}`}
                        className={`calendar-block ${blockColorClass(course)}`}
                        style={{
                          top: `${top}%`,
                          height: `${Math.max(height, 4)}%`,
                        }}
                        title={`${course.title} — ${meeting.start_time.slice(0, 5)}–${meeting.end_time.slice(0, 5)}`}
                        onClick={() => onCourseClick?.(course)}
                      >
                        {course.is_locked && <IconLock size={12} stroke={2} />}
                        <span>{course.code}</span>
                      </button>
                    );
                  }),
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
