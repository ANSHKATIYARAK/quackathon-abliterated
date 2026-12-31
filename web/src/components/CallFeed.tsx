import type { LiveCallEntry } from "../types";
import { formatLatency, serviceName } from "../utils";

interface Props {
  calls: LiveCallEntry[];
  isRunning: boolean;
}

export function CallFeed({ calls, isRunning }: Props) {
  const hasFailures = calls.some((entry) => !entry.call.ok);
  const hasSuccesses = calls.some((entry) => entry.call.ok);

  return (
    <aside className="calls-panel" aria-label="Live API calls">
      <div className="panel-header">
        <h2 className="panel-title">Live source calls</h2>
        <span className="mono-meta">
          {calls.length} {calls.length === 1 ? "call" : "calls"}
        </span>
      </div>

      {hasFailures && hasSuccesses && (
        <div className="notice-banner notice-warn" role="status">
          One or more sources failed, while other sources answered normally.
        </div>
      )}

      {calls.length === 0 ? (
        <p className="muted-copy">
          {isRunning
            ? "Splitting text into claims and contacting official sources…"
            : "No external source calls were recorded for this check."}
        </p>
      ) : (
        <ol className="calls-list">
          {calls.map((entry) => {
            const { call } = entry;
            const currentName = serviceName(call.route_id);
            const fallbackName = call.fallback_for ? serviceName(call.fallback_for) : null;
            const triesText = call.attempts === 1 ? "1 try" : `${call.attempts} tries`;
            const statusText = call.ok
              ? `OK${call.status ? ` (${call.status})` : ""}`
              : `Failed${call.status ? ` (${call.status})` : ""}`;

            return (
              <li
                key={entry.key}
                className={`call-row ${call.ok ? "call-ok" : "call-failed"}`}
              >
                <div className="call-row-top">
                  <span className="call-service">
                    <span className="call-dot" aria-hidden="true">
                      {call.ok ? "●" : "▲"}
                    </span>
                    {currentName}
                  </span>
                  <span className="call-status mono-meta">{statusText}</span>
                </div>

                <div className="call-row-meta mono-meta">
                  <span>{formatLatency(call.latency_ms)}</span>
                  <span aria-hidden="true">·</span>
                  <span>{triesText}</span>
                  <span aria-hidden="true">·</span>
                  <span className="call-claim-ref">{entry.claim_id}</span>
                </div>

                {fallbackName && (
                  <p className="call-fallback">
                    {fallbackName} failed, used {currentName} instead
                  </p>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </aside>
  );
}
