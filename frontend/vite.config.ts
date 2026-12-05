/// <reference types="vitest/config" />
import fs from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

/** MSW says its worker script is for development only, but publicDir copies it into dist. Remove it from
 * production builds unless this is the mock build (VITE_USE_MOCK=true). Method not verified against Vite's
 * docs: public files are copied during the build, so deleting in closeBundle is the simple safe approach. */
function dropMockServiceWorker(keep: boolean): Plugin {
  let outDir = "dist";
  return {
    name: "drop-mock-service-worker",
    apply: "build",
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      if (!keep) fs.rmSync(path.join(outDir, "mockServiceWorker.js"), { force: true });
    },
  };
}

function mockApiPlugin(): Plugin {
  return {
    name: "vite-mock-api-fallback",
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = req.url || "";
        if (!url.startsWith("/v1") && !url.startsWith("/auth") && !url.startsWith("/healthz")) {
          return next();
        }

        try {
          const { handlers } = (await server.ssrLoadModule("/src/mocks/handlers.ts")) as {
            handlers: any[];
          };
          const { getResponse } = (await server.ssrLoadModule("msw")) as {
            getResponse: (handlers: any[], req: Request, ctx: { baseUrl: string }) => Promise<Response | undefined>;
          };

          const host = req.headers.host || "localhost:5174";
          const protocol = "http";
          const fullUrl = `${protocol}://${host}${url}`;

          let bodyString: string | undefined;
          if (req.method !== "GET" && req.method !== "HEAD") {
            const chunks: Buffer[] = [];
            for await (const chunk of req) {
              chunks.push(typeof chunk === "string" ? Buffer.from(chunk) : chunk);
            }
            if (chunks.length > 0) {
              bodyString = Buffer.concat(chunks).toString("utf8");
            }
          }

          const headers = new Headers();
          for (const [key, val] of Object.entries(req.headers)) {
            if (val !== undefined) {
              if (Array.isArray(val)) {
                val.forEach((v) => headers.append(key, v));
              } else {
                headers.set(key, val);
              }
            }
          }

          const webReq = new Request(fullUrl, {
            method: req.method,
            headers,
            body: bodyString,
          });

          const mockRes = await getResponse(handlers, webReq, {
            baseUrl: `${protocol}://${host}`,
          });

          if (!mockRes) {
            return next();
          }

          res.statusCode = mockRes.status;
          mockRes.headers.forEach((val: string, key: string) => {
            res.setHeader(key, val);
          });

          const arrayBuffer = await mockRes.arrayBuffer();
          res.end(Buffer.from(arrayBuffer));
        } catch (err) {
          console.error("[mock-middleware] Error:", err);
          next();
        }
      });
    },
  };
}

// /v1 and /auth go to the backend in dev, so the app always uses relative paths
// and works from the same origin as the API in production.
export default defineConfig(() => {
  const isMock = process.env.VITE_USE_MOCK === "true";
  const api = process.env.VITE_API_TARGET || "http://127.0.0.1:8000";
  return {
    plugins: [react(), tailwindcss(), dropMockServiceWorker(isMock), isMock ? mockApiPlugin() : null],
    server: {
      port: 5174,
      proxy: isMock
        ? undefined
        : {
            "/v1": api,
            "/auth": api,
            "/healthz": api,
          },
    },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test/setup.ts"],
      include: ["src/**/*.test.{ts,tsx}"],
      testTimeout: 30_000, // a cold start on a busy laptop is slow; CI finishes each test in well under a second
    },
  };
});
