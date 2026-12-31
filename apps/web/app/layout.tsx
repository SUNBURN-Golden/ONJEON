import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "온전 · 보험을 읽는 기준", template: "%s · 온전" },
  robots: { index: false, follow: false },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko">
      <body>
        {children}
      </body>
    </html>
  );
}
