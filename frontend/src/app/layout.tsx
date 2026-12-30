import type { Metadata, Viewport } from "next";
import { Figtree } from "next/font/google";
import "./globals.css";

const figtree = Figtree({ variable: "--font-figtree", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Alumnx AI Labs assistant",
  description: "Ask about Alumnx programs, get AI career advice, and find jobs that match your resume.",
};

export const viewport: Viewport = { themeColor: "#0b5a3c", interactiveWidget: "resizes-content" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${figtree.variable} h-full antialiased`}>
      <body className="h-full">{children}</body>
    </html>
  );
}
