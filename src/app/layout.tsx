import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono, Source_Serif_4 } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

const sourceSerif = Source_Serif_4({
  variable: "--font-serif",
  subsets: ["latin"],
  weight: ["500", "600"],
});

const title = "Tidy Matter | Case preparation for immigration law firms";
const description =
  "Tidy Matter collects client documents, checks them against each other, and prepares USCIS forms from verified data, with attorneys approving every step.";

export const metadata: Metadata = {
  title,
  description,
  // The preview shown when the public website's link is shared (LinkedIn, email, chat).
  ...(process.env.NEXT_PUBLIC_WEBSITE_ONLY === "1" && {
    metadataBase: new URL("https://tidymatter.com"),
    alternates: { canonical: "/" },
    openGraph: { title, description, url: "/", siteName: "Tidy Matter", type: "website", images: [{ url: "/demo-poster.jpg", width: 1280, height: 720 }] },
    twitter: { card: "summary_large_image" },
  }),
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} ${sourceSerif.variable}`}>
      <body>{children}</body>
    </html>
  );
}
