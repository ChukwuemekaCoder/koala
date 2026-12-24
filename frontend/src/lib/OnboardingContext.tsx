import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useSession } from "./SessionContext";
import { useLatest } from "./useLatest";
import { getStudentProfile } from "./api";

interface OnboardingContextValue {
  onboardingComplete: boolean | null; // null = unknown/loading (or failed, see profileError)
  // True only after the profile request actually failed. Distinct from
  // loading (onboardingComplete === null && !profileError): callers must
  // show a retryable error, never assume an onboarding state.
  profileError: boolean;
  retryProfile: () => void;
  setOnboardingComplete: (value: boolean) => void;
}

const OnboardingContext = createContext<OnboardingContextValue | undefined>(undefined);

export function OnboardingProvider({ children }: { children: ReactNode }) {
  const { session, userId } = useSession();
  const [onboardingComplete, setOnboardingComplete] = useState<boolean | null>(null);
  const [profileError, setProfileError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // The fetch uses whatever token is current, but must not re-run when the
  // token merely rotates (TOKEN_REFRESHED) for the same user.
  const tokenRef = useLatest(session?.access_token ?? null);

  // Re-fetch only when the user changes (sign-in, sign-out, different
  // user) or the student retries. A same-user token refresh changes
  // `session` but not `userId`, so it neither resets nor refetches.
  useEffect(() => {
    setOnboardingComplete(null);
    setProfileError(false);
    const token = tokenRef.current;
    if (!userId || !token) return;
    let cancelled = false;
    getStudentProfile(token)
      .then((profile) => {
        if (!cancelled) setOnboardingComplete(profile.onboarding_complete);
      })
      .catch(() => {
        if (!cancelled) setProfileError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [userId, attempt, tokenRef]);

  const retryProfile = useCallback(() => setAttempt((n) => n + 1), []);

  return (
    <OnboardingContext.Provider
      value={{ onboardingComplete, profileError, retryProfile, setOnboardingComplete }}
    >
      {children}
    </OnboardingContext.Provider>
  );
}

export function useOnboarding(): OnboardingContextValue {
  const ctx = useContext(OnboardingContext);
  if (!ctx) throw new Error("useOnboarding must be used within an OnboardingProvider");
  return ctx;
}
