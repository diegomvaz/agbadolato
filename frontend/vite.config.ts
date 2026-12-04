import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

/**
 * Dois apps no mesmo projeto:
 * - padrão: o site público (index.html -> dist/), servido pelo nginx em produção;
 * - `--mode admin`: o painel admin (admin.html -> dist-admin/), servido pelo FastAPI do admin no PC.
 *
 * No dev, /api vai para o backend local (o admin: `uv run fastapi dev app/main.py`).
 * Em produção, quem faz isso é o nginx (frontend/nginx.conf).
 */

/** No dev do admin, qualquer navegação (fora /api e arquivos) abre o admin.html (fallback de SPA). */
function adminSpaFallback(): Plugin {
  return {
    name: "admin-spa-fallback",
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const url = req.url ?? "/";
        const isPage = req.headers.accept?.includes("text/html") && !url.startsWith("/api") && !url.includes(".");
        if (isPage) req.url = "/admin.html";
        next();
      });
    },
  };
}

export default defineConfig(({ mode }) => {
  const admin = mode === "admin";
  return {
    plugins: [react(), tailwindcss(), ...(admin ? [adminSpaFallback()] : [])],
    build: admin
      ? { outDir: "dist-admin", emptyOutDir: true, rollupOptions: { input: "admin.html" } }
      : { outDir: "dist", rollupOptions: { input: "index.html" } },
    server: {
      port: admin ? 5174 : 5173,
      proxy: { "/api": process.env.API_URL ?? "http://127.0.0.1:8000" },
    },
  };
});
