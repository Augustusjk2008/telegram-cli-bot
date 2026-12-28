import { lazy } from "react";
import { FRONTEND_FEATURE_FLAGS } from "./featureFlags";

const loadAdminCenterScreen = () => import("../screens/AdminCenterScreen").then((module) => ({ default: module.AdminCenterScreen }));
const loadBenchmarkScreen = () => import("../screens/BenchmarkScreen").then((module) => ({ default: module.BenchmarkScreen }));
const loadBotListScreen = () => import("../screens/BotListScreen").then((module) => ({ default: module.BotListScreen }));
const loadDesktopBotManagerScreen = () => import("../screens/DesktopBotManagerScreen").then((module) => ({ default: module.DesktopBotManagerScreen }));
const loadFilesScreen = () => import("../screens/FilesScreen").then((module) => ({ default: module.FilesScreen }));
const loadGitScreen = () => import("../screens/GitScreen").then((module) => ({ default: module.GitScreen }));
const loadMobileDebugScreen = () => import("../screens/MobileDebugScreen").then((module) => ({ default: module.MobileDebugScreen }));
const loadPluginsScreen = () => import("../screens/PluginsScreen").then((module) => ({ default: module.PluginsScreen }));
const loadSettingsScreen = () => import("../screens/SettingsScreen").then((module) => ({ default: module.SettingsScreen }));
const loadTerminalScreen = () => import("../screens/TerminalTabsScreen").then((module) => ({ default: module.TerminalTabsScreen }));
const loadDesktopWorkbench = () => import("../workbench/DesktopWorkbench").then((module) => ({ default: module.DesktopWorkbench }));

if (!FRONTEND_FEATURE_FLAGS.routeLazyLoading) {
  void Promise.all([
    loadAdminCenterScreen(),
    loadBenchmarkScreen(),
    loadBotListScreen(),
    loadDesktopBotManagerScreen(),
    loadFilesScreen(),
    loadGitScreen(),
    loadMobileDebugScreen(),
    loadPluginsScreen(),
    loadSettingsScreen(),
    loadTerminalScreen(),
    loadDesktopWorkbench(),
  ]);
}

export const LazyAdminCenterScreen = lazy(loadAdminCenterScreen);
export const LazyBenchmarkScreen = lazy(loadBenchmarkScreen);
export const LazyBotListScreen = lazy(loadBotListScreen);
export const LazyDesktopBotManagerScreen = lazy(loadDesktopBotManagerScreen);
export const LazyFilesScreen = lazy(loadFilesScreen);
export const LazyGitScreen = lazy(loadGitScreen);
export const LazyMobileDebugScreen = lazy(loadMobileDebugScreen);
export const LazyPluginsScreen = lazy(loadPluginsScreen);
export const LazySettingsScreen = lazy(loadSettingsScreen);
export const LazyTerminalScreen = lazy(loadTerminalScreen);
export const LazyDesktopWorkbench = lazy(loadDesktopWorkbench);

/** Starts downloading the desktop workbench while a saved session is still being restored. */
export function preloadDesktopWorkbench() {
  void loadDesktopWorkbench().catch(() => undefined);
}
