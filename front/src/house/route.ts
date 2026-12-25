import { useSyncExternalStore } from "react";
import { publicBasePath } from "../utils/publicBase";

/*
 * The house stands at `<base>/house` of the same host and session. The open room is the hash, so the
 * page needs nothing from the server and the browser's Back button leads out of the room.
 */

/** `/loom` was the address of the interface that stood here before. */
const PAGE = /\/(?:house|loom)\/?$/;

/** Any address ending in `/house`, unless that is the name of the node the host is published under. */
export function isHousePath(pathname: string) {
  const base = publicBasePath();
  return PAGE.test(pathname) && !(base && pathname.replace(/\/$/, "").endsWith(base));
}

/** The classic interface of the same host. */
export function classicUrl(pathname = window.location.pathname) {
  return pathname.replace(PAGE, "/");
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

/** The page without a room: another entry in the history of the browser, or instead of the present one. */
function front(how: "pushState" | "replaceState") {
  window.history[how](null, "", window.location.pathname + window.location.search);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}
export const leaveRoom = () => front("pushState");
/** There is no such room. Its address goes, or the Back button would lead to it again and again. */
export const dropRoom = () => front("replaceState");

function subscribe(listener: () => void) {
  window.addEventListener("hashchange", listener);
  window.addEventListener("popstate", listener);
  return () => {
    window.removeEventListener("hashchange", listener);
    window.removeEventListener("popstate", listener);
  };
}

/** Alias of the open room, or an empty string in front of the house. */
export function useRoomAlias() {
  return useSyncExternalStore(subscribe, readRoom);
}
