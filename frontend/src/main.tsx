import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import App from "./App";
import { queryClient } from "./shared/api/queryClient";
import "./index.css";

// Mock server (MSW) is opt-in: only when VITE_USE_MOCK=true was set at build/dev time (never in the real site build).
async function start() {
  if (import.meta.env.VITE_USE_MOCK === "true") {
    let answeredByWorker = false;
    try {
      // The mock library needs the browser's service worker support just to load, so this whole step is guarded.
      if (!("serviceWorker" in navigator) || !navigator.serviceWorker) throw new Error("this browser has no service worker support");
      const { worker } = await import("./mocks/browser");
      await worker.start();
      // A service worker can be registered yet not control this page (some browser privacy settings).
      answeredByWorker = !!navigator.serviceWorker.controller;
    } catch (err) {
      console.error("[MSW] The browser's service worker could not start; answering the sample data inside the page instead.", err);
    }
    if (!answeredByWorker) {
      // Fallback with no service worker: answer every API call from the same sample-data handlers, inside the page.
      const [{ handlers }, { getResponse }] = await Promise.all([import("./mocks/handlers"), import("msw")]);
      const realFetch = window.fetch.bind(window);
      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const request = new Request(input as RequestInfo, init);
        const answer = await getResponse(handlers, request);
        return answer ?? realFetch(request);
      };
    }
  }
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
}

start();
