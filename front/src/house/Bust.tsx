import { memo, useLayoutEffect, useRef } from "react";
import { INK } from "./art/press";
import { BUST_REACH, drawBust, type Look } from "./art/puppet";
import { INDOORS, type HouseScheme } from "./art/schemes";
import { useDevicePixelRatio } from "./environment";

const [LEFT, TOP, RIGHT, BOTTOM] = BUST_REACH;

/** Head and shoulders of a person: in colour while they work, otherwise in lines. */
export const Bust = memo(function Bust({ look, lit, height, scheme }: { look: Look; lit: boolean; height: number; scheme: HouseScheme }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const dpr = useDevicePixelRatio();
  const down = Math.round(height * dpr);
  const pixel = down / (BOTTOM - TOP);
  const across = Math.round((RIGHT - LEFT) * pixel);
  useLayoutEffect(() => {
    const c = canvas.current?.getContext("2d");
    if (!c) return;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, across, down);
    c.setTransform(pixel, 0, 0, pixel, -LEFT * pixel, -TOP * pixel);
    const { figure, base } = INDOORS[scheme];
    drawBust({ c, lit, fine: 1 / pixel, silk: "#fff0c9", edge: lit ? INK : figure, base }, look);
  }, [across, down, lit, look, pixel, scheme]);
  return <canvas ref={canvas} className="house-bust" width={across} height={down} aria-hidden="true" style={{ width: across / dpr, height: down / dpr }} />;
});
