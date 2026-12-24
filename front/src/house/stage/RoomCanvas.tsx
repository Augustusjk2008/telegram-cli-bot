import { useEffect, useLayoutEffect, useMemo, useRef, type CSSProperties } from "react";
import { wear } from "../girls/cast";
import type { Palette } from "./palette";
import { FLOOR, HEIGHT, RoomScene, type RoomState } from "./scene";
import { ASLEEP, CALM, LIVELY, RESTING, type Moving, type Theatre } from "./theatre";

/** How a pane is shown: units across, and CSS pixels to a unit. */
export type Frame = { width: number; unit: number; dpr: number };

/** Height of the picture in units, from the floor to where a raised sign ends. */
export const TALL = HEIGHT + FLOOR;
/** Letters are never smaller than this many CSS pixels: Chinese ones could not be read. */
const LETTER = 10;
/** What moves by less than this many pixels of the screen is not drawn again. */
const LEAST = 0.8;

/** The size of the picture, in whole pixels of the screen. */
export function frameSize({ width, unit, dpr }: Frame) {
  const pixel = unit * dpr;
  return { across: Math.round(width * pixel), down: Math.round(TALL * pixel) };
}

/** One pane with everybody in it, who all move by the clock of the `theatre`. */
export function RoomCanvas({ state, place, frame, palette, theatre, still, style, onDraw }: {
  state: RoomState;
  /** Number of the agent; clothes and ways go by it. */
  place: number;
  frame: Frame;
  palette: Palette;
  theatre: Theatre;
  /** Nothing moves; every change is a new picture. */
  still: boolean;
  style?: CSSProperties;
  /** Follows people whose words are shown beside the picture. */
  onDraw?: (scene: RoomScene) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const { width, unit, dpr } = frame;
  const { across, down } = frameSize(frame);
  const pixel = unit * dpr;
  // A still picture begins anew with every state, which puts everybody where they belong.
  const scene = useMemo(() => new RoomScene(width, Math.max(5.2, LETTER / unit), place), [place, still ? state : null, unit, width]);
  const report = useRef(onDraw);
  report.current = onDraw;

  const paint = useMemo(() => () => {
    const c = canvas.current?.getContext("2d");
    if (!c) return;
    c.setTransform(pixel, 0, 0, pixel, 0, HEIGHT * pixel);
    scene.draw(c, palette, pixel);
    report.current?.(scene);
  }, [palette, pixel, scene]);
  const latest = useRef(paint);
  latest.current = paint;

  const move = useRef<Moving | null>(null);
  useLayoutEffect(() => {
    scene.show(state);
    if (move.current) theatre.wake(move.current);
    let here = true;
    // Until her picture has arrived a girl is not there yet; everything else already is.
    for (const id of scene.cast) void wear(id).then(() => { if (here) latest.current(); }, () => undefined);
    return () => { here = false; };
  }, [scene, state, theatre]);

  useLayoutEffect(paint, [across, down, paint]);

  useEffect(() => {
    if (still) return;
    let seen = true;
    const observer = new IntersectionObserver(([entry]) => {
      seen = entry.isIntersecting;
      if (seen) theatre.wake(part);
    });
    const part: Moving = (dt) => {
      if (!seen) return ASLEEP * 4;
      const moved = scene.update(dt, LEAST / pixel);
      if (moved) paint();
      return scene.lively ? LIVELY : scene.asleep ? ASLEEP : scene.lit || moved ? CALM : RESTING;
    };
    if (canvas.current) observer.observe(canvas.current);
    move.current = part;
    const end = theatre.add(part);
    return () => {
      observer.disconnect();
      end();
    };
  }, [paint, pixel, scene, still, theatre]);

  return (
    <canvas
      ref={canvas}
      width={across}
      height={down}
      aria-hidden="true"
      style={{ display: "block", width: across / dpr, height: down / dpr, ...style }}
    />
  );
}
