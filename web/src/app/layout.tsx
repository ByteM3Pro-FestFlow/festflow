import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import { BaraDemo } from "@/components/demo";
import "./globals.css";

// Familiile din design/tokens.json: titluri și cifre mari, text, orele și etichetele de pe hartă.
const titluri = Plus_Jakarta_Sans({ subsets: ["latin", "latin-ext"], variable: "--font-display" });
const text = Inter({ subsets: ["latin", "latin-ext"], variable: "--font-text" });
const etichete = JetBrains_Mono({ subsets: ["latin", "latin-ext"], variable: "--font-label" });

export const metadata: Metadata = {
  title: "FestFlow",
  description: "Panoul live al serii: câți oameni sunt, câți vin și unde.",
  robots: { index: false },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ro" className={`dark ${titluri.variable} ${text.variable} ${etichete.variable}`}>
      <body>
        {children}
        <BaraDemo />
      </body>
    </html>
  );
}
