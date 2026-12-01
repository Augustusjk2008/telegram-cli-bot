import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { TableView } from "../components/plugin-renderers/TableView";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { TableSessionRenderResult } from "../services/types";

test("a multi-sheet table session switches sheets from the first page with that sheet's columns", async () => {
  const client = new MockWebBotClient();
  const view = await client.openPluginView("main", "xlsx-preview", "document", { path: "docs/roadmap.xlsx" }) as TableSessionRenderResult;
  const queryWindow = vi.spyOn(client, "queryPluginViewWindow");
  render(<TableView botAlias="main" client={client} view={view} />);

  const sheets = screen.getByRole("navigation", { name: "工作表" });
  expect(within(sheets).getByRole("button", { name: "Summary" })).toHaveAttribute("aria-current", "page");
  expect(await screen.findByText("Renderer")).toBeInTheDocument();

  fireEvent.click(within(sheets).getByRole("button", { name: "Owners" }));
  expect(screen.queryByText("Renderer")).not.toBeInTheDocument();
  expect(await screen.findByText("Kai")).toBeInTheDocument();
  expect(within(sheets).getByRole("button", { name: "Owners" })).toHaveAttribute("aria-current", "page");
  expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual(["行", "A", "B", "动作"]);
  await waitFor(() => expect(queryWindow).toHaveBeenLastCalledWith(
    "main",
    "xlsx-preview",
    view.sessionId,
    expect.objectContaining({ sheetId: "sheet-2", offset: 0, query: "" }),
    expect.any(AbortSignal),
  ));
  expect(screen.getByText("第 1/1 页 · 共 2 行")).toBeInTheDocument();
});
