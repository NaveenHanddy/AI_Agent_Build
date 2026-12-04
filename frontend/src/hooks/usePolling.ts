import { useEffect, useRef } from "react";

/** Call `tick` every `intervalMs` while `active` is true. */
export function usePolling(tick: () => void, intervalMs: number, active: boolean): void {
  const saved = useRef(tick);
  saved.current = tick;

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => saved.current(), intervalMs);
    return () => window.clearInterval(timer);
  }, [active, intervalMs]);
}
