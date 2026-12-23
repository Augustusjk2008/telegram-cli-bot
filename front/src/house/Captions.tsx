import { useCallback, useLayoutEffect, useRef } from "react";
import { ROOM_HEIGHT } from "./stage/plan";
import { frameSize, type Frame } from "./stage/RoomCanvas";
import type { RoomScene } from "./stage/scene";
import type { Line } from "./words";

export function LineText({ line }: { line: Line }) {
  return (
    <span className="house-line" data-tone={line.tone}>
      <b>{line.verb}</b>
      {line.subject ? <span>{line.subject}</span> : null}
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
  const { unit, crop, dpr } = frame;
  const width = frameSize(frame).across / dpr;

  const place = useCallback(() => {
    const element = bubble.current;
    if (!element) return;
    const head = scene.current?.headOf(speaker);
    element.hidden = !head;
    if (!head) return;
    const x = head.x * unit;
    const left = Math.max(EDGE, Math.min(width - size.current.width - EDGE, x - size.current.width * 0.32));
    const top = Math.max(EDGE, (head.y + ROOM_HEIGHT - crop) * unit - ABOVE - size.current.height);
    element.style.transform = `translate(${left.toFixed(1)}px, ${top.toFixed(1)}px)`;
    element.style.setProperty("--house-tail", `${Math.max(10, Math.min(size.current.width - 10, x - left)).toFixed(1)}px`);
  }, [crop, speaker, unit, width]);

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
