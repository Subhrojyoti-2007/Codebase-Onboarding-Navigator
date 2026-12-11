import { useState } from "react";
import { CheckCircle2, AlertTriangle, ExternalLink, Search, Sparkles } from "lucide-react";

import { BorderBeamButton } from "@/components/ui/border-beam-button";
import { navigatorApi } from "@/lib/api";
import type { AskResponse } from "@/types/navigator";

interface Props {
  repoId: string;
  onJumpToFile: (filePath: string) => void;
}

export function GraphRAGPanel({ repoId, onJumpToFile }: Props) {
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AskResponse | null>(null);

  const runAsk = async (overrideQuery?: string) => {
    const q = (overrideQuery ?? query).trim();
    if (!repoId || !q) return;
    if (overrideQuery) setQuery(overrideQuery);
    setLoading(true);
    setError(null);
    try {
      const res = await navigatorApi.askRepo(repoId, q, 6);
      setResult(res);
    } catch (e: any) {
      setError(e?.message || "Failed to query GraphRAG engine");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && runAsk()}
          placeholder="Where is STRIPE_WEBHOOK_SECRET validated? or Where is rate limiting enforced for API keys?"
          className="min-w-[260px] flex-1 rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] px-3.5 py-2 text-sm text-[#141414] outline-none placeholder:text-[#9c9a94] focus:border-[#141414]"
        />
        <BorderBeamButton
          variant="obsidian"
          size="default"
          beamDuration={4}
          beamSize={28}
          hoverSpeedup
          onClick={() => runAsk()}
          disabled={!repoId}
          isLoading={loading}
          leftIcon={<Sparkles className="h-4 w-4" />}
        >
          Ask GraphRAG
        </BorderBeamButton>
      </div>

      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-[#7d7c79]">Try:</span>
        <BorderBeamButton
          variant="ivory"
          size="sm"
          beamDuration={5}
          beamSize={22}
          hoverSpeedup
          onClick={() => runAsk("Where is STRIPE_WEBHOOK_SECRET validated?")}
        >
          Where is STRIPE_WEBHOOK_SECRET validated?
        </BorderBeamButton>
        <BorderBeamButton
          variant="ivory"
          size="sm"
          beamDuration={5}
          beamSize={22}
          hoverSpeedup
          onClick={() =>
            runAsk("How does an incoming request flow from gateway to auth and billing?")
          }
        >
          Trace gateway request flow
        </BorderBeamButton>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4">
          {/* Decomposition + Answer + Citations */}
          <div className="space-y-3 rounded-2xl border border-[#ebe9e4] bg-[#fdfcfa] p-5">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="rounded-full border border-[#dcd3ff] bg-[#f3f0ff] px-2.5 py-0.5 font-medium text-[#5338b8]">
                Intent: {result.decomposition.intent}
              </span>
              <span className="rounded-full border border-[#e2dfd7] bg-white px-2.5 py-0.5 text-[#5c5a55]">
                {result.model_used}
              </span>
              {result.decomposition.keywords.map((k) => (
                <span
                  key={k}
                  className="rounded-full border border-[#cde8b5] bg-[#eef8e6] px-2.5 py-0.5 text-[#2f6f1e]"
                >
                  {k}
                </span>
              ))}
              {result.decomposition.expanded_terms.map((k) => (
                <span
                  key={k}
                  className="rounded-full border border-[#ffd8ad] bg-[#fff4e6] px-2.5 py-0.5 text-[#a35208]"
                >
                  +{k}
                </span>
              ))}
            </div>

            <div>
              <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-[#7d7c79]">
                Grounded Answer
              </h4>
              <p className="text-sm leading-relaxed text-[#191919]">{result.answer}</p>
            </div>

            <div>
              <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#7d7c79]">
                Verified Inline Citations (Click to Jump to Architecture Map)
              </h4>
              <div className="flex flex-wrap gap-2">
                {result.citations.map((c, idx) => (
                  <div
                    key={`${c.file_path}:${c.start_line}-${idx}`}
                    className="inline-flex items-center gap-2 rounded-xl border border-[#e6e3dc] bg-white px-2.5 py-1 text-xs shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
                  >
                    {c.verified ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                    ) : (
                      <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                    )}
                    <button
                      onClick={() => onJumpToFile(c.file_path)}
                      className="font-mono font-medium text-[#141414] hover:underline"
                    >
                      {c.file_path}:{c.start_line}-{c.end_line}
                    </button>
                    {c.symbol_name && (
                      <span className="rounded-full bg-[#f3f1ec] px-2 py-0.5 text-[10px] text-[#5c5a55]">
                        {c.symbol_name}
                      </span>
                    )}
                    {c.github_url && (
                      <a
                        href={c.github_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[#7d7c79] hover:text-[#141414]"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#7d7c79]">
                1–2 Hop Graph Expansion (Wiring &amp; Callers)
              </h4>
              {result.graph_expanded_nodes.length ? (
                <div className="space-y-1.5 text-xs">
                  {result.graph_expanded_nodes.map((g, i) => (
                    <div key={`${g.file_path}-${i}`} className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          g.relation.startsWith("upstream")
                            ? "border border-[#cde1ff] bg-[#edf5ff] text-[#1d5ec4]"
                            : "border border-[#ffd8ad] bg-[#fff4e6] text-[#a35208]"
                        }`}
                      >
                        Hop {g.hop}: {g.relation}
                      </span>
                      <button
                        onClick={() => onJumpToFile(g.file_path)}
                        className="font-mono font-medium text-[#141414] hover:underline"
                      >
                        {g.file_path}
                      </button>
                      <span className="text-[#6f6e6b]">
                        (via {g.via_file}) — {g.summary || g.role}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-[#8b8a87]">No additional graph hops required.</div>
              )}
            </div>
          </div>

          {/* Supporting Retrieved Chunks */}
          <div className="space-y-2.5">
            <h4 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#7d7c79]">
              <Search className="h-3.5 w-3.5" />
              Retrieved AST Chunks (Vector + BM25 RRF)
            </h4>
            {result.retrieved_chunks.map((h) => (
              <div
                key={h.chunk_id}
                className="rounded-2xl border border-[#ebe9e4] bg-white p-3.5 text-xs shadow-[0_1px_3px_rgba(0,0,0,0.03)]"
              >
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={() => onJumpToFile(h.file_path)}
                      className="font-mono font-semibold text-[#141414] hover:underline"
                    >
                      {h.file_path}:{h.start_line}-{h.end_line}
                    </button>
                    <span className="rounded-full bg-[#f3f1ec] px-2.5 py-0.5 text-[#5c5a55]">
                      {h.domain_name}
                    </span>
                    {h.symbol_name && (
                      <span className="rounded-full border border-[#dcd3ff] bg-[#f3f0ff] px-2.5 py-0.5 text-[#5338b8]">
                        {h.symbol_name}
                      </span>
                    )}
                  </div>
                  <span className="rounded-full border border-[#cde8b5] bg-[#eef8e6] px-2.5 py-0.5 text-[#2f6f1e]">
                    RRF={h.score} (vec={h.vector_rank ?? "-"}, lex={h.lexical_rank ?? "-"})
                  </span>
                </div>
                <pre className="overflow-x-auto rounded-xl border border-[#ebe9e4] bg-[#fbfaf7] p-3 text-[11px] text-[#262626]">
                  {h.snippet}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
