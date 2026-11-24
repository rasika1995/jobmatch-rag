export default function EmptyState({
  abstain,
}: {
  abstain: { reason: string; suggestions: string[] } | null;
}) {
  if (!abstain) {
    return (
      <div className="card p-8 text-center text-muted">
        <p className="text-lg font-medium text-text">Find open jobs like the one you have</p>
        <p className="mt-2 text-sm">
          Paste a job description or pick an example. You&apos;ll check the extracted profile, then get ranked open postings with
          the skills that match, the skills you&apos;re missing, and a link to each real posting.
        </p>
      </div>
    );
  }
  return (
    <div className="card p-6">
      <p className="font-semibold">No good matches</p>
      <p className="mt-1 text-sm text-muted">{abstain.reason}</p>
      {abstain.suggestions.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">
          {abstain.suggestions.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
