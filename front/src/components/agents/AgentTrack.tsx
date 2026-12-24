/** A line that is laid as far as something has got; a train runs on it while nobody can tell how far that is. */
export function AgentTrack({ share, label }: { share: number | null; /** Names the progress; without one it is decoration. */ label?: string }) {
  const percent = share === null ? null : Math.round(share * 1000) / 10;
  // Everything has arrived; nobody can tell how long unpacking and trying it takes.
  const laid = Boolean(label) && percent === 100;
  return (
    <span
      className="agent-track"
      data-train={percent === null ? "alone" : laid ? "laid" : undefined}
      {...(label
        ? { role: "progressbar", "aria-label": label, "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": laid ? undefined : percent ?? undefined }
        : { "aria-hidden": true })}
    >
      <i style={{ transform: `translateX(${(percent ?? 0) - 100}%)` }} />
    </span>
  );
}
