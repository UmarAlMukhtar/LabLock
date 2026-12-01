import type { Metadata } from "next";
import "@fontsource-variable/instrument-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "./globals.css";
import { SessionProvider } from "@/components/Session";
import { SiteHeader } from "@/components/SiteHeader";

export const metadata: Metadata = {
  title: { default: "LabLock | Intelligent access", template: "%s | LabLock" },
  description: "Policy-enforced equipment reservations for university makerspaces.",
  icons: { icon: "/lablock.svg" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-scroll-behavior="smooth">
      <body>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <SessionProvider>
          <SiteHeader />
          <main id="main-content">{children}</main>
          <footer className="site-footer page-wrap">
            <strong>LabLock</strong>
            <span>Makerspace reservations · Equipment access is simulated</span>
          </footer>
        </SessionProvider>
      </body>
    </html>
  );
}
