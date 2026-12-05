import type { Metadata } from "next";
import { ScrollToTopButton } from "@/components/ScrollToTopButton";
import "./globals.css";

export const metadata: Metadata = {
  title: "CivicOne — Official Municipal Citizen Portal",
  description:
    "CivicOne: Accessible municipal guidance and secure casework for housing, permits, and social services in English, Hindi, and Malayalam.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        {children}
        <ScrollToTopButton />
      </body>
    </html>
  );
}
