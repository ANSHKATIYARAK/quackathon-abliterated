import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CallFeed } from "./components/CallFeed";
import { EvidenceCard } from "./components/EvidenceCard";
import { HighlightedText } from "./components/HighlightedText";
import type {
  CallEventData,
  CheckResult,
  Claim,
  ClaimsEventData,
  ErrorEventData,
  LiveCallEntry,
  Verdict,
  VerdictEventData,
} from "./types";
import {
  downloadReport,
  EXAMPLE_PRESETS,
  EXAMPLE_TEXT,
  MAX_TEXT_LENGTH,
  parseShareId,
} from "./utils";

const POLL_MS = 2500;
const MAX_MISSES = 10;
const NOT_FOUND = "We could not find a check with that link. It may have expired.";

type Phase = "idle" | "submitting" | "running" | "done" | "failed";

export function App() {
  const [inputText, setInputText] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [checkId, setCheckId] = useState<string | null>(null);
  const [checkedText, setCheckedText] = useState("");
  const [claims, setClaims] = useState<Claim[]>([]);
  const [verdicts, setVerdicts] = useState<Record<string, Verdict>>({});
  const [calls, setCalls] = useState<LiveCallEntry[]>([]);
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [streamNotice, setStreamNotice] = useState<string | null>(null);
  const [copiedShare, setCopiedShare] = useState(false);
  const [isSharedView, setIsSharedView] = useState(() => parseShareId(window.location.pathname) !== null);

  const eventSourceRef = useRef<EventSource | null>(null);
  const pollRef = useRef(0);
  const callCounterRef = useRef(0);
  const finishedRef = useRef(false);

  const closeStream = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
  }, []);

  const applyCheckResult = useCallback((result: CheckResult) => {
    setCheckId(result.id);
    setCheckedText(result.text);
    setClaims(result.claims);
    const map: Record<string, Verdict> = {};
    const collectedCalls: LiveCallEntry[] = [];
    result.verdicts.forEach((v) => {
      map[v.claim_id] = v;
      v.calls.forEach((c, idx) => {
        collectedCalls.push({
          key: `${v.claim_id}-${idx}-${c.route_id}`,
          claim_id: v.claim_id,
          call: c,
        });
      });
    });
    setVerdicts(map);
    if (collectedCalls.length > 0) {
      setCalls(collectedCalls);
    }
    if (result.claims.length > 0) {
      const firstContradicted = result.verdicts.find((v) => v.label === "contradicted")?.claim_id;
      setSelectedClaimId((prev) => prev ?? firstContradicted ?? result.claims[0].id);
    }
    if (result.status === "done") {
      finishedRef.current = true;
      setPhase("done");
      setErrorMsg(null);
    } else if (result.status === "failed") {
      finishedRef.current = true;
      setPhase("failed");
      setErrorMsg(result.error || "This check failed.");
    } else {
      setPhase("running");
    }
  }, []);

  const loadSnapshot = useCallback(
    async (id: string, quiet = false): Promise<CheckResult | "missing" | null> => {
      function fail(message: string) {
        if (quiet) return;
        setPhase("failed");
        setErrorMsg(message);
      }
      try {
        const resp = await fetch(`/api/checks/${encodeURIComponent(id)}`);
        if (resp.status === 404) {
          fail(NOT_FOUND);
          return "missing";
        }
        if (!resp.ok) {
          fail(`The Receipts API returned HTTP ${resp.status}.`);
          return null;
        }
        return (await resp.json()) as CheckResult;
      } catch {
        fail("Cannot reach the Receipts API. Check that the server is running.");
        return null;
      }
    },
    [],
  );

  const stopPolling = useCallback(() => {
    pollRef.current += 1;
  }, []);

  // The live stream dropped: ask for the saved result until the check ends.
  const pollUntilDone = useCallback(
    async (id: string) => {
      pollRef.current += 1;
      const mine = pollRef.current;
      let misses = 0;
      setStreamNotice("Live updates dropped. Still checking…");
      while (true) {
        const snap = await loadSnapshot(id, true);
        if (pollRef.current !== mine) return;
        if (snap === "missing") {
          setStreamNotice(null);
          setPhase("failed");
          setErrorMsg(NOT_FOUND);
          return;
        }
        if (snap) {
          misses = 0;
          applyCheckResult(snap);
          if (snap.status !== "running") {
            setStreamNotice(null);
            return;
          }
        } else {
          misses += 1;
          if (misses >= MAX_MISSES) {
            setStreamNotice(null);
            setPhase("failed");
            setErrorMsg("Cannot reach the Receipts API. Check your connection and try again.");
            return;
          }
        }
        await new Promise((resolve) => window.setTimeout(resolve, POLL_MS));
        if (pollRef.current !== mine) return;
      }
    },
    [applyCheckResult, loadSnapshot],
  );

  const openStream = useCallback(
    (id: string) => {
      closeStream();
      finishedRef.current = false;
      const es = new EventSource(`/api/checks/${encodeURIComponent(id)}/events`);
      eventSourceRef.current = es;

      es.addEventListener("claims", (event) => {
        const data = JSON.parse((event as MessageEvent).data) as ClaimsEventData;
        setCheckedText(data.text);
        setClaims(data.claims);
        if (data.claims.length > 0) {
          setSelectedClaimId((prev) => prev ?? data.claims[0].id);
        }
      });

      es.addEventListener("call", (event) => {
        const data = JSON.parse((event as MessageEvent).data) as CallEventData;
        callCounterRef.current += 1;
        setCalls((prev) => [
          ...prev,
          {
            key: `live-${callCounterRef.current}-${data.claim_id}-${data.call.route_id}`,
            claim_id: data.claim_id,
            call: data.call,
          },
        ]);
      });

      es.addEventListener("verdict", (event) => {
        const data = JSON.parse((event as MessageEvent).data) as VerdictEventData;
        setVerdicts((prev) => ({ ...prev, [data.verdict.claim_id]: data.verdict }));
        if (data.verdict.label === "contradicted") {
          setSelectedClaimId((prev) => prev ?? data.verdict.claim_id);
        }
      });

      es.addEventListener("done", () => {
        finishedRef.current = true;
        closeStream();
        setPhase("done");
      });

      es.addEventListener("error", (event) => {
        const msgEvent = event as MessageEvent;
        if (msgEvent.data) {
          try {
            const parsed = JSON.parse(msgEvent.data) as ErrorEventData;
            finishedRef.current = true;
            closeStream();
            setPhase("failed");
            setErrorMsg(parsed.message || "The check failed.");
            return;
          } catch {
            // Fall through to connection drop recovery.
          }
        }
        if (finishedRef.current) return;
        closeStream();
        void pollUntilDone(id);
      });
    },
    [closeStream, pollUntilDone],
  );

  useEffect(() => {
    const shareId = parseShareId(window.location.pathname);
    if (!shareId) return undefined;
    setIsSharedView(true);
    setPhase("running");
    let left = false;
    void loadSnapshot(shareId).then((snap) => {
      if (left || !snap || snap === "missing") return;
      applyCheckResult(snap);
      if (snap.status === "running") {
        setCalls([]); // the stream replays every call from the start
        openStream(shareId);
      }
    });
    return () => {
      left = true;
      stopPolling();
      closeStream();
    };
  }, [applyCheckResult, closeStream, loadSnapshot, openStream, stopPolling]);

  const trimmedLen = inputText.trim().length;
  const isTooLong = inputText.length > MAX_TEXT_LENGTH;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setStreamNotice(null);
    setCopiedShare(false);

    if (trimmedLen === 0) {
      setErrorMsg("Paste an AI answer first before checking.");
      return;
    }
    if (isTooLong) {
      setErrorMsg(
        `This text is ${inputText.length.toLocaleString()} characters long. The limit is ${MAX_TEXT_LENGTH.toLocaleString()} characters.`,
      );
      return;
    }

    stopPolling();
    closeStream();
    setPhase("submitting");
    setCheckId(null);
    setCheckedText("");
    setClaims([]);
    setVerdicts({});
    setCalls([]);
    setSelectedClaimId(null);

    try {
      const resp = await fetch("/api/checks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: inputText }),
      });

      if (!resp.ok) {
        let detail = `The Receipts API returned HTTP ${resp.status}.`;
        try {
          const body = (await resp.json()) as { detail?: string };
          if (typeof body.detail === "string" && body.detail) {
            detail = body.detail;
          }
        } catch {
          // Ignore non-JSON error body.
        }
        setPhase("failed");
        setErrorMsg(detail);
        return;
      }

      const data = (await resp.json()) as { id: string };
      setCheckId(data.id);
      setPhase("running");
      openStream(data.id);
    } catch {
      setPhase("failed");
      setErrorMsg("Cannot reach the Receipts API. Check that the backend server is running.");
    }
  }

  function handleResetToHome() {
    stopPolling();
    closeStream();
    setIsSharedView(false);
    setPhase("idle");
    setCheckId(null);
    setCheckedText("");
    setClaims([]);
    setVerdicts({});
    setCalls([]);
    setSelectedClaimId(null);
    setErrorMsg(null);
    setStreamNotice(null);
    setCopiedShare(false);
    if (window.location.pathname !== "/") {
      window.history.pushState({}, "", "/");
    }
  }

  const currentResult: CheckResult | null = useMemo(() => {
    if (!checkId) return null;
    return {
      id: checkId,
      text: checkedText,
      status: phase === "done" ? "done" : phase === "failed" ? "failed" : "running",
      claims,
      verdicts: claims.map((c) => verdicts[c.id]).filter((v): v is Verdict => Boolean(v)),
      error: errorMsg,
    };
  }, [checkId, checkedText, phase, claims, verdicts, errorMsg]);

  const counts = useMemo(() => {
    const summary = { supported: 0, contradicted: 0, no_proof: 0, pending: 0 };
    for (const c of claims) {
      const v = verdicts[c.id];
      if (!v) summary.pending += 1;
      else summary[v.label] += 1;
    }
    return summary;
  }, [claims, verdicts]);

  const selectedClaim = claims.find((c) => c.id === selectedClaimId) ?? null;
  const selectedVerdict = selectedClaim ? verdicts[selectedClaim.id] ?? null : null;

  async function handleCopyShareLink() {
    if (!checkId) return;
    const shareUrl = `${window.location.origin}/c/${encodeURIComponent(checkId)}`;
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopiedShare(true);
      window.setTimeout(() => setCopiedShare(false), 2500);
    } catch {
      window.history.pushState({}, "", `/c/${encodeURIComponent(checkId)}`);
      setCopiedShare(true);
    }
  }

  const hasResultsView = phase === "running" || phase === "done" || checkedText.length > 0;

  return (
    <div className="page-shell">
      <header className="masthead">
        <div className="masthead-inner">
          <div>
            <a
              href="/"
              className="brand"
              onClick={(e) => {
                e.preventDefault();
                handleResetToHome();
              }}
            >
              Receipts
            </a>
            <p className="tagline">
              Check every claim in an AI answer against live official sources.
            </p>
          </div>
          {isSharedView && (
            <button type="button" className="btn-secondary" onClick={handleResetToHome}>
              Check another text
            </button>
          )}
        </div>
      </header>

      <main className="main-content">
        {!isSharedView && (
          <section className="paste-section" aria-label="Paste text to check">
            <form onSubmit={handleSubmit}>
              <label htmlFor="ai-answer-input" className="field-label">
                Paste an AI answer
              </label>
              <textarea
                id="ai-answer-input"
                className={`paste-box${isTooLong ? " paste-box-error" : ""}`}
                rows={6}
                placeholder="Paste a paragraph from ChatGPT, Claude, or any AI tool. Receipts splits it into claims and verifies each one against official sources."
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                disabled={phase === "submitting"}
              />
              <div className="form-bar">
                <div className="form-actions">
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={phase === "submitting" || trimmedLen === 0 || isTooLong}
                  >
                    {phase === "submitting" ? "Starting check…" : "Check"}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setInputText(EXAMPLE_TEXT);
                      setErrorMsg(null);
                    }}
                    disabled={phase === "submitting"}
                  >
                    Try example
                  </button>
                </div>
                <span
                  className={`char-count mono-meta${isTooLong ? " char-count-over" : ""}`}
                  aria-live="polite"
                >
                  {inputText.length.toLocaleString()} / {MAX_TEXT_LENGTH.toLocaleString()}
                </span>
              </div>
              <div className="preset-bar" aria-label="Curated sneaky examples">
                <span className="preset-label mono-meta">Try a preset:</span>
                {EXAMPLE_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    className="btn-preset"
                    onClick={() => {
                      setInputText(preset.text);
                      setErrorMsg(null);
                    }}
                    disabled={phase === "submitting"}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </form>
          </section>
        )}

        {errorMsg && (
          <div className="notice-banner notice-error" role="alert">
            <div>
              <strong>Could not complete check:</strong> {errorMsg}
            </div>
            {!isSharedView && trimmedLen > 0 && !isTooLong && (
              <button
                type="button"
                className="btn-inline"
                onClick={(e) => void handleSubmit(e as unknown as React.FormEvent)}
              >
                Try again
              </button>
            )}
          </div>
        )}

        {streamNotice && (
          <div className="notice-banner notice-info" role="status">
            {streamNotice}
          </div>
        )}

        {hasResultsView && (
          <>
            <section className="summary-strip" aria-label="Check summary">
              <div className="summary-counts">
                <span className="summary-item tone-supported">
                  ✓ {counts.supported} supported
                </span>
                <span className="summary-item tone-contradicted">
                  ✕ {counts.contradicted} contradicted
                </span>
                <span className="summary-item tone-no_proof">
                  ? {counts.no_proof} no proof
                </span>
                {counts.pending > 0 && (
                  <span className="summary-item tone-checking">
                    … {counts.pending} checking
                  </span>
                )}
              </div>

              {phase === "done" && currentResult && (
                <div className="summary-actions">
                  <button type="button" className="btn-secondary" onClick={handleCopyShareLink}>
                    {copiedShare ? "Copied share link" : "Share link"}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => downloadReport(currentResult)}
                  >
                    Download report
                  </button>
                </div>
              )}
            </section>

            <div className="workspace-grid">
              <div className="primary-column">
                <section className="document-card" aria-label="Highlighted claims">
                  <div className="panel-header">
                    <h2 className="panel-title">Checked text</h2>
                    <span className="mono-meta">
                      {claims.length} {claims.length === 1 ? "claim" : "claims"}
                    </span>
                  </div>

                  {phase === "done" && claims.length === 0 ? (
                    <div className="empty-state">
                      <h3>No checkable claims found</h3>
                      <p className="muted-copy">
                        This text did not contain specific factual claims (such as dates, figures,
                        papers, packages, or company facts) that can be verified against a source.
                      </p>
                    </div>
                  ) : checkedText ? (
                    <>
                      <HighlightedText
                        text={checkedText}
                        claims={claims}
                        verdicts={verdicts}
                        selectedClaimId={selectedClaimId}
                        onSelectClaim={setSelectedClaimId}
                      />
                      <p className="keyboard-hint">
                        Click any highlighted claim (or use Tab and Arrow keys) to inspect its
                        evidence.
                      </p>
                    </>
                  ) : (
                    <p className="muted-copy">Reading text and splitting into claims…</p>
                  )}
                </section>

                <EvidenceCard claim={selectedClaim} verdict={selectedVerdict} />
              </div>

              <CallFeed calls={calls} isRunning={phase === "running"} />
            </div>
          </>
        )}
      </main>
    </div>
  );
}
