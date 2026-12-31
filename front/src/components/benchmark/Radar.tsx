import { useTween } from "./motion";

type Side = { values: number[] };
type Props = {
  label: string;
  axes: { id: string; name: string }[];
  /** In percent. `open` marks what is not known completely. */
  own: Side & { open: boolean[] };
  rival: Side | null;
  /** The axis under the pointer, here or in the table beside it. */
  hot: string;
};

const [WIDTH, HEIGHT] = [470, 390];
const [X, Y, RADIUS] = [WIDTH / 2, 196, 138];
const LEVELS = [0, 1, 2, 3, 4];

/** What two models can do, as two outlines over the same axes. */
export function Radar({ label, axes, own, rival, hot }: Props) {
  const count = axes.length;
  // The centre rises with the weakest value, so that close models can be told apart. The rings carry their numbers.
  const low = Math.max(0, Math.floor((Math.min(...own.values, ...(rival?.values || [])) - 8) / 20) * 20);
  const goal = [low, ...own.values, ...(rival?.values || own.values)];
  const [floor, ...values] = useTween(goal, goal.map(() => low));

  const at = (index: number, radius: number) => {
    const angle = (index * 2 * Math.PI) / count - Math.PI / 2;
    return [X + radius * Math.cos(angle), Y + radius * Math.sin(angle)];
  };
  const outline = (radius: (index: number) => number) => axes.map((_, index) => at(index, radius(index)).map((value) => value.toFixed(1)).join()).join(" ");
  const far = (value: number) => (RADIUS * Math.max(0, value - floor)) / (100 - floor);
  return (
    <svg className="ladder-radar" role="img" aria-label={label} viewBox={`0 0 ${WIDTH} ${HEIGHT}`}>
      {LEVELS.slice(1).map((level) => <polygon key={level} className="ladder-ring" points={outline(() => (RADIUS * level) / 4)} />)}
      {axes.map(({ id }, index) => {
        const [x, y] = at(index, RADIUS);
        return <line key={id} className="ladder-ring" x1={X} y1={Y} x2={x} y2={y} />;
      })}
      {LEVELS.map((level) => (
        <text key={level} className="ladder-level" x={X + 5} y={Y - (RADIUS * level) / 4 + (level ? 11 : 4)}>{Math.round(floor + ((100 - floor) * level) / 4)}</text>
      ))}
      {rival ? <polygon className="ladder-rival" points={outline((index) => far(values[count + index]))} /> : null}
      <polygon className="ladder-own" points={outline((index) => far(values[index]))} />
      {axes.map(({ id, name }, index) => {
        const [x, y] = at(index, far(values[index]));
        const [nameX, nameY] = at(index, RADIUS + 20);
        const side = Math.sign(Math.round((nameX - X) / 40));
        return (
          <g key={id} data-area={id} data-hot={hot === id || undefined}>
            <circle cx={x} cy={y} r="4.5" data-open={own.open[index] || undefined} />
            <text x={nameX} y={nameY + 4.5} textAnchor={side ? (side > 0 ? "start" : "end") : "middle"}>{name}</text>
          </g>
        );
      })}
    </svg>
  );
}
