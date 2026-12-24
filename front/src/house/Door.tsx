import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { AppLogo } from "../components/AppLogo";
import { APP_NAME } from "../theme";
import { useDevicePixelRatio } from "./environment";
import { Actor } from "./girls/actor";
import { lookOf, printGirl, TEMPERS, wear, type GirlId } from "./girls/cast";
import { classicUrl } from "./route";
import type { Palette } from "./stage/palette";
import { LIVELY, RESTING, type Moving, type Theatre } from "./stage/theatre";
import type { HouseSession } from "./useHouseSession";

const ROW: readonly GirlId[] = ["codex", "opencode", "claude", "antigravity", "deepseek"];
/** Units to each of them, above them and beside the outer ones, and CSS pixels to a unit. */
const [APART, HIGH, BESIDE, UNIT] = [54, 112, 13, 1.52];
const WIDE = APART * ROW.length + BESIDE * 2;

type Field = "" | "name" | "password";

/** All five on the edge of the pane: they follow what is typed, and look away from a password. */
function Audience({ field, failed, palette, theatre, still }: { field: Field; failed: boolean; palette: Palette; theatre: Theatre; still: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const pixel = UNIT * useDevicePixelRatio();
  const [actors] = useState(() => ROW.map((id, i) => new Actor(lookOf(id), TEMPERS[id], APART * (i + 0.5) + BESIDE, 1, i + 1)));
  const paint = useCallback(() => {
    const c = canvas.current?.getContext("2d");
    if (!c) return;
    c.setTransform(pixel, 0, 0, pixel, 0, (HIGH - 2) * pixel);
    c.clearRect(0, 2 - HIGH, WIDE, HIGH);
    for (const { girl } of actors) printGirl(girl, c, { border: Math.max(1.35, 2.6 / pixel), cut: palette.cut });
  }, [actors, palette.cut, pixel]);
  const move = useRef<Moving | null>(null);

  useLayoutEffect(() => {
    actors.forEach((actor, i) => {
      actor.dir = i < 2 || (i === 2 && field !== "password") ? 1 : -1;
      actor.look = field === "name" ? () => [WIDE / 2, 40] : null;
      actor.strike(failed ? "sigh" : "stand", { eyes: field === "password" ? "closed" : "open", mouth: failed ? "wave" : "smile" });
      if (still) actor.settle(2);
    });
    if (still) paint();
    else if (move.current) theatre.wake(move.current);
  }, [actors, failed, field, paint, still, theatre]);

  useEffect(() => {
    let here = true;
    for (const id of ROW) void wear(id).then(() => { if (here) paint(); }, () => undefined);
    const part: Moving = (dt) => {
      for (const actor of actors) actor.update(dt);
      paint();
      return actors.some(({ lively }) => lively) ? LIVELY : RESTING;
    };
    move.current = part;
    const end = still ? undefined : theatre.add(part);
    return () => {
      here = false;
      end?.();
    };
  }, [actors, paint, still, theatre]);

  const [across, down] = [Math.round(WIDE * pixel), Math.round(HIGH * pixel)];
  return <canvas ref={canvas} className="house-audience" width={across} height={down} aria-hidden="true" style={{ width: WIDE * UNIT, height: HIGH * UNIT }} />;
}

export function Door({ house, palette, theatre, still }: { house: HouseSession; palette: Palette; theatre: Theatre; still: boolean }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [field, setField] = useState<Field>("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void house.login({ username, password });
  };
  return (
    <div className="house-login">
      <Audience field={field} failed={Boolean(house.error)} palette={palette} theatre={theatre} still={still} />
      <form className="house-login-pane" onSubmit={submit} onBlur={() => setField("")}>
        <h1><AppLogo size={18} decorative />{APP_NAME}</h1>
        <label>
          <span>用户名</span>
          <input value={username} autoComplete="username" autoFocus onFocus={() => setField("name")} onChange={(event) => setUsername(event.target.value)} />
        </label>
        <label>
          <span>密码</span>
          <input type="password" value={password} autoComplete="current-password" onFocus={() => setField("password")} onChange={(event) => setPassword(event.target.value)} />
        </label>
        {house.error ? <p role="alert">{house.error}</p> : null}
        <button type="submit" className="house-primary" disabled={house.busy || !username.trim()}>{house.busy ? "正在登录…" : "登录"}</button>
        <p className="house-login-more">
          <button type="button" className="house-link" disabled={house.busy} onClick={() => void house.loginGuest()}>以访客身份查看</button>
          <a className="house-link" href={classicUrl()}>用注册码注册</a>
        </p>
      </form>
    </div>
  );
}
