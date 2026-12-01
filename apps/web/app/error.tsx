"use client";

export default function ErrorBoundary({ reset }: { error: Error; reset: () => void }) {
  return (
    <section className="page-wrap fallback-page">
      <h1>Could not load this page</h1>
      <p className="muted">Try loading the page again.</p>
      <button type="button" className="button button-primary" onClick={reset}>Retry</button>
    </section>
  );
}
