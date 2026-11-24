export default function SkillChips({ matched, missing }: { matched: string[]; missing: string[] }) {
  return (
    <div className="flex flex-wrap gap-1.5 text-xs">
      {matched.map((s) => (
        <span key={`m-${s}`} className="rounded-full bg-good-bg px-2 py-0.5 text-good">
          ✓ {s}
        </span>
      ))}
      {missing.map((s) => (
        <span key={`x-${s}`} className="rounded-full bg-warn-bg px-2 py-0.5 text-warn">
          missing: {s}
        </span>
      ))}
    </div>
  );
}
