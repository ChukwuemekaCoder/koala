import { Navigate, Outlet } from "react-router-dom";
import { useSession } from "./SessionContext";
import { useOnboarding } from "./OnboardingContext";
import { OnboardingStepLoadError } from "../components/onboarding/OnboardingStepLoadState";

// Shown when the profile request failed. Deliberately not a redirect and
// not "onboarding complete": we don't know the student's state, so the only
// honest options are a retry or staying here.
function ProfileLoadError() {
  const { retryProfile } = useOnboarding();
  return (
    <div className="onboarding-page">
      <div className="card onboarding-card">
        <p className="onboarding-wordmark">koala</p>
        <OnboardingStepLoadError
          message="Couldn't load your account — try again."
          onRetry={retryProfile}
        />
      </div>
    </div>
  );
}

// Wraps /onboarding, /dashboard, /notifications. Renders nothing (blank,
// matching the pre-router loading placeholder) until both session and
// onboarding status are resolved.
export function RequireSession() {
  const { session, loadingSession } = useSession();
  const { onboardingComplete, profileError } = useOnboarding();

  if (loadingSession) return <div className="auth-page" />;
  if (!session) return <Navigate to="/auth" replace />;
  if (profileError) return <ProfileLoadError />;
  if (onboardingComplete === null) return <div className="auth-page" />; // still fetching profile

  return <Outlet />;
}

// Wraps /dashboard and /notifications specifically: session is already
// guaranteed by the parent RequireSession route; this just adds the
// "must be onboarded" condition.
export function RequireOnboarded() {
  const { onboardingComplete } = useOnboarding();
  // Only reachable under RequireSession, which has already resolved
  // onboardingComplete (null and error never get this far).
  if (!onboardingComplete) return <Navigate to="/onboarding" replace />;
  return <Outlet />;
}

// Wraps /onboarding specifically: bounce to /dashboard if already done,
// so a completed onboarding can't be re-entered via URL.
export function RedirectIfOnboarded() {
  const { onboardingComplete } = useOnboarding();
  if (onboardingComplete) return <Navigate to="/dashboard" replace />;
  return <Outlet />;
}

// Wraps / and /auth: a logged-in user shouldn't see marketing/auth again.
export function RedirectIfAuthed() {
  const { session, loadingSession } = useSession();
  const { onboardingComplete, profileError } = useOnboarding();

  if (loadingSession) return <div className="auth-page" />;
  if (session) {
    if (profileError) return <ProfileLoadError />;
    if (onboardingComplete === null) return <div className="auth-page" />;
    return <Navigate to={onboardingComplete ? "/dashboard" : "/onboarding"} replace />;
  }
  return <Outlet />;
}
