import { memo, useLayoutEffect, useRef, useState } from "react";
import { Actor } from "./girls/actor";
import { lookOf, printGirl, TEMPERS, wear, type GirlId } from "./girls/cast";
import type { Palette } from "./stage/palette";
import { useDevicePixelRatio } from "./environment";

/** Units that fit into the height of a portrait, and how much lower than others some have their face. */
const CLOSE = 62;
const LOWER: Partial<Record<GirlId, number>> = { claude: 2, codex: 3 };

/** The face of a girl; whoever has nothing to do has her eyes closed. */
export const Face = memo(function Face({ girl, place, awake, size, palette }: { girl: GirlId; place: number; awake: boolean; size: number; palette: Palette }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [ready, setReady] = useState(false);
  const pixels = Math.round(size * useDevicePixelRatio());
  useLayoutEffect(() => {
    let here = true;
    void wear(girl).then(() => { if (here) setReady(true); }, () => undefined);
    return () => { here = false; };
  }, [girl]);
  useLayoutEffect(() => {
    const c = canvas.current?.getContext("2d");
    if (!c || !ready) return;
    const actor = new Actor(lookOf(girl, place), TEMPERS[girl], 0);
    actor.strike("stand", { eyes: awake ? "open" : "closed" });
    actor.settle(1.2);
    const k = pixels / CLOSE;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, pixels, pixels);
    c.setTransform(k, 0, 0, k, pixels / 2 - k, pixels * 0.53 + (69 + (LOWER[girl] ?? 0) + actor.girl.q.lift) * k);
    printGirl(actor.girl, c, { border: Math.max(1.3, 1.6 / k), cut: palette.cut });
  }, [awake, girl, palette.cut, pixels, place, ready]);
  return <canvas ref={canvas} className="house-face" width={pixels} height={pixels} aria-hidden="true" style={{ width: size, height: size }} />;
});
