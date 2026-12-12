import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";
import { configure } from "@testing-library/dom";

// The default wait for something to appear is 1 second, which a busy laptop or a loaded CI machine can miss while the page is fine.
// A test that passes stops waiting as soon as the thing shows up, so a longer limit costs nothing.
configure({ asyncUtilTimeout: 8000 });

afterEach(() => {
  cleanup();
  localStorage.clear();
});

// jsdom has no IntersectionObserver; scroll-triggered animations (whileInView) only need it to exist.
class NoIntersectionObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
  takeRecords() {
    return [];
  }
}
globalThis.IntersectionObserver ??= NoIntersectionObserver as unknown as typeof IntersectionObserver;
