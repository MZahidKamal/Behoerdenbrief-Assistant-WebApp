/**
 * Start page placeholder until the real pages are built.
 * The root layout gives the main element around it.
 *
 * @returns An empty section.
 */
export default function HomePage() {
  // Failure proof B (T-066): reading the time outside a cache or Suspense
  // boundary must fail only next build.
  const renderTime = new Date().toISOString();
  return <section data-render-time={renderTime} />;
}
