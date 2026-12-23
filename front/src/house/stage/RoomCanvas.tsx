import { useEffect, useLayoutEffect, useMemo, useRef, type CSSProperties } from "react";
import type { Carvings } from "../art/press";
import { INDOORS, type HouseScheme } from "../art/schemes";
import { FLOOR, ROOM_HEIGHT, type Household } from "./plan";
import { RoomScene, type RoomState } from "./scene";
import { ASLEEP, CALM, LIVELY, type Moving, type Theatre } from "./theatre";

/** How a room is shown: everything in units of the drawing but `unit`, which is CSS pixels to a unit. */
export type Frame = {
  width: number;
  /** What is cut off at the top, where there is no space for the whole height. */
  crop: number;
  unit: number;
  dpr: number;
};

/** The size of the picture, in whole device pixels. */
export function frameSize({ width, crop, unit, dpr }: Frame) {
  const pixel = unit * dpr;
  return { across: Math.round(width * pixel), down: Math.round((ROOM_HEIGHT + FLOOR - crop) * pixel) };
}

/** One room with the people in it. Everybody walks and works by the clock of the `theatre`. */
export function RoomCanvas({ name, home, state, frame, scheme, carvings, theatre, still, style, onDraw }: {
  /** Unique among the rooms that share the `carvings`. */
  name: string;
  home: Household;
  state: RoomState;
  frame: Frame;
  scheme: HouseScheme;
  /** Made for the size of the frame and for the scheme. */
  carvings: Carvings;
  theatre: Theatre;
  /** Nothing moves; every change is a new picture. */
  still: boolean;
  style?: CSSProperties;
  /** Follows people whose names or words are shown beside the picture. */
  onDraw?: (scene: RoomScene) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const { width, crop, unit, dpr } = frame;
  const { across, down } = frameSize(frame);
  // A still picture begins anew with every state, which puts everybody where they belong.
  const scene = useMemo(() => new RoomScene(name, home, width), [home, name, still ? state : null, width]);
  const report = useRef(onDraw);
  report.current = onDraw;

  const paint = useMemo(() => () => {
    const c = canvas.current?.getContext("2d");
    if (!c) return;
    const pixel = unit * dpr;
    c.setTransform(pixel, 0, 0, pixel, 0, (ROOM_HEIGHT - crop) * pixel);
    scene.draw(c, carvings, INDOORS[scheme]);
    report.current?.(scene);
  }, [carvings, crop, dpr, scene, scheme, unit]);

  const move = useRef<Moving | null>(null);
  useLayoutEffect(() => {
    scene.show(state);
    if (move.current) theatre.wake(move.current);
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
      const moved = scene.update(dt);
      if (moved) paint();
      return !moved ? ASLEEP : scene.lit ? LIVELY : CALM;
    };
    if (canvas.current) observer.observe(canvas.current);
    move.current = part;
    const end = theatre.add(part);
    return () => {
      observer.disconnect();
      end();
    };
  }, [paint, scene, still, theatre]);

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
