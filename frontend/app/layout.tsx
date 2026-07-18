import "./globals.css";
import type { ReactNode } from "react";

export const metadata = {
  title: "Order Supervisor",
  description: "Long-running AI supervisor for a single order (Temporal POC)",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="border-b border-slate-800 bg-slate-950/80 backdrop-blur sticky top-0 z-10">
          <div className="max-w-6xl mx-auto px-6 py-3 flex items-center justify-between">
            <a href="/" className="flex items-center gap-2.5">
              <span className="text-lg">🧭</span>
              <span className="text-[15px] font-bold text-slate-100 tracking-tight">
                order-supervisor
              </span>
              <span className="badge bg-indigo-500/15 text-indigo-300 mono !text-[10px]">
                temporal · ai-agent
              </span>
            </a>
            <div className="flex items-center gap-4">
              <span className="hidden sm:flex items-center gap-1.5 text-xs text-slate-400">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-softpulse" />
                live
              </span>
              <a
                href="http://localhost:8080"
                target="_blank"
                className="mono text-xs text-slate-400 hover:text-slate-100 transition"
              >
                temporal-ui ↗
              </a>
            </div>
          </div>
        </header>
        <main className="max-w-6xl mx-auto p-6">{children}</main>
      </body>
    </html>
  );
}
