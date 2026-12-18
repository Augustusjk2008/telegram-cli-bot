import { expect, test } from "vitest";
import { buildInviteLink } from "../utils/inviteLink";

const page = (href: string) => {
  const url = new URL(href);
  return { origin: url.origin, pathname: url.pathname, hostname: url.hostname };
};

test("keeps the deployment prefix and drops other query parameters", () => {
  expect(buildInviteLink("INV-A B", page("https://hub.example/node/n1/?tab=admin#x")))
    .toBe("https://hub.example/node/n1/?invite=INV-A+B");
});

test("a loopback page links to the running public entry, other pages ignore it", () => {
  const publicUrl = "https://hub.example/node/n1/";
  expect(buildInviteLink("INV-1", page("http://127.0.0.1:8765/"), publicUrl))
    .toBe("https://hub.example/node/n1/?invite=INV-1");
  expect(buildInviteLink("INV-1", page("http://[::1]:8765/"), publicUrl))
    .toBe("https://hub.example/node/n1/?invite=INV-1");
  expect(buildInviteLink("INV-1", page("http://192.168.1.5:8765/"), publicUrl))
    .toBe("http://192.168.1.5:8765/?invite=INV-1");
  expect(buildInviteLink("INV-1", page("http://127.0.0.1:8765/"), ""))
    .toBe("http://127.0.0.1:8765/?invite=INV-1");
});
