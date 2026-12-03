"use client";

import { useEffect, useState } from "react";
import { Eye, Landmark, Moon, Sun, Type } from "lucide-react";

type FontScale = "sm" | "md" | "lg";
type ThemeMode = "light" | "dark";

/**
 * CivicOne Government Utility Bar:
 * - Tricolor top accent strip
 * - Font scaling controls (A- / A / A+)
 * - Dark Mode / Light Mode toggle (persisted in localStorage, WCAG AA readable palette)
 * - Screen Reader / Skip-to-Main quick link
 */
export function GovUtilityBar() {
  const [fontScale, setFontScale] = useState<FontScale>("md");
  const [theme, setTheme] = useState<ThemeMode>("light");

  useEffect(() => {
    const savedTheme = window.localStorage.getItem("civicone_theme") as ThemeMode | null;
    if (savedTheme === "dark" || savedTheme === "light") {
      setTheme(savedTheme);
    } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      setTheme("dark");
    }
    const savedScale = window.localStorage.getItem("civicone_font_scale") as FontScale | null;
    if (savedScale === "sm" || savedScale === "md" || savedScale === "lg") {
      setFontScale(savedScale);
    }
  }, []);

  useEffect(() => {
    document.documentElement.dataset.fontScale = fontScale;
    window.localStorage.setItem("civicone_font_scale", fontScale);
  }, [fontScale]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("civicone_theme", theme);
  }, [theme]);

  return (
    <>
      <div className="tricolor-strip" aria-hidden="true" />
      <div className="gov-utility-bar" role="region" aria-label="CivicOne accessibility and display controls">
        <div className="container gov-utility-inner">
          <div className="gov-utility-left">
            <Landmark size={15} aria-hidden="true" />
            <strong>CivicOne · Municipal Digital Public Infrastructure</strong>
            <span aria-hidden="true">|</span>
            <span>GIGW &amp; WCAG 2.2 AA</span>
          </div>

          <div className="gov-utility-right">
            <a href="#main-content" className="util-btn" style={{ textDecoration: "none" }}>
              <Eye size={13} aria-hidden="true" />
              Skip to Main
            </a>

            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.2rem" }} aria-label="Text size controls">
              <Type size={13} aria-hidden="true" />
              <button
                type="button"
                className="util-btn"
                aria-pressed={fontScale === "sm"}
                aria-label="Decrease font size"
                onClick={() => setFontScale("sm")}
              >
                A-
              </button>
              <button
                type="button"
                className="util-btn"
                aria-pressed={fontScale === "md"}
                aria-label="Standard font size"
                onClick={() => setFontScale("md")}
              >
                A
              </button>
              <button
                type="button"
                className="util-btn"
                aria-pressed={fontScale === "lg"}
                aria-label="Increase font size"
                onClick={() => setFontScale("lg")}
              >
                A+
              </button>
            </span>

            <button
              type="button"
              className="util-btn"
              aria-pressed={theme === "dark"}
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              onClick={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
            >
              {theme === "dark" ? (
                <>
                  <Sun size={13} aria-hidden="true" />
                  Light Mode
                </>
              ) : (
                <>
                  <Moon size={13} aria-hidden="true" />
                  Dark Mode
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
