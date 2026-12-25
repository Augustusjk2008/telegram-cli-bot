import { useMemo, useState, type CSSProperties, type FormEvent } from "react";
import { AppLogo } from "../components/AppLogo";
import { APP_NAME } from "../theme";
import type { PageSize } from "./environment";
import type { GirlId } from "./girls/girl";
import { classicUrl } from "./route";
import { useSheet } from "./SheetView";
import type { Body, Part } from "./sheet/orders";
import type { HouseSession } from "./useHouseSession";

const ROW: readonly GirlId[] = ["codex", "opencode", "claude", "antigravity", "deepseek"];
/** Units between their places, beside the outer ones, above their heads, and the girl's height. */
const [APART, BESIDE, HIGH] = [58, 18, 96];
const ROW_UNITS = APART * ROW.length + BESIDE * 2;
/** Smaller than this they are no longer to be recognized. */
const LEAST = 0.6;
const FRAME = 1.5;
const MARGIN = 16;
/** Letters of a message that find room beside the name of the app on a phone. */
const LONG = 20;

type Field = "" | "name" | "password";

type DoorPlan = {
  narrow: boolean;
  /** Whether there is room for them. */
  girls: boolean;
  unit: number;
  rowWidth: number;
  ground: { x: number; y: number; w: number; h: number };
  floor: number;
  block: { x: number; y: number; w: number; h: number };
  bodyX: number[];
  namePoint: readonly [number, number];
  passwordPoint: readonly [number, number];
  rowHeights: number[];
  top: number;
  bottom: number;
  totalH: number;
};

/** Where everything of the sign-in page lies, from the window alone; the DOM and the stage both use it. In a very low window there is only the form. */
function doorPlan(w: number, h: number): DoorPlan {
  const narrow = w < 720;
  const rows = { title: 40, field: narrow ? 66 : 70, button: 46, links: 30 };
  const rowHeights = narrow
    ? [rows.title, rows.field, rows.field, rows.button, rows.links]
    : [rows.title, rows.field, rows.button, rows.links];
  const blockH = FRAME * 2 + rowHeights.reduce((sum, value) => sum + value, 0);
  const side = narrow ? MARGIN : 48;
  const vertical = narrow ? MARGIN * 2 : 64;
  const usual = narrow ? 16 : 28;
  const fits = (h - vertical - usual - blockH) / HIGH;
  const girls = fits >= LEAST;
  const unit = Math.max(LEAST, Math.min(2.56, (w - side * 2) / ROW_UNITS, girls ? fits : Infinity));
  const rowWidth = ROW_UNITS * unit;
  const [groundH, gap] = girls ? [HIGH * unit, usual] : [0, 0];
  const totalH = groundH + gap + blockH;
  const top = Math.max(narrow ? MARGIN : 24, (h - totalH) / 2);
  const bottom = Math.max(narrow ? MARGIN : 24, h - top - totalH);
  const x = (w - rowWidth) / 2;
  const block = { x, y: top + groundH + gap, w: rowWidth, h: blockH };
  const inner = { x: block.x + FRAME, y: block.y + FRAME, w: block.w - FRAME * 2 };
  const fieldY = inner.y + rows.title;
  const fieldW = narrow ? inner.w : inner.w / 2;
  const name = { x: inner.x, y: fieldY, w: fieldW, h: rows.field };
  const password = narrow
    ? { x: inner.x, y: fieldY + rows.field, w: inner.w, h: rows.field }
    : { x: inner.x + inner.w / 2, y: fieldY, w: fieldW, h: rows.field };
  const floor = top + groundH;
  return {
    narrow, girls, unit, rowWidth,
    ground: { x, y: top, w: rowWidth, h: groundH },
    floor,
    block, rowHeights, top, bottom, totalH,
    bodyX: ROW.map((_, i) => x + unit * (BESIDE + APART * (i + 0.5))),
    namePoint: [name.x + name.w / 2, name.y + name.h * 0.7],
    passwordPoint: [password.x + password.w / 2, password.y + password.h * 0.7],
  };
}

/** Five girls in ink above a title block: the more of the name is typed, the more paint they get. */
export function Door({ house, size }: { house: HouseSession; size: PageSize }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [field, setField] = useState<Field>("name");
  const plan = useMemo(() => doorPlan(size.w, size.h), [size.w, size.h]);
  const failed = Boolean(house.error);
  const finish = password.length > 0 ? 1 : 0.12 + 0.88 * Math.min(1, username.length / 6);
  const part = useMemo<Part>(() => ({
    grounds: plan.girls ? [{ key: "door/ground", box: plan.ground }] : [],
    bodies: !plan.girls ? [] : ROW.map((girl, i): Body => ({
      key: `door/${girl}`,
      girl,
      place: 0,
      x: plan.bodyX[i],
      y: plan.floor,
      unit: plan.unit,
      finish,
      does: { kind: "door", field, failed, at: field === "password" ? plan.passwordPoint : plan.namePoint },
    })),
  }), [failed, field, finish, plan]);
  useSheet("door", part);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (house.busy || !username.trim()) return;
    void house.login({ username, password });
  };
  const style = {
    width: plan.rowWidth,
    height: plan.totalH,
    marginTop: plan.top,
    marginBottom: plan.bottom,
  } as CSSProperties;
  const formStyle = {
    marginTop: plan.ground.h + (plan.block.y - (plan.top + plan.ground.h)),
    gridTemplateRows: plan.rowHeights.map((value) => `${value}px`).join(" "),
  } as CSSProperties;
  return (
    <div className="house-login" data-narrow={plan.narrow || undefined} style={style}>
      <form
        className="house-login-pane"
        aria-busy={house.busy || undefined}
        style={formStyle}
        onSubmit={submit}
      >
        <div className="house-login-title" data-long={house.error.length > LONG || undefined}>
          <h1 className="house-login-brand"><AppLogo size={20} decorative /><span>{APP_NAME}</span></h1>
          <p role="alert" className="house-login-error"><span>{house.error}</span></p>
        </div>
        <label className="house-field house-login-name" data-focus={field === "name" || undefined}>
          <span>用户名</span>
          <input
            name="username"
            value={username}
            autoComplete="username"
            autoFocus
            onFocus={() => setField("name")}
            onBlur={() => setField("")}
            onChange={(event) => setUsername(event.target.value)}
          />
        </label>
        <label className="house-field" data-focus={field === "password" || undefined}>
          <span>密码</span>
          <input
            name="password"
            type="password"
            value={password}
            autoComplete="current-password"
            onFocus={() => setField("password")}
            onBlur={() => setField("")}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <button type="submit" className="house-primary" disabled={house.busy || !username.trim()}>
          {house.busy ? "正在登录…" : "登录"}
        </button>
        <p className="house-login-more">
          <button type="button" className="house-link" disabled={house.busy} onClick={() => void house.loginGuest()}>以访客身份查看</button>
          <a className="house-link" href={classicUrl()}>用注册码注册</a>
        </p>
      </form>
    </div>
  );
}
