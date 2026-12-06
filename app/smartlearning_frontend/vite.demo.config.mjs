import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { studentDemoApi } from "./demo/student-api.mjs";

export default defineConfig(({ command, mode, isPreview }) => {
  if (command !== "serve" || mode !== "development" || isPreview) {
    throw new Error("Demo chỉ chạy bằng npm run dev:demo.");
  }
  return {
    envDir: false,
    define: { "import.meta.env.SMARTLEARNING_DEMO": true },
    plugins: [react(), studentDemoApi(process.env.SL_DEMO_SCENARIO || "normal")],
    server: {
      host: "localhost",
      port: 5173,
      strictPort: true,
      hmr: false,
      headers: {
        "Content-Security-Policy": "connect-src 'self'; form-action 'self'; object-src 'none'",
      },
    },
  };
});

