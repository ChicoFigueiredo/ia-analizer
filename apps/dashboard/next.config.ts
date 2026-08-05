import type { NextConfig } from "next";

// O painel fala com a API por caminho relativo (/api/...) e o rewrite entrega
// para o FastAPI. Assim nao existe CORS nem URL de API no bundle do cliente.
const apiUrl = process.env.OBSV_API_URL ?? "http://127.0.0.1:8787";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
