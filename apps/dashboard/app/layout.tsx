import type { Metadata } from "next";
import type { ReactNode } from "react";

import { ApiStatus } from "@/components/ApiStatus";
import { FilterBar } from "@/components/FilterBar";
import { Nav } from "@/components/Nav";
import { Providers } from "./providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "Observatório de modelos de IA",
  description: "Painel de leitura do motor de benchmarks próprios",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="pt-BR">
      <body className="min-h-screen">
        <Providers>
          {/* Uma unica barra de filtros acima de tudo que ela controla. */}
          <header className="sticky top-0 z-10 border-b border-[var(--border)] bg-[var(--surface-1)]">
            <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-4 px-6 py-3">
              <span className="text-[15px] font-semibold tracking-tight">
                Observatório de modelos de IA
              </span>
              <Nav />
              <FilterBar />
            </div>
          </header>
          <ApiStatus />
          <main className="mx-auto max-w-[1500px] px-6 py-6">{children}</main>
        </Providers>
      </body>
    </html>
  );
}
