import type { KeyboardEvent } from "react";
import type { Claim, Verdict } from "../types";
import { labelMeta } from "../utils";

interface Props {
  text: string;
  claims: Claim[];
  verdicts: Record<string, Verdict>;
  selectedClaimId: string | null;
  onSelectClaim: (claimId: string) => void;
}

export function HighlightedText({
  text,
  claims,
  verdicts,
  selectedClaimId,
  onSelectClaim,
}: Props) {
  const ordered = [...claims].sort((a, b) => a.start - b.start);
  const segments: Array<
    { kind: "plain"; key: string; value: string } | { kind: "claim"; key: string; claim: Claim; slice: string }
  > = [];

  let cursor = 0;
  for (const claim of ordered) {
    const start = Math.max(cursor, Math.min(claim.start, text.length));
    const end = Math.max(start, Math.min(claim.end, text.length));
    if (start > cursor) {
      segments.push({ kind: "plain", key: `p-${cursor}`, value: text.slice(cursor, start) });
    }
    segments.push({
      kind: "claim",
      key: claim.id,
      claim,
      slice: text.slice(start, end) || claim.text,
    });
    cursor = end;
  }
  if (cursor < text.length) {
    segments.push({ kind: "plain", key: `p-${cursor}`, value: text.slice(cursor) });
  }

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, claimId: string) {
    const index = ordered.findIndex((c) => c.id === claimId);
    if (index === -1) return;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      const next = ordered[(index + 1) % ordered.length];
      onSelectClaim(next.id);
      document.getElementById(`claim-btn-${next.id}`)?.focus();
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      const prev = ordered[(index - 1 + ordered.length) % ordered.length];
      onSelectClaim(prev.id);
      document.getElementById(`claim-btn-${prev.id}`)?.focus();
    }
  }

  return (
    <div className="document-body" aria-label="Checked text with highlighted claims">
      {segments.map((seg) => {
        if (seg.kind === "plain") {
          return <span key={seg.key}>{seg.value}</span>;
        }
        const verdict = verdicts[seg.claim.id];
        const meta = labelMeta(verdict?.label);
        const isSelected = selectedClaimId === seg.claim.id;
        return (
          <button
            key={seg.key}
            id={`claim-btn-${seg.claim.id}`}
            type="button"
            className={`claim-mark claim-${meta.tone}${isSelected ? " is-selected" : ""}`}
            aria-pressed={isSelected}
            aria-label={`${meta.word}: ${seg.slice}`}
            onClick={() => onSelectClaim(seg.claim.id)}
            onKeyDown={(e) => handleKeyDown(e, seg.claim.id)}
          >
            <span className="claim-badge" aria-hidden="true">
              {meta.icon} {meta.word}
            </span>
            <span className="claim-text">{seg.slice}</span>
          </button>
        );
      })}
    </div>
  );
}
