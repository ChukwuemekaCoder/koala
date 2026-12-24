import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  getFullPlan,
  getProjection,
  getStudentProfile,
  optimizeSchedule,
  type Projection,
  type ScheduleCourse,
  type Semester,
  type StudentProfile,
} from "../../lib/api";
import { SemesterTimeline, type SemesterNode } from "../SemesterTimeline";
import { AppHeader } from "./AppHeader";
import { MetricCards } from "./MetricCards";
import { SemesterOutlookRow } from "./SemesterOutlookRow";
import { SemesterCalendarGrid } from "./SemesterCalendarGrid";
import { CourseOverrideModal } from "./CourseOverrideModal";
import { AddCourseModal } from "./AddCourseModal";
import { DashboardSkeleton } from "./DashboardSkeleton";
import { TutorialOverlay } from "./TutorialOverlay";
import { EmptyState } from "./EmptyState";

// What the solver told us when it could not plan every remaining requirement.
// Only POST /schedule/optimize and /schedule/override report this (the
// `graduated` flag); GET /schedule/me/plan does not.
type PlanIssue = { kind: "cap" } | { kind: "stuck"; term: string };

// Reasons the dashboard has no plan to show, as opposed to a failed request.
type NoPlanReason = "needs_programs" | "nothing_to_plan";

function derivePlanIssue(result: { graduated: boolean; semesters: Semester[] }): PlanIssue | null {
  if (result.graduated) return null;
  const last = result.semesters[result.semesters.length - 1];
  if (last && last.feasible === false) return { kind: "stuck", term: last.term };
  return { kind: "cap" };
}

function unplannedSemester(term: string): Semester {
  return {
    term,
    total_credits: 0,
    is_flagged: false,
    flag_reason: null,
    courses: [],
    feasible: false,
  };
}

interface DashboardProps {
  accessToken: string;
  onSignOut: () => void;
  onNotificationsClick: () => void;
}

export function Dashboard({ accessToken, onSignOut, onNotificationsClick }: DashboardProps) {
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [semesters, setSemesters] = useState<Semester[]>([]);
  const [projection, setProjection] = useState<Projection | null>(null);
  const [expandedTerm, setExpandedTerm] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [overrideCourse, setOverrideCourse] = useState<ScheduleCourse | null>(null);
  const [addCourseOpen, setAddCourseOpen] = useState(false);
  const [showSwapHint, setShowSwapHint] = useState(false);
  const [showTutorial, setShowTutorial] = useState(false);
  const [noPlanReason, setNoPlanReason] = useState<NoPlanReason | null>(null);
  const [planIssue, setPlanIssue] = useState<PlanIssue | null>(null);
  const [rebuilding, setRebuilding] = useState(false);
  const [rebuildError, setRebuildError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const refreshPlan = useCallback(
    async (issue: PlanIssue | null) => {
      const [plan, proj] = await Promise.all([
        getFullPlan(accessToken),
        getProjection(accessToken),
      ]);
      // An unplannable semester has no persisted rows, so GET /schedule/me/plan
      // omits it. Keep it visible so the student can see where planning stopped.
      const planned = plan.semesters;
      const withStuck =
        issue?.kind === "stuck" && !planned.some((s) => s.term === issue.term)
          ? [...planned, unplannedSemester(issue.term)]
          : planned;
      setSemesters(withStuck);
      setProjection(proj);
      setPlanIssue(issue);
    },
    [accessToken],
  );

  async function handleEdited(result: { graduated: boolean; semesters: Semester[] }) {
    try {
      await refreshPlan(derivePlanIssue(result));
    } catch {
      setError("Couldn't load your schedule — try refreshing the page.");
    }
  }

  async function handleRebuild() {
    setRebuilding(true);
    setRebuildError(null);
    try {
      const result = await optimizeSchedule(accessToken);
      const proj = await getProjection(accessToken);
      setSemesters(result.semesters);
      setProjection(proj);
      setPlanIssue(derivePlanIssue(result));
      setExpandedTerm(result.semesters[0]?.term ?? null);
    } catch {
      setRebuildError("Couldn't rebuild your schedule — try again.");
    } finally {
      setRebuilding(false);
    }
  }

  function handleCheckAgain() {
    setError(null);
    setLoading(true);
    setReloadKey((k) => k + 1);
  }

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [studentProfile, plan] = await Promise.all([
          getStudentProfile(accessToken),
          getFullPlan(accessToken),
        ]);

        let planSemesters = plan.semesters;
        let reason: NoPlanReason | null = null;
        let issue: PlanIssue | null = null;
        if (planSemesters.length === 0) {
          try {
            const optimized = await optimizeSchedule(accessToken);
            planSemesters = optimized.semesters;
            issue = derivePlanIssue(optimized);
            if (planSemesters.length === 0) reason = "nothing_to_plan";
          } catch (err) {
            // 422 means no declared programs: an empty state, not a failure.
            if (err instanceof ApiError && err.status === 422) {
              reason = "needs_programs";
            } else {
              throw err;
            }
          }
        }

        const proj = await getProjection(accessToken);

        if (cancelled) return;
        setProfile(studentProfile);
        setSemesters(planSemesters);
        setProjection(proj);
        setNoPlanReason(reason);
        setPlanIssue(issue);
        setError(null);
        setExpandedTerm(planSemesters[0]?.term ?? null);
        setShowTutorial(!studentProfile.has_completed_tutorial);
      } catch {
        if (!cancelled) {
          setError("Couldn't load your schedule — try refreshing the page.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [accessToken, reloadKey]);

  if (loading) {
    return <DashboardSkeleton />;
  }

  if (error || !profile || !projection) {
    return (
      <div className="dashboard-page">
        <div className="dashboard-inner">
          <p className="auth-error">{error ?? "Something went wrong."}</p>
        </div>
      </div>
    );
  }

  const currentTerm = semesters[0]?.term ?? null;
  const timelineNodes: SemesterNode[] = semesters.map((semester, index) => ({
    label: semester.term,
    status: index === 0 ? "current" : "future",
    flagged: semester.is_flagged,
  }));
  const expandedSemester =
    semesters.find((semester) => semester.term === expandedTerm) ?? null;

  return (
    <div className="dashboard-page">
      <div className="dashboard-inner">
        <AppHeader
          firstName={profile.first_name}
          lastName={profile.last_name}
          onSignOut={onSignOut}
          onNotificationsClick={onNotificationsClick}
        />

        <h1 className="dashboard-greeting">Welcome back, {profile.first_name}</h1>

        <div className="dashboard-timeline-wrap">
          {timelineNodes.length > 0 ? (
            <SemesterTimeline semesters={timelineNodes} />
          ) : noPlanReason === "needs_programs" ? (
            <EmptyState
              title="No schedule yet"
              actionLabel="Check again"
              onAction={handleCheckAgain}
            >
              koala builds your schedule from your declared majors and minors, and your
              account doesn't have one yet. Once you've declared at least one, check again.
            </EmptyState>
          ) : (
            <EmptyState
              title="Nothing left to schedule"
              actionLabel="Check again"
              onAction={handleCheckAgain}
            >
              Every course your programs require is marked done or in progress. If that
              looks wrong, correct your course history, then check again.
            </EmptyState>
          )}
        </div>

        <MetricCards projection={projection} />

        {semesters.length > 0 && (
          <>
            {planIssue && (
              <EmptyState
                tone="attention"
                title="koala couldn't plan every remaining requirement"
                actionLabel={rebuilding ? "Rebuilding…" : "Rebuild your schedule"}
                onAction={handleRebuild}
                actionDisabled={rebuilding}
              >
                {planIssue.kind === "stuck"
                  ? `No valid set of courses fits ${planIssue.term} with the requirements and prerequisites still open, so planning stopped there. Add a course to that semester or change an earlier one, then rebuild.`
                  : "Your plan reaches the 16-semester limit with requirements still unplanned. Check your course history for courses you've already taken, then rebuild."}
                {rebuildError && (
                  <span className="empty-state-error"> {rebuildError}</span>
                )}
              </EmptyState>
            )}
            <h2 className="dashboard-section-heading">Your semesters</h2>
            <SemesterOutlookRow
              semesters={semesters}
              currentTerm={currentTerm ?? ""}
              expandedTerm={expandedTerm}
              onSelect={(term) => {
                setExpandedTerm(term);
                setShowSwapHint(false);
              }}
            />

            {expandedSemester && (
              <div className="card">
                <div className="semester-detail-header">
                  <p className="semester-detail-heading">{expandedSemester.term}</p>
                  <div className="semester-detail-actions">
                    <button
                      type="button"
                      className="btn-secondary btn-small"
                      onClick={() => setAddCourseOpen(true)}
                    >
                      Add a course
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-small"
                      onClick={() => setShowSwapHint((v) => !v)}
                    >
                      Swap a course
                    </button>
                  </div>
                </div>
                {showSwapHint && (
                  <p className="semester-detail-hint">
                    Click any course below to swap or remove it.
                  </p>
                )}
                <SemesterCalendarGrid
                  semester={expandedSemester}
                  onCourseClick={setOverrideCourse}
                />
              </div>
            )}
          </>
        )}
      </div>

      {overrideCourse && expandedSemester && (
        <CourseOverrideModal
          accessToken={accessToken}
          term={expandedSemester.term}
          course={overrideCourse}
          semesterTotalCredits={expandedSemester.total_credits}
          onClose={() => setOverrideCourse(null)}
          onSaved={(result) => {
            setOverrideCourse(null);
            handleEdited(result);
          }}
        />
      )}

      {addCourseOpen && expandedSemester && (
        <AddCourseModal
          accessToken={accessToken}
          term={expandedSemester.term}
          semesterTotalCredits={expandedSemester.total_credits}
          onClose={() => setAddCourseOpen(false)}
          onSaved={(result) => {
            setAddCourseOpen(false);
            handleEdited(result);
          }}
        />
      )}

      {showTutorial && (
        <TutorialOverlay
          accessToken={accessToken}
          onDismiss={() => setShowTutorial(false)}
        />
      )}
    </div>
  );
}
