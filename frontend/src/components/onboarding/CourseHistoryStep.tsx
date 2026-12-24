import { useEffect, useMemo, useState } from "react";
import {
  confirmProgress,
  getCourseHistory,
  type CourseHistoryEntry,
  type ProgressStatus,
} from "../../lib/api";
import { OnboardingStepHeader } from "./OnboardingStepHeader";
import { useLatest } from "../../lib/useLatest";
import { OnboardingStepLoadError, OnboardingStepSkeleton } from "./OnboardingStepLoadState";

interface CourseHistoryStepProps {
  accessToken: string;
  onComplete: () => void;
  // Unsaved tag edits are handed back on Back so they survive a
  // Back -> forward round trip within onboarding (step 3 only persists
  // on Finish; the other steps persist on Continue).
  onBack: (draftStatuses: Record<string, ProgressStatus>) => void;
  draftStatuses: Record<string, ProgressStatus> | null;
}

const CATEGORY_FILTERS: { value: "all" | CourseHistoryEntry["category"]; label: string }[] = [
  { value: "all", label: "All" },
  { value: "major", label: "Major" },
  { value: "minor", label: "Minor" },
  { value: "gen_ed", label: "Gen-ed" },
];

const CATEGORY_HEADINGS: Record<CourseHistoryEntry["category"], string> = {
  major: "Major",
  minor: "Minor",
  gen_ed: "Gen-ed",
};

export function CourseHistoryStep({
  accessToken,
  onComplete,
  onBack,
  draftStatuses,
}: CourseHistoryStepProps) {
  const [courses, setCourses] = useState<CourseHistoryEntry[]>([]);
  const [statuses, setStatuses] = useState<Record<string, ProgressStatus>>({});
  const [categoryFilter, setCategoryFilter] =
    useState<(typeof CATEGORY_FILTERS)[number]["value"]>("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  // Load effect reads the freshest token but must not re-run (and discard
  // unsaved edits) when the token rotates on a session refresh.
  const tokenRef = useLatest(accessToken);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    getCourseHistory(tokenRef.current)
      .then((res) => {
        if (cancelled) return;
        setCourses(res.courses);
        // Saved server state first, then any unsaved edits made before a
        // Back navigation on top of it.
        const saved = Object.fromEntries(res.courses.map((c) => [c.course_id, c.status]));
        const draft = Object.fromEntries(
          Object.entries(draftStatuses ?? {}).filter(([id]) => id in saved),
        );
        setStatuses({ ...saved, ...draft });
      })
      .catch(() => {
        if (!cancelled) {
          setLoadError("Couldn't load your course list — try again.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // draftStatuses is read once per mount/retry on purpose.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadAttempt, tokenRef]);

  function toggleStatus(courseId: string, tag: "done" | "in_progress") {
    setStatuses((prev) => ({
      ...prev,
      [courseId]: prev[courseId] === tag ? "not_taken" : tag,
    }));
  }

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase();
    return courses.filter((c) => {
      if (categoryFilter !== "all" && c.category !== categoryFilter) return false;
      if (!query) return true;
      return (
        c.code.toLowerCase().includes(query) || c.title.toLowerCase().includes(query)
      );
    });
  }, [courses, categoryFilter, search]);

  const grouped = useMemo(() => {
    const groups: Record<string, CourseHistoryEntry[]> = {};
    for (const course of filtered) {
      (groups[course.category] ??= []).push(course);
    }
    return groups;
  }, [filtered]);

  async function handleComplete() {
    setSaving(true);
    setError(null);
    try {
      const changed = courses
        .filter((c) => statuses[c.course_id] !== c.status)
        .map((c) => ({ course_id: c.course_id, status: statuses[c.course_id] }));
      if (changed.length > 0) {
        await confirmProgress(accessToken, changed);
      }
      onComplete();
    } catch {
      setError("Couldn't save your course history — try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <OnboardingStepHeader step={3} onBack={loading || loadError ? () => onBack(draftStatuses ?? {}) : () => onBack(statuses)} />
      {loading ? (
        <OnboardingStepSkeleton rows={6} />
      ) : loadError ? (
        <OnboardingStepLoadError
          message={loadError}
          onRetry={() => setLoadAttempt((n) => n + 1)}
        />
      ) : (
        <>
      <h1 className="onboarding-heading">Your course history</h1>
      <p className="onboarding-subtext">
        Tag anything you've already done or are currently taking. Everything else
        stays untaken.
      </p>

      <div className="category-filter-row">
        {CATEGORY_FILTERS.map((option) => (
          <button
            type="button"
            key={option.value}
            className={`pill pill--selectable ${
              categoryFilter === option.value ? "pill--selected" : ""
            }`}
            onClick={() => setCategoryFilter(option.value)}
            aria-pressed={categoryFilter === option.value}
          >
            {option.label}
          </button>
        ))}
      </div>

      <div className="search-field course-history-search">
        <input
          type="text"
          placeholder="Search courses…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <div className="course-history-list">
        {(["major", "minor", "gen_ed"] as const).map((category) => {
          const rows = grouped[category];
          if (!rows || rows.length === 0) return null;
          return (
            <div key={category}>
              <p className="course-history-group-heading">{CATEGORY_HEADINGS[category]}</p>
              {rows.map((course) => {
                const status = statuses[course.course_id] ?? "not_taken";
                return (
                  <div
                    className={`course-history-row ${
                      status === "not_taken" ? "course-history-row--untaken" : ""
                    }`}
                    key={course.course_id}
                  >
                    <div className="course-history-info">
                      <span className="course-history-code">{course.code}</span>
                      <span className="course-history-title">{course.title}</span>
                    </div>
                    <span className="course-history-credits">{course.credit_hours} cr</span>
                    <div className="two-state-tag-group">
                      <button
                        type="button"
                        className={`two-state-tag ${
                          status === "done" ? "two-state-tag--done-active" : ""
                        }`}
                        onClick={() => toggleStatus(course.course_id, "done")}
                        aria-pressed={status === "done"}
                      >
                        Done
                      </button>
                      <button
                        type="button"
                        className={`two-state-tag ${
                          status === "in_progress"
                            ? "two-state-tag--in-progress-active"
                            : ""
                        }`}
                        onClick={() => toggleStatus(course.course_id, "in_progress")}
                        aria-pressed={status === "in_progress"}
                      >
                        In progress
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>

      {error && <p className="auth-error">{error}</p>}

      <div className="onboarding-actions">
        <button
          type="button"
          className="btn-primary"
          onClick={handleComplete}
          disabled={saving}
        >
          {saving ? "Generating your schedule…" : "Finish"}
        </button>
      </div>
        </>
      )}
    </div>
  );
}
