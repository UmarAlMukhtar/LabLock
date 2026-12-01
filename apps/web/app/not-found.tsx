import Link from "next/link";

export default function NotFound() {
  return (
    <section className="page-wrap fallback-page">
      <h1>Page not found</h1>
      <Link className="button button-primary" href="/">Return home</Link>
    </section>
  );
}
