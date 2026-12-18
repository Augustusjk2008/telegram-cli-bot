export const INVITE_QUERY_PARAM = "invite";

type LocationLike = Pick<Location, "origin" | "pathname" | "hostname">;

/** Whether the page is open on this machine's loopback address, where links are useless to others. */
export function isLoopbackLocation(location: Pick<Location, "hostname"> = window.location): boolean {
  const host = location.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  return host === "localhost" || host === "::1" || /^127\./.test(host);
}

/**
 * Sign-up link for an invite code: the current page path (keeping any deployment
 * prefix such as `/node/<id>/`) with only the `invite` query parameter. On a
 * loopback page, a known public entry URL is used instead.
 */
export function buildInviteLink(code: string, location: LocationLike = window.location, publicUrl = ""): string {
  let url = new URL(location.pathname || "/", location.origin);
  if (publicUrl && isLoopbackLocation(location)) {
    try {
      const entry = new URL(publicUrl);
      url = new URL(entry.pathname || "/", entry.origin);
    } catch {
      // Keep the current page when the public URL is malformed.
    }
  }
  url.searchParams.set(INVITE_QUERY_PARAM, code);
  return url.toString();
}

/** The invite code carried by the page URL, or an empty string. */
export function readInviteCodeFromLocation(): string {
  if (typeof window === "undefined") return "";
  try {
    return (new URLSearchParams(window.location.search).get(INVITE_QUERY_PARAM) || "").trim();
  } catch {
    return "";
  }
}

/** Removes the `invite` parameter from the address bar, keeping the rest of the URL. */
export function clearInviteCodeFromLocation(): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (!url.searchParams.has(INVITE_QUERY_PARAM)) return;
  url.searchParams.delete(INVITE_QUERY_PARAM);
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}
