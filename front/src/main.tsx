import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import { App } from './app/App.tsx';
import { installBrowserSaveShortcutGuard } from './app/browserSaveShortcut';
import { isHousePath } from './house/route';
import './index.css';
import './theme/illustrations.css';
import { applyResolvedAppearance } from './theme/appearanceRuntime';
import { BUILTIN_THEME, resolveAppearance } from './theme/resolveAppearance';
import { readStoredUiTheme } from './theme';

// A stale tab may request chunks removed by an upgrade; reload once to fetch the new bundle.
window.addEventListener('vite:preloadError', (event) => {
  const key = 'orbit:preload-reload-at';
  try {
    if (Date.now() - Number(sessionStorage.getItem(key) || 0) < 60_000) return;
    sessionStorage.setItem(key, String(Date.now()));
  } catch {
    return;
  }
  event.preventDefault();
  window.location.reload();
});

installBrowserSaveShortcutGuard();

readStoredUiTheme();
applyResolvedAppearance(resolveAppearance(BUILTIN_THEME));

const root = document.getElementById('root')!;
if (isHousePath(window.location.pathname)) {
  void import('./app/houseEntry').then(({ mountHouse }) => mountHouse(root));
} else {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
