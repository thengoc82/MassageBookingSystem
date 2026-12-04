import type { Metadata } from "next";
import Link from "next/link";
import { Be_Vietnam_Pro, Playfair_Display } from "next/font/google";
import AuthNav from "@/components/AuthNav";
import ChatWidget from "@/components/chatbot/ChatWidget";
import Providers from "@/components/Providers";
import FontSizeControl from "@/components/FontSizeControl";
import LanguageSelector from "@/components/LanguageSelector";
import { SiteBrand, SiteFooter } from "@/components/SiteText";
import "./globals.css";

const body = Be_Vietnam_Pro({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600"],
  variable: "--font-body",
});

const display = Playfair_Display({
  subsets: ["latin", "vietnamese"],
  weight: ["500", "600", "700"],
  variable: "--font-display",
});

export const metadata: Metadata = {
  title: "Đặt lịch massage AI",
  description: "Hệ thống đặt lịch massage thông minh",
};

function LotusMark() {
  return (
    <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true">
      <path d="M16 4c2.6 3 4 6.2 4 9.5S18.6 20 16 22c-2.6-2-4-5.2-4-8.5S13.4 7 16 4Z" fill="#D9A441" />
      <path d="M5 12c3.2.2 6 1.6 8 4.2 1 1.3 1.5 2.8 1.6 4.3C11 20.3 7 17.5 5 12Z" fill="#C98F3A" />
      <path d="M27 12c-3.2.2-6 1.6-8 4.2-1 1.3-1.5 2.8-1.6 4.3 3.6-.2 7.6-3 9.6-8.5Z" fill="#C98F3A" />
      <path d="M9 24c2.2-1.6 4.6-2.4 7-2.4s4.8.8 7 2.4c-2 2.4-4.4 3.6-7 3.6S11 26.4 9 24Z" fill="#B07A3A" />
    </svg>
  );
}

function NavBar() {
  return (
    <nav className="sticky top-0 z-40 border-b border-white/10 bg-espresso/95 backdrop-blur">
      <div className="container mx-auto px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href="/" className="flex items-center gap-2.5 font-display text-xl font-semibold tracking-tight text-white">
            <LotusMark />
            <SiteBrand />
          </Link>
          <div className="flex flex-wrap items-center gap-3"><FontSizeControl /><LanguageSelector /><AuthNav /></div>
        </div>
      </div>
    </nav>
  );
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        {/* Apply the saved text size before first paint so the page does not jump. */}
        <script dangerouslySetInnerHTML={{ __html: "try{var r=localStorage.getItem('fontScaleIndex');var i=r===null?-1:Number(r);var s=[1,1.125,1.25,1.375];if(Number.isInteger(i)&&i>=0&&i<s.length)document.documentElement.style.setProperty('--font-scale',String(s[i]))}catch(e){}" }} />
      </head>
      <body className={`${body.variable} ${display.variable} font-sans`}>
        <Providers>
          <NavBar />
          {children}
          <ChatWidget />
          <footer className="border-t border-line bg-ivory">
            <div className="container mx-auto px-4 py-6 text-center text-sm text-ink-soft">
              <SiteFooter />
            </div>
          </footer>
        </Providers>
      </body>
    </html>
  );
}
