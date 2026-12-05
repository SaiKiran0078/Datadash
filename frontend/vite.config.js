import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// DataDash API runs separately in development (default http://localhost:8000; override
// with DATADASH_API_PROXY_TARGET if another service already uses that port).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget = env.DATADASH_API_PROXY_TARGET || "http://localhost:8000";
  return {
    plugins: [react()],
    server: { port: 5173, proxy: { "/api": { target: apiTarget, changeOrigin: true } } },
  };
});
