import type { Claim, Verdict } from "../types";
import { isSafeHttpUrl, labelMeta, stanceMeta } from "../utils";

interface Props {
  claim: Claim | null;
  verdict: Verdict | null;
}

export function EvidenceCard({ claim, verdict }: Props) {
  if (!claim) {
    return (
      <section className="evidence-panel" aria-label="Claim evidence">
        <p className="muted-copy">Select any highlighted claim to inspect its proof and source quotes.</p>
      </section>
    );
  }

  const meta = labelMeta(verdict?.label);

  return (
    <section className="evidence-panel" aria-label="Claim evidence" aria-live="polite">
      <div className="evidence-header">
        <span className={`verdict-pill verdict-${meta.tone}`}>
          <span aria-hidden="true">{meta.icon}</span> {meta.word}
        </span>
        <span className="kind-tag mono-meta">{claim.kind}</span>
      </div>

      <h2 className="evidence-claim-text">{claim.text}</h2>

      {verdict ? (
        <>
          <p className="evidence-reason">{verdict.reason}</p>

          {verdict.conflict && (
            <div className="notice-banner notice-conflict" role="alert">
              <strong>Sources disagree:</strong> Different sources gave conflicting answers for this
              claim.
            </div>
          )}

          {verdict.evidence.length === 0 ? (
            <p className="muted-copy">No source returned settling evidence for this claim.</p>
          ) : (
            <div className="evidence-list">
              {verdict.evidence.map((item, idx) => {
                const sMeta = stanceMeta(item.stance);
                const safeLink = isSafeHttpUrl(item.url);
                return (
                  <article key={`${item.source}-${idx}`} className="evidence-item">
                    <div className="evidence-item-top">
                      <strong className="evidence-source">{item.source}</strong>
                      <div className="evidence-item-meta">
                        {item.source_date && (
                          <span className="mono-meta">{item.source_date}</span>
                        )}
                        <span className={`stance-tag stance-${item.stance}`}>
                          {sMeta.icon} {sMeta.word}
                        </span>
                      </div>
                    </div>

                    {item.warnings.length > 0 && (
                      <div className="warning-stack" role="alert">
                        {item.warnings.map((warning, wIdx) => (
                          <div key={wIdx} className="warning-box">
                            <span className="warning-label">WARNING:</span> {warning}
                          </div>
                        ))}
                      </div>
                    )}

                    {item.quote && (
                      <blockquote className="evidence-quote">{item.quote}</blockquote>
                    )}

                    <p className="evidence-why">{item.why}</p>

                    {safeLink ? (
                      <a
                        className="evidence-link"
                        href={item.url}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        Open source ({item.url})
                      </a>
                    ) : item.url ? (
                      <span className="evidence-link-plain mono-meta">{item.url}</span>
                    ) : null}
                  </article>
                );
              })}
            </div>
          )}
        </>
      ) : (
        <p className="muted-copy">Checking this claim against live sources…</p>
      )}
    </section>
  );
}
