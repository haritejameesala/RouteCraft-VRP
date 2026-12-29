import type { Metadata } from "next";
import "leaflet/dist/leaflet.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "RouteCraft | Vehicle Routing Studio",
  description: "Geography-aware, multi-depot vehicle route planning powered by RouteCraft's C++ optimization engine."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
