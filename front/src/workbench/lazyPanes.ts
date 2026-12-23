import { lazy } from "react";
import { FRONTEND_FEATURE_FLAGS } from "../app/featureFlags";

const loadDebugPane = () => import("./DebugPane").then((module) => ({ default: module.DebugPane }));
const loadEditorPane = () => import("./EditorPane").then((module) => ({ default: module.EditorPane }));
const loadAgentFollowDriver = () => import("./follow/AgentFollowDriver").then((module) => ({ default: module.AgentFollowDriver }));
const loadTerminalPane = () => import("./TerminalPane").then((module) => ({ default: module.TerminalPane }));
const loadGitScreen = () => import("../screens/GitScreen").then((module) => ({ default: module.GitScreen }));
const loadPluginsScreen = () => import("../screens/PluginsScreen").then((module) => ({ default: module.PluginsScreen }));
const loadSettingsScreen = () => import("../screens/SettingsScreen").then((module) => ({ default: module.SettingsScreen }));

if (!FRONTEND_FEATURE_FLAGS.routeLazyLoading) {
  void Promise.all([
    loadDebugPane(),
    loadEditorPane(),
    loadAgentFollowDriver(),
    loadTerminalPane(),
    loadGitScreen(),
    loadPluginsScreen(),
    loadSettingsScreen(),
  ]);
}

export const LazyDebugPane = lazy(loadDebugPane);
export const LazyEditorPane = lazy(loadEditorPane);
export const LazyAgentFollowDriver = lazy(loadAgentFollowDriver);
export const LazyTerminalPane = lazy(loadTerminalPane);
export const LazyGitScreen = lazy(loadGitScreen);
export const LazyPluginsScreen = lazy(loadPluginsScreen);
export const LazySettingsScreen = lazy(loadSettingsScreen);
