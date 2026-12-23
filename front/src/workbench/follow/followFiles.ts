import type { FileReadOptions } from "../../services/types";
import type { WebBotClient } from "../../services/webBotClient";
import { absoluteWorkspacePath, workspaceRelativePath } from "../../services/workspacePath";
import { FILE_PREVIEW_FULL_READ_LIMIT_BYTES, isRasterImagePath } from "../../utils/filePreview";
import { isAbsolutePathInput } from "../../utils/pathInput";
import type { FollowedFile } from "./followPlayer";

/** Where the agent works, and what of it the editor can open. */
export type FollowWorkspace = {
  alias: string;
  root: string;
  /** Where its commands start. */
  start: string;
  windows: boolean;
  remote: boolean;
  /** Files outside the workspace can be opened by their absolute path. */
  external: boolean;
  /** Files that are open. Windows names one file in many ways. */
  openPaths: readonly string[];
};

/** The path the editor uses for a file an agent named from `folder`, or `null` for one it cannot open. */
export function resolveFollowPath({ root, start, windows, external, openPaths }: FollowWorkspace, path: string, folder: string) {
  const from = folder ? absoluteWorkspacePath(folder, start, windows) : start;
  if (!from || !root) return null;
  const found = workspaceRelativePath(path, from, root, windows) ?? (external ? absoluteWorkspacePath(path, from, windows) : null);
  if (!windows || !found) return found;
  return openPaths.find((open) => open.replace(/\\/g, "/").toLowerCase() === found.toLowerCase()) ?? found;
}

/**
 * Reads a text file as it is on the host, or `null` when it is no text, too long or gone. `checked`
 * leaves out the first look at its size and type.
 */
export async function readFollowedFile(
  client: WebBotClient,
  { alias, remote }: FollowWorkspace,
  path: string,
  checked: boolean,
): Promise<FollowedFile | null> {
  if (isRasterImagePath(path)) return null;
  // Whatever folder is being browsed, the path starts at the workspace.
  const options: FileReadOptions | undefined = remote || isAbsolutePathInput(path) ? undefined : { workspaceRelative: true };
  const tooLong = (size: number | undefined) => size !== undefined && size > FILE_PREVIEW_FULL_READ_LIMIT_BYTES;
  try {
    // The start of a file comes with rebuilt line ends, so it only serves as the check.
    if (!checked && tooLong((await client.readFile(alias, path, options)).fileSizeBytes)) return null;
    const file = await client.readFileFull(alias, path, options);
    if (tooLong(file.fileSizeBytes)) return null;
    return { path, text: file.content, lastModifiedNs: file.lastModifiedNs, encoding: file.encoding };
  } catch {
    return null;
  }
}
