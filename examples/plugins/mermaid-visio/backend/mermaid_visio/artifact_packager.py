from __future__ import annotations

import io
import json
import zipfile

from .source_extractor import unique_filename
from .worker_runner import WorkerResult

REPORT_FILENAME = "conversion-report.json"


def package_results(results: list[WorkerResult]) -> tuple[str, bytes, str]:
    successful = [item for item in results if item.ok]
    if len(results) == 1 and len(successful) == 1:
        return successful[0].filename, successful[0].content, "application/vnd.ms-visio.drawing"

    buffer = io.BytesIO()
    report = []
    # Extraction already assigns unique names; this guard keeps any caller from
    # writing two entries that would overwrite each other when extracted.
    used = {REPORT_FILENAME.casefold()}
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for result in results:
            filename = unique_filename(result.filename, used) if result.ok else result.filename
            report.append(
                {
                    "filename": filename,
                    "ok": result.ok,
                    "warnings": list(result.warnings),
                    "error": result.error,
                }
            )
            if result.ok:
                archive.writestr(filename, result.content)
        archive.writestr(REPORT_FILENAME, json.dumps(report, ensure_ascii=False, indent=2))
    return "mermaid-visio-export.zip", buffer.getvalue(), "application/zip"
