import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import { DICTIONARIES, SUPPORTED_LOCALES } from "@/i18n/dictionaries";
import { EmergencyBanner } from "@/components/EmergencyBanner";
import { GovUtilityBar } from "@/components/GovUtilityBar";
import { ScrollToTopButton } from "@/components/ScrollToTopButton";

describe("CivicOne Trilingual Dictionary Parity (EN / HI / ML)", () => {
  it("contains identical non-empty keys and CivicOne branding across English, Hindi, and Malayalam", () => {
    const enKeys = Object.keys(DICTIONARIES.en).sort();
    for (const loc of SUPPORTED_LOCALES) {
      const keys = Object.keys(DICTIONARIES[loc]).sort();
      expect(keys).toEqual(enKeys);
      expect(DICTIONARIES[loc].siteTitle).toBe("CivicOne");
      for (const k of keys) {
        const val = DICTIONARIES[loc][k as keyof typeof DICTIONARIES.en];
        expect(val.trim().length).toBeGreaterThan(0);
      }
    }
  });
});

describe("No-JS Accessible Emergency Banner", () => {
  it("renders unconfigured state cleanly without inventing emergency numbers", () => {
    render(<EmergencyBanner locale="en" emergency={null} />);
    expect(screen.getByRole("region")).toBeInTheDocument();
    expect(screen.getByText(/does not dispatch emergency responders/i)).toBeInTheDocument();
    expect(screen.getByText(/No signed municipal emergency bundle/i)).toBeInTheDocument();
  });

  it("renders verified signed emergency bundle with contacts and disclaimer", () => {
    render(
      <EmergencyBanner
        locale="ml"
        emergency={{
          verified_signed_bundle: true,
          bundle_version: "em-2026-v1",
          valid_until: "2027-01-01T00:00:00Z",
          dispatch_disclaimer: "Official contacts only; no automated dispatch.",
          instructions: ["Call municipal control room immediately."],
          contacts: [{ label: "Control Room", number: "112" }],
        }}
      />
    );
    expect(screen.getByText(/em-2026-v1/)).toBeInTheDocument();
    expect(screen.getByText(/Control Room: 112/)).toBeInTheDocument();
  });
});

describe("CivicOne Utility Bar (Font Scale & Dark Mode)", () => {
  it("updates document font scale and dark/light theme attributes", () => {
    window.localStorage.clear();
    render(<GovUtilityBar />);
    fireEvent.click(screen.getByLabelText("Increase font size"));
    expect(document.documentElement.dataset.fontScale).toBe("lg");

    fireEvent.click(screen.getByRole("button", { name: /Switch to dark mode/i }));
    expect(document.documentElement.dataset.theme).toBe("dark");

    fireEvent.click(screen.getByRole("button", { name: /Switch to light mode/i }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(screen.queryByText(/Skip to Main/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/GIGW|WCAG/i)).not.toBeInTheDocument();
  });

  it("renders floating Go to top button and triggers smooth scroll", () => {
    const scrollMock = vi.fn();
    window.scrollTo = scrollMock;
    render(<ScrollToTopButton />);
    fireEvent.click(screen.getByRole("button", { name: /Go to top of page/i }));
    expect(scrollMock).toHaveBeenCalledWith({ top: 0, behavior: "smooth" });
  });
});
