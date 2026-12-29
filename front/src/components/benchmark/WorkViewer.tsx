import { ArrowUpRight, ChevronLeft, ChevronRight, Monitor, RotateCw, Smartphone, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { DESKTOP, PHONE, useSize, WorkFrame, type Screen } from "./WorkFrame";

type Props = {
  src: string;
  title: string;
  /** The page is longer than its window, so the height of that does not matter. */
  scrolls: boolean;
  onPrevious?: () => void;
  onNext?: () => void;
  onClose: () => void;
  /** Below the page. */
  children: ReactNode;
};

/** Below this width the page is shown as this phone shows it. */
const NARROW = 560;

/** The screen on which the page is shown, and how much smaller it has to be drawn there. */
function fit(place: Screen, phone: boolean, scrolls: boolean) {
  if (phone && place.width < NARROW) return { screen: place, scale: 1 };
  const wanted = phone ? PHONE : DESKTOP;
  const wide = place.width / wanted.width;
  const scale = scrolls ? Math.min(1, wide) : Math.min(wide, place.height / wanted.height);
  return { screen: scrolls ? { width: wanted.width, height: place.height / scale } : wanted, scale };
}

/** One page over everything else, as large as it can be. */
export function WorkViewer({ src, title, scrolls, onPrevious, onNext, onClose, children }: Props) {
  const [phone, setPhone] = useState(() => window.innerWidth < NARROW);
  /** Another number starts the page again. */
  const [round, setRound] = useState(0);
  const viewerRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const place = useSize(stageRef);

  useEffect(() => {
    const previous = document.activeElement;
    viewerRef.current?.focus();
    return () => { if (previous instanceof HTMLElement && previous.isConnected) previous.focus(); };
  }, []);

  const { screen, scale } = fit(place, phone, scrolls);
  return (
    <div
      ref={viewerRef}
      className="bench-viewer"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      tabIndex={-1}
      onKeyDown={(event) => {
        const action = { Escape: onClose, ArrowLeft: onPrevious, ArrowRight: onNext }[event.key];
        if (!action) return;
        event.stopPropagation();
        action();
      }}
    >
      <header>
        <button type="button" className="bench-key" aria-label="上一件" title="上一件" disabled={!onPrevious} onClick={onPrevious}><ChevronLeft aria-hidden="true" /></button>
        <button type="button" className="bench-key" aria-label="下一件" title="下一件" disabled={!onNext} onClick={onNext}><ChevronRight aria-hidden="true" /></button>
        <h2>{title}</h2>
        <div role="group" aria-label="屏幕">
          <button type="button" className="bench-key" aria-pressed={!phone} onClick={() => setPhone(false)}><Monitor aria-hidden="true" /><span>电脑</span></button>
          <button type="button" className="bench-key" aria-pressed={phone} onClick={() => setPhone(true)}><Smartphone aria-hidden="true" /><span>手机</span></button>
        </div>
        <button type="button" className="bench-key" aria-label="重新载入" title="重新载入" onClick={() => setRound(round + 1)}><RotateCw aria-hidden="true" /></button>
        <a className="bench-key" href={src} target="_blank" rel="noreferrer" aria-label="在新标签页打开" title="在新标签页打开"><ArrowUpRight aria-hidden="true" /></a>
        <button type="button" className="bench-key" aria-label="关闭" title="关闭" onClick={onClose}><X aria-hidden="true" /></button>
      </header>
      <div ref={stageRef} className="bench-stage">
        {place.width ? <WorkFrame key={`${src} ${round} ${phone}`} src={src} title={title} screen={screen} scale={scale} live /> : null}
      </div>
      <footer>{children}</footer>
    </div>
  );
}
