import { useCallback, useLayoutEffect, useRef } from "react";
import { frameSize, type Frame } from "./stage/RoomCanvas";
import { HEIGHT, type RoomScene } from "./stage/scene";
import type { Line } from "./words";

export function LineText({ line: { tone, verb, subject, lines } }: { line: Line }) {
  return (
    <span className="house-line" data-tone={tone}>
      <b>{verb}</b>
      {subject ? <span>{subject}</span> : null}
      {lines ? <small>{lines.added ? <ins>+{lines.added}</ins> : null}{lines.removed ? <del>−{lines.removed}</del> : null}</small> : null}
    </span>
  );
}

/** Space between a bubble and the edge of the picture, and between its tail and a head. */
const EDGE = 5;
const ABOVE = 10;

/** Makes the bubble as narrow as its text allows, in no more lines than the stylesheet shows. */
function wrap(element: HTMLElement, most: number, lines: number) {
  const { style } = element;
  style.width = "max-content";
  style.whiteSpace = "nowrap";
  const whole = element.offsetWidth;
  style.whiteSpace = "";
  // Lines never come out quite even, so each gets the space of another letter or two.
  const wanted = whole <= most ? whole : whole / Math.min(lines, Math.ceil(whole / most)) * 1.04 + 18;
  style.width = `${Math.ceil(Math.min(most, wanted))}px`;
}

/** A sentence over the head of whoever says it; `follow` goes to the picture, which knows where that is. */
export function useRemark({ remark, speaker, frame, most, lines }: {
  remark: string;
  speaker: string;
  frame: Frame;
  /** Width in CSS pixels that the bubble may take, and how many lines. */
  most: number;
  lines: number;
}) {
  const bubble = useRef<HTMLSpanElement>(null);
  const scene = useRef<RoomScene | null>(null);
  const size = useRef({ width: 0, height: 0 });
  const { unit, dpr } = frame;
  const width = frameSize(frame).across / dpr;

  const place = useCallback(() => {
    const element = bubble.current;
    if (!element) return;
    const head = scene.current?.headOf(speaker);
    element.hidden = !head;
    if (!head) return;
    const x = head[0] * unit;
    const most = width - size.current.width - EDGE;
    let left = Math.max(EDGE, Math.min(most, x - size.current.width * 0.32));
    // It makes way for a window that opens, if there is room beside it.
    const open = scene.current?.windowOf(speaker);
    if (open) {
      const [from, to] = [open.x * unit, (open.x + open.w) * unit];
      const beside = x < from ? Math.min(left, from - EDGE - size.current.width) : x > to ? Math.max(left, to + EDGE) : left;
      if (beside >= EDGE && beside <= most) left += (beside - left) * open.open;
    }
    const top = Math.max(EDGE, (head[1] + HEIGHT) * unit - ABOVE - size.current.height);
    element.style.transform = `translate(${left.toFixed(1)}px, ${top.toFixed(1)}px)`;
    element.style.setProperty("--house-tail", `${Math.max(10, Math.min(size.current.width - 10, x - left)).toFixed(1)}px`);
  }, [speaker, unit, width]);

  const follow = useCallback((next: RoomScene) => {
    scene.current = next;
    place();
  }, [place]);

  useLayoutEffect(() => {
    if (!bubble.current) return;
    bubble.current.hidden = false;
    wrap(bubble.current, Math.min(most, width - EDGE * 2), lines);
    size.current = { width: bubble.current.offsetWidth, height: bubble.current.offsetHeight };
    place();
  }, [lines, most, place, remark, width]);

  return { follow, bubble: remark ? <span ref={bubble} className="house-remark"><span>{remark}</span></span> : null };
}
