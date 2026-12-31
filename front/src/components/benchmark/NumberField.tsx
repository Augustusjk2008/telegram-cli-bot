/** How many questions a run can ask at the same time. */
export const CONCURRENCY = [1, 2, 3, 4];

export function NumberField({ label, value, options, onChange }: { label: string; value: number; options: number[]; onChange: (value: number) => void }) {
  return (
    <label className="bench-field">
      <span>{label}</span>
      <select className="bench-control" value={value} onChange={(event) => onChange(Number(event.target.value))}>
        {[...new Set([...options, value])].sort((left, right) => left - right).map((item) => <option key={item} value={item}>{item}</option>)}
      </select>
    </label>
  );
}
