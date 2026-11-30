import { useEffect, useState } from "react";
import { errorMessage } from "../api/refusals";
import { currentSession, subscribe, takeLinkToken, verifyLink, type Session } from "../auth/session";

/** What became of the sign-in link that opened this page, if one did. */
export type LinkArrival =
  | { status: "none" }
  | { status: "pending" }
  | { status: "accepted" }
  | { status: "refused"; message: string };

export interface SessionState {
  session: Session | null;
  link: LinkArrival;
}

// Taken before any component renders, so the token leaves the address bar at
// once. It is spent when its exchange settles: a component that mounts again
// must not use it again.
let initialToken = typeof window === "undefined" ? null : takeLinkToken();

// Exchanges under way, so that effects that run twice share one. A settled one
// is forgotten: opening the same link again asks the server again.
const exchanges = new Map<string, Promise<Session>>();

function exchange(token: string): Promise<Session> {
  let pending = exchanges.get(token);
  if (!pending) {
    pending = verifyLink(token).finally(() => {
      exchanges.delete(token);
      if (initialToken === token) initialToken = null;
    });
    exchanges.set(token, pending);
  }
  return pending;
}

export function useSession(): SessionState {
  const [session, setSession] = useState<Session | null>(currentSession);
  const [link, setLink] = useState<LinkArrival>(() => ({ status: initialToken ? "pending" : "none" }));

  useEffect(() => {
    let active = true;
    const arrive = (token: string) => {
      setLink({ status: "pending" });
      exchange(token)
        .then(() => active && setLink({ status: "accepted" }))
        .catch((error: unknown) => active && setLink({ status: "refused", message: errorMessage(error) }));
    };
    // A link opened in a tab that already shows the site changes only the
    // fragment: the page does not load again.
    const onHashChange = () => {
      const token = takeLinkToken();
      if (token) arrive(token);
    };
    const unsubscribe = subscribe((next) => active && setSession(next));
    window.addEventListener("hashchange", onHashChange);
    if (initialToken) arrive(initialToken);
    return () => {
      active = false;
      unsubscribe();
      window.removeEventListener("hashchange", onHashChange);
    };
  }, []);

  return { session, link };
}
