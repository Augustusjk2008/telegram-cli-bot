import { expect, test } from "vitest";
import { UploadedChatImages } from "../services/chatAttachmentImages";

test("uploaded chat images keep previewable copies within the byte budget", async () => {
  const images = new UploadedChatImages(8);
  const pathOf = (name: string) => `C:\\attachments\\${name}`;
  const remember = (name: string, content: string, storedSize = content.length) => images.remember(
    "main",
    { filename: name, savedPath: pathOf(name), size: storedSize },
    new File([content], name),
  );

  await remember("drawing.svg", "<svg/>");
  await remember("large.png", "123456789");
  await remember("changed.png", "1234", 5);
  await remember("one.png", "1111");
  await remember("two.jpg", "2222");
  expect(images.get("main", pathOf("one.png"))).toBeDefined();
  await remember("three.GIF", "3333");

  const kept = ["drawing.svg", "large.png", "changed.png", "one.png", "two.jpg", "three.GIF"]
    .filter((name) => images.get("main", pathOf(name)));
  expect(kept).toEqual(["one.png", "three.GIF"]);
  expect(images.get("main", pathOf("three.GIF"))?.type).toBe("image/gif");
  expect(images.get("other", pathOf("one.png"))).toBeUndefined();
});
