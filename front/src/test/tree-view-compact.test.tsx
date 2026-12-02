import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { TreeView } from "../components/plugin-renderers/TreeView";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { TreeSessionRenderResult } from "../services/types";

test("a compact archive tree keeps its stats in the toolbar and loads folders from a row click", async () => {
  const client = new MockWebBotClient();
  const view = await client.openPluginView("main", "zip-preview", "archive-tree", { path: "docs/sample.zip" }) as TreeSessionRenderResult;
  render(<TreeView botAlias="main" client={client} view={view} />);

  const toolbar = screen.getByRole("button", { name: "解压到所在文件夹" }).parentElement!;
  expect(toolbar).toHaveTextContent("5 文件 · 3 文件夹 · ZIP");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "docs" }));
  expect(await screen.findByRole("button", { name: "readme.txt" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "折叠 docs" })).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("button", { name: "readme.txt" }).parentElement).toHaveTextContent("5 B");
});
