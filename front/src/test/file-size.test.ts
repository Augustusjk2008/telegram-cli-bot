import { expect, test } from "vitest";
import { formatFileSize } from "../utils/fileSize";

test("file sizes pick the largest unit that keeps the value at least 1", () => {
  expect(formatFileSize(512)).toBe("512 B");
  expect(formatFileSize(1536)).toBe("1.5 KB");
  expect(formatFileSize(1024 * 1024 - 1)).toBe("1 MB");
  expect(formatFileSize(5.25 * 1024 * 1024)).toBe("5.3 MB");
  expect(formatFileSize(2 * 1024 * 1024 * 1024)).toBe("2 GB");
  expect(formatFileSize(-1)).toBe("--");
});
