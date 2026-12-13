import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import { BaraDemo } from "@/components/demo";
import "./globals.css";

// Familiile din design/tokens.json: titluri și cifre mari, text, orele și etichetele de pe hartă.
const titluri = Plus_Jakarta_Sans({ subsets: ["latin", "latin-ext"], variable: "--font-display" });
const text = Inter({ subsets: ["latin", "latin-ext"], variable: "--font-text" });
const etichete = JetBrains_Mono({ subsets: ["latin", "latin-ext"], variable: "--font-label" });

export const metadata: Metadata = {
  title: "FestFlow: agentul de operațiuni al festivalului",
  description:
    "Demo cu date simulate: un agent AI supravegheat de om, care citește în timp real câți oameni sunt la festival, câți vin și unde, și propune ce e de făcut înainte să se formeze coada.",
  // Deschis roboților: juriul și asistenții AI citesc demo-ul; ghidul pentru ei este /llms.txt.
  robots: { index: true, follow: true },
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
