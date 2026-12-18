import { AppLogo } from "../components/AppLogo";
import { APP_NAME } from "../theme";

/** Shown while a saved session is restored, so the login form never flashes for a signed-in user. */
export function AppSplash() {
  return (
    <main
      role="status"
      aria-live="polite"
      aria-label="正在恢复登录"
      className="flex min-h-[100dvh] flex-col items-center justify-center gap-3 text-[var(--muted)]"
    >
      <AppLogo size={40} decorative />
      <span className="text-sm">{APP_NAME}</span>
    </main>
  );
}
