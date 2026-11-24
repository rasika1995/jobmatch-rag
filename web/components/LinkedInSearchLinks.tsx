export default function LinkedInSearchLinks({ links }: { links: { label: string; url: string }[] }) {
  if (!links.length) return null;
  return (
    <section className="card p-4">
      <h2 className="font-semibold">Search this on LinkedIn</h2>
      <p className="mb-3 text-xs text-muted">
        These open LinkedIn&apos;s own job search in your browser. This app never fetches LinkedIn pages itself.
      </p>
      <div className="flex flex-wrap gap-2">
        {links.map((l) => (
          <a
            key={l.url}
            href={l.url}
            target="_blank"
            rel="noopener noreferrer"
            className="rounded-full border border-border px-3 py-1 text-sm hover:border-accent hover:text-accent"
          >
            {l.label} ↗
          </a>
        ))}
      </div>
    </section>
  );
}
