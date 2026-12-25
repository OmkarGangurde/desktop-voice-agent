import type { Metadata } from "next";
import { AppDataProvider } from "@/components/AppDataProvider";
import { UpdateProvider } from "@/components/UpdateProvider";
import "./globals.css";

export const metadata: Metadata = {
  title: "Mama — Multilingual Voice Assistant",
  description: "Low-latency, privacy-first Windows voice assistant with 'Mama' wake word.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased selection:bg-sky-500/30 selection:text-white">
        <AppDataProvider>
          <UpdateProvider>{children}</UpdateProvider>
        </AppDataProvider>
      </body>
    </html>
  );
}
