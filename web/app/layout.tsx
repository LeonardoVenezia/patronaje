import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Tejedora — de la foto al patrón",
  description:
    "Subí una foto de una pieza tejida y armá el patrón charlando: calculado y verificado.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
