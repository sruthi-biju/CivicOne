export default function LocaleLoadingSkeleton() {
  return (
    <div className="container" style={{ paddingTop: "2rem", paddingBottom: "3rem" }} aria-busy="true" aria-label="Loading municipal portal">
      <div className="skeleton skeleton-hero" />
      <div className="grid-3" style={{ marginTop: "1.5rem" }}>
        <div className="skeleton skeleton-card" />
        <div className="skeleton skeleton-card" />
        <div className="skeleton skeleton-card" />
      </div>
      <div className="skeleton skeleton-card" style={{ marginTop: "1.5rem", height: "140px" }} />
    </div>
  );
}
