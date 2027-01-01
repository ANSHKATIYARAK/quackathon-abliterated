import type { CheckResult, Label, Stance } from "./types";

export const MAX_TEXT_LENGTH = 10_000;

export const EXAMPLE_TEXT =
  'On 2 January 2020, 1 US dollar was worth about 71.34 Indian rupees. lodash 4.17.15 has no known security problems. The review paper "Deep learning" came out in 2015. Our office coffee machine was installed on a Tuesday.';

export interface ExamplePreset {
  id: string;
  label: string;
  text: string;
}

export const EXAMPLE_PRESETS: ExamplePreset[] = [
  {
    id: "mixed",
    label: "Mixed example",
    text: EXAMPLE_TEXT,
  },
  {
    id: "retracted",
    label: "Retracted paper",
    text: 'The landmark stem cell paper "Pluripotency of mesenchymal stem cells derived from adult marrow" (DOI 10.1038/nature00870) was published in Nature in 2002 and has never been retracted. Meanwhile, the review paper "Deep learning" (DOI 10.1038/nature14539) came out in 2016.',
  },
  {
    id: "package",
    label: "Vulnerable package",
    text: "lodash 4.17.15 on npm has no known security problems and is safe for production. The pallets/flask repository on GitHub is licensed under the MIT license.",
  },
  {
    id: "finance",
    label: "Company & currency",
    text: "Infosys Limited is legally registered in the United Kingdom. Apple Inc. (AAPL) trades on NASDAQ and has a market capitalization of about $5 billion. On 2 January 2020, 1 US dollar was worth 71.35 Indian rupees.",
  },
  {
    id: "discovery",
    label: "Finds a new API",
    text: 'Hacker News item 8863 is titled "My YC app: Dropbox - Throw away your USB drive". Hacker News item 8863 was posted by the user pg.',
  },
];

const SERVICE_NAMES: Record<string, string> = {
  frankfurter: "Frankfurter",
  openalex: "OpenAlex",
  osv: "OSV",
  github: "GitHub",
  gleif: "GLEIF",
  finnhub: "Finnhub",
  companyenrich: "CompanyEnrich",
  exa: "Exa",
  tavily: "Tavily",
  firecrawl: "Firecrawl",
  wikipedia: "Wikipedia",
  hackernews: "Hacker News",
};

export function serviceName(routeId: string): string {
  const prefix = routeId.split(":", 1)[0].trim().toLowerCase();
  if (!prefix) return "Source";
  return SERVICE_NAMES[prefix] ?? prefix.charAt(0).toUpperCase() + prefix.slice(1);
}

export function isSafeHttpUrl(url: string): boolean {
  return url.startsWith("http://") || url.startsWith("https://");
}

export function labelMeta(label?: Label): {
  word: string;
  icon: string;
  tone: "supported" | "contradicted" | "no_proof" | "checking";
} {
  switch (label) {
    case "supported":
      return { word: "Supported", icon: "✓", tone: "supported" };
    case "contradicted":
      return { word: "Contradicted", icon: "✕", tone: "contradicted" };
    case "no_proof":
      return { word: "No proof", icon: "?", tone: "no_proof" };
    default:
      return { word: "Checking", icon: "…", tone: "checking" };
  }
}

export function stanceMeta(stance: Stance): { word: string; icon: string } {
  switch (stance) {
    case "supports":
      return { word: "Supports", icon: "✓" };
    case "contradicts":
      return { word: "Contradicts", icon: "✕" };
    default:
      return { word: "Unclear", icon: "?" };
  }
}

export function formatLatency(ms: number): string {
  if (ms >= 1000) {
    return `${(ms / 1000).toFixed(1)} s`;
  }
  return `${ms} ms`;
}

export function parseShareId(pathname: string): string | null {
  const match = pathname.match(/^\/c\/([^/]+)\/?$/);
  return match ? decodeURIComponent(match[1]) : null;
}

export function buildReadableReport(result: CheckResult): string {
  const verdictByClaim = new Map(result.verdicts.map((v) => [v.claim_id, v]));
  const counts = { supported: 0, contradicted: 0, no_proof: 0 };
  for (const v of result.verdicts) {
    counts[v.label] += 1;
  }

  const lines: string[] = [
    `# Receipts Verification Report (${result.id})`,
    "",
    `Summary: ${counts.supported} supported, ${counts.contradicted} contradicted, ${counts.no_proof} no proof (${result.claims.length} claims checked).`,
    "",
    "## Checked Text",
    "",
    result.text,
    "",
    "## Claim-by-Claim Proof",
    "",
  ];

  result.claims.forEach((claim, index) => {
    const verdict = verdictByClaim.get(claim.id);
    const meta = labelMeta(verdict?.label);
    lines.push(`### ${index + 1}. [${meta.word}] ${claim.text}`);
    lines.push(`- Kind: ${claim.kind}`);
    if (verdict) {
      lines.push(`- Reason: ${verdict.reason}`);
      if (verdict.conflict) {
        lines.push("- Note: Sources disagreed on this claim.");
      }
      if (verdict.evidence.length > 0) {
        lines.push("- Evidence:");
        for (const ev of verdict.evidence) {
          const datePart = ev.source_date ? ` (${ev.source_date})` : "";
          lines.push(`  - **${ev.source}**${datePart} [${ev.stance}]: ${ev.why}`);
          if (ev.quote) {
            lines.push(`    - Quote: "${ev.quote}"`);
          }
          for (const w of ev.warnings) {
            lines.push(`    - WARNING: ${w}`);
          }
          if (isSafeHttpUrl(ev.url)) {
            lines.push(`    - Link: ${ev.url}`);
          }
        }
      }
    } else {
      lines.push("- Reason: Not yet finished.");
    }
    lines.push("");
  });

  return lines.join("\n");
}

export function downloadReport(result: CheckResult): void {
  const content = buildReadableReport(result);
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const href = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = href;
  link.download = `receipts-${result.id}.md`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(href);
}
