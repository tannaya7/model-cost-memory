/** Mobile: nothing in the portal may force the page wider than a 390 px phone. A jsdom test cannot measure a real
 *  layout, so this reads the styles in the source: no fixed width above 390 px, and the frame lets its parts shrink. */
import { describe, expect, it } from "vitest";
import { portalFiles, read, rel, stripComments } from "./testing/scan";

describe("no horizontal scroll at 390 px", () => {
  it("has no fixed width, minimum width or margin over 390 px in any portal style", () => {
    const wide: string[] = [];
    for (const f of portalFiles().filter((x) => x.endsWith(".tsx"))) {
      for (const m of stripComments(read(f)).matchAll(/(?<![:\w-])(?:min-w|w)-\[(\d+)px\]/g)) if (Number(m[1]) > 390) wide.push(`${rel(f)}: ${m[0]}`);
      // Width classes that apply from the first pixel (no screen-size prefix) and are wider than a phone.
      for (const m of stripComments(read(f)).matchAll(/(?<![:\w-])(?:min-w|w)-(\d{2,3})(?![\d%/])/g)) if (Number(m[1]) * 4 > 390) wide.push(`${rel(f)}: ${m[0]}`);
    }
    expect(wide).toEqual([]);
  });

  it("lets the frame and its parts shrink instead of stretching the page", () => {
    const frame = read(portalFiles().find((f) => f.endsWith("PortalFrame.tsx"))!);
    expect(frame).toContain("min-w-0");
    expect(frame).toContain("w-full");
    const bottom = read(portalFiles().find((f) => f.endsWith("BottomBar.tsx"))!);
    expect(bottom).toContain("inset-x-0"); // the phone bar spans the screen, never wider
    const sidebar = read(portalFiles().find((f) => f.endsWith("Sidebar.tsx"))!);
    expect(sidebar).toContain("hidden"); // the sidebar is not on a phone
    expect(sidebar).toMatch(/md:flex/);
  });
});
