const FILE_SIZE_UNITS = ["KB", "MB", "GB", "TB", "PB"];

export function formatFileSize(value: number) {
  if (!Number.isFinite(value) || value < 0) {
    return "--";
  }
  if (value < 1024) {
    return `${Math.floor(value)} B`;
  }

  let scaled = value / 1024;
  let unitIndex = 0;
  // Compare the rounded value so 1023.96 KB is shown as 1 MB, not 1024 KB.
  while (Number(scaled.toFixed(1)) >= 1024 && unitIndex < FILE_SIZE_UNITS.length - 1) {
    scaled /= 1024;
    unitIndex += 1;
  }
  return `${Number(scaled.toFixed(1))} ${FILE_SIZE_UNITS[unitIndex]}`;
}
