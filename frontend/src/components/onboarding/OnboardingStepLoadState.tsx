// Shared loading / load-error body for the three onboarding steps.
// Loading and error are deliberately separate components: the skeleton
// shows during a normal fetch, the error panel only after a request
// actually failed (DESIGN.md "Loading skeleton" rule).

export function OnboardingStepSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div role="status" aria-live="polite" aria-label="Loading your saved selections">
      <div className="skeleton-block onboarding-skeleton-heading" />
      <div className="skeleton-block onboarding-skeleton-subtext" />
      {Array.from({ length: rows }).map((_, i) => (
        <div className="skeleton-block onboarding-skeleton-row" key={i} />
      ))}
    </div>
  );
}

interface OnboardingStepLoadErrorProps {
  message: string;
  onRetry: () => void;
}

export function OnboardingStepLoadError({ message, onRetry }: OnboardingStepLoadErrorProps) {
  return (
    <div role="alert">
      <p className="auth-error">{message}</p>
      <div className="onboarding-actions">
        <button type="button" className="btn-primary" onClick={onRetry}>
          Try again
        </button>
      </div>
    </div>
  );
}
