export default function StatusLoadingSkeleton() {
  return (
    <div className="container" style={{ paddingTop: "2rem" }} aria-busy="true" aria-label="Loading service status">
      <div className="skeleton skeleton-card" style={{ height: "120px", marginBottom: "1.25rem" }} />
      <div className="grid-3">
        <div className="skeleton skeleton-card" style={{ height: "110px" }} />
        <div className="skeleton skeleton-card" style={{ height: "110px" }} />
        <div className="skeleton skeleton-card" style={{ height: "110px" }} />
      </div>
    </div>
  );
}
