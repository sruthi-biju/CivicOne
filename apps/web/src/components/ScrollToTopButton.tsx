"use client";

import { useEffect, useState } from "react";
import { ArrowUp } from "lucide-react";

/**
 * Floating "Go to Top" button pinned to the bottom-right corner across all CivicOne pages.
 */
export function ScrollToTopButton() {
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    function onScroll() {
      setScrolled(window.scrollY > 160);
    }
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  function scrollToTop() {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  return (
    <button
      type="button"
      onClick={scrollToTop}
      aria-label="Go to top of page"
      title="Go to top of page"
      className={`scroll-top-btn ${scrolled ? "elevated" : ""}`}
    >
      <ArrowUp size={20} aria-hidden="true" />
    </button>
  );
}
