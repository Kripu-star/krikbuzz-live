import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `npm run dev` borrows the live site's API and WebSocket, so there is no backend to
// run. To use a local one instead: API=http://localhost:8000 npm run dev
const api = process.env.API ?? "https://13-127-169-119.sslip.io";

export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0 }, // keep files separate: our security policy blocks inline data: files
  server: {
    proxy: {
      "/api": { target: api, changeOrigin: true },
      "/ws": { target: api, changeOrigin: true, ws: true },
    },
  },
});
