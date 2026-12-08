import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [
    react(),
    {
      name: "sensoriq-local-origin-guard",
      configureServer(server) {
        server.middlewares.use((request, response, next) => {
          if (!request.url?.startsWith("/api/")) {
            next();
            return;
          }
          const origin = request.headers.origin;
          const host = request.headers.host;
          if (origin && origin !== `http://${host}`) {
            response.statusCode = 403;
            response.end();
            return;
          }
          next();
        });
      },
    } satisfies Plugin,
  ],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        configure(proxy) {
          proxy.on("proxyReq", (proxyRequest) => {
            proxyRequest.removeHeader("origin");
          });
        },
      },
    },
  },
  build: {
    outDir: "../src/sensoriq/_web",
    emptyOutDir: true,
  },
});
