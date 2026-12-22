import { useSyncExternalStore } from "react";
import { publicBasePath } from "../utils/publicBase";

/*
 * The loom lives at `<base>/loom` of the same host and session. The open room is the hash, so the
 * page needs nothing from the server and the browser's Back button leads to the wall.
 */

/** Any address ending in `/loom`, unless that is the name of the node the host is published under. */
export function isLoomPath(pathname: string) {
  const page = pathname.replace(/\/$/, "");
  const base = publicBasePath();
  return page.endsWith("/loom") && !(base && page.endsWith(base));
}

/** The classic interface of the same host. */
export function classicUrl(pathname = window.location.pathname) {
  return pathname.replace(/\/loom\/?$/, "/");
}

function readRoom() {
  try {
    return decodeURIComponent(window.location.hash.slice(1));
  } catch {
    return "";
  }
}

export function openRoom(alias: string) {
  window.location.hash = encodeURIComponent(alias);
}

export function openWall() {
  window.history.pushState(null, "", window.location.pathname + window.location.search);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

function subscribe(listener: () => void) {
  window.addEventListener("hashchange", listener);
  window.addEventListener("popstate", listener);
  return () => {
    window.removeEventListener("hashchange", listener);
    window.removeEventListener("popstate", listener);
  };
}

/** Alias of the open room, or an empty string on the wall. */
export function useRoomAlias() {
  return useSyncExternalStore(subscribe, readRoom);
}
