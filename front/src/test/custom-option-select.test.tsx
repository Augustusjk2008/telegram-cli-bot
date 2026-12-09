import { useState } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { CustomOptionSelect, normalizeCustomValue } from "../components/CustomOptionSelect";

const OPTIONS = [{ value: "none" }, { value: "gpt-5.5" }, { value: "gpt-5.4" }];

function Harness({ initial = "", onCommit }: { initial?: string; onCommit?: (value: string) => void }) {
  const [value, setValue] = useState(initial);
  return (
    <CustomOptionSelect
      label="模型"
      value={value}
      options={OPTIONS}
      onCommit={(next) => {
        setValue(next);
        onCommit?.(next);
      }}
    />
  );
}

test("the host's none placeholder is not offered; an unset value shows the custom entry with an empty box", () => {
  render(<Harness initial="none" />);
  const select = screen.getByRole("combobox", { name: "模型" });
  expect(within(select).getAllByRole("option").map((option) => option.textContent)).toEqual(["gpt-5.5", "gpt-5.4", "自定义…"]);
  expect(select).toHaveDisplayValue("自定义…");
  expect(screen.getByRole("textbox", { name: "自定义模型" })).toHaveValue("");
  expect(normalizeCustomValue(" None ")).toBe("");
});

test("any name can be typed, and an empty box clears the choice", async () => {
  const user = userEvent.setup();
  const onCommit = vi.fn();
  render(<Harness initial="gpt-5.5" onCommit={onCommit} />);
  const select = screen.getByRole("combobox", { name: "模型" });
  expect(select).toHaveValue("gpt-5.5");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();

  await user.selectOptions(select, "自定义…");
  const box = screen.getByRole("textbox", { name: "自定义模型" });
  expect(box).toHaveFocus();
  // Opening the box does not change anything by itself, even when it loses focus unedited.
  expect(box).toHaveValue("gpt-5.5");
  await user.tab();
  expect(onCommit).not.toHaveBeenCalled();

  await user.clear(box);
  await user.type(box, "  my-model  {Enter}");
  expect(onCommit).toHaveBeenLastCalledWith("my-model");
  expect(screen.getByRole("combobox", { name: "模型" })).toHaveDisplayValue("自定义…");

  await user.clear(screen.getByRole("textbox", { name: "自定义模型" }));
  await user.tab();
  expect(onCommit).toHaveBeenLastCalledWith("");

  // Picking a listed value leaves custom mode again.
  await user.selectOptions(screen.getByRole("combobox", { name: "模型" }), "gpt-5.4");
  expect(onCommit).toHaveBeenLastCalledWith("gpt-5.4");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
});

test("Escape drops an unfinished edit and a typed listed name becomes the listed choice", async () => {
  const user = userEvent.setup();
  const onCommit = vi.fn();
  render(<Harness initial="my-model" onCommit={onCommit} />);
  const box = screen.getByRole("textbox", { name: "自定义模型" });
  await user.type(box, "-draft{Escape}");
  expect(box).toHaveValue("my-model");

  await user.clear(box);
  await user.type(box, "gpt-5.4{Enter}");
  expect(onCommit).toHaveBeenLastCalledWith("gpt-5.4");
  expect(screen.getByRole("combobox", { name: "模型" })).toHaveValue("gpt-5.4");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
});

test("without listed options only the text box is shown", async () => {
  const user = userEvent.setup();
  const onCommit = vi.fn();
  render(<CustomOptionSelect label="模型" value="" options={[{ value: "none" }]} onCommit={onCommit} />);
  expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  await user.type(screen.getByRole("textbox", { name: "模型" }), "typed{Enter}");
  expect(onCommit).toHaveBeenCalledWith("typed");
});
