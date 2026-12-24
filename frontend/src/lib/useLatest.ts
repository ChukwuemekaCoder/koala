import { useLayoutEffect, useRef, type RefObject } from "react";

// Always-current ref to a value. Lets an effect use the freshest value
// (e.g. an access token that Supabase rotates every hour) without listing
// it as a dependency, so a rotation doesn't re-run the effect.
export function useLatest<T>(value: T): RefObject<T> {
  const ref = useRef(value);
  useLayoutEffect(() => {
    ref.current = value;
  }, [value]);
  return ref;
}
