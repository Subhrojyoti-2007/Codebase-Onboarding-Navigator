import { useState } from "react";
import { BorderBeamButton } from "@/components/ui/border-beam-button";
import { navigatorApi } from "@/lib/api";
import type { SearchHit } from "@/types/navigator";

interface Props {
  stage: "s1" | "s2" | "s3" | "s4" | "s5";
  repoId: string;
  acquisition: Record<string, any> | null;
  ast: Record<string, any> | null;
  graph: Record<string, any> | null;
  domains: Record<string, any> | null;
  indexData: Record<string, any> | null;
  onJumpToFile: (filePath: string) => void;
}

export function StagesInspector({
  stage,
  repoId,
  acquisition,
  ast,
  graph,
  domains,
  indexData,
  onJumpToFile,
}: Props) {
  const [searchQ, setSearchQ] = useState("");
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);

  const runDirectSearch = async () => {
    if (!repoId || !searchQ.trim()) return;
    const res = await navigatorApi.searchRepo(repoId, searchQ.trim(), 6);
    setSearchHits(res.hits);
  };

  if (stage === "s1") {
    if (!acquisition) return <div className="text-sm text-[#7d7c79]">No Stage 1 data loaded yet.</div>;
    const reasons = Object.entries(acquisition.filter_reasons || {});
    const hot: string[] = acquisition.hot_files || [];
    const files: any[] = acquisition.files || [];
    return (
      <div className="space-y-4 text-xs">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <Kpi label="Method" value={acquisition.acquisition_method} />
          <Kpi label="Commit SHA" value={(acquisition.commit_sha || "N/A").slice(0, 8)} />
          <Kpi label="Total Scanned" value={acquisition.total_scanned} />
          <Kpi label="Kept Source Files" value={files.length} />
          <Kpi label="Filtered Noise" value={acquisition.filtered_out} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-[#1b1b1b]">Noise Filter Breakdown:</span>
          {reasons.length ? (
            reasons.map(([k, v]) => (
              <span
                key={k}
                className="rounded-full border border-[#ffd8ad] bg-[#fff4e6] px-2.5 py-0.5 text-[#a35208]"
              >
                {k}: {String(v)}
              </span>
            ))
          ) : (
            <span className="text-[#8b8a87]">None</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-[#1b1b1b]">Hot Files (Git Churn):</span>
          {hot.length ? (
            hot.map((f) => (
              <span
                key={f}
                className="rounded-full border border-[#f5c2d1] bg-[#fff0f4] px-2.5 py-0.5 text-[#9c2a4d]"
              >
                🔥 {f}
              </span>
            ))
          ) : (
            <span className="text-[#8b8a87]">No hot files flagged</span>
          )}
        </div>
        <div className="max-h-80 overflow-y-auto rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-2">
          <table className="w-full text-left">
            <thead className="text-[#7d7c79]">
              <tr>
                <th className="p-1.5">File</th>
                <th className="p-1.5">Lang</th>
                <th className="p-1.5">Lines</th>
                <th className="p-1.5">Commits</th>
              </tr>
            </thead>
            <tbody>
              {files.slice(0, 120).map((f) => (
                <tr key={f.rel_path} className="border-t border-[#ebe9e4]">
                  <td className="p-1.5 font-mono text-[#141414]">{f.rel_path}</td>
                  <td className="p-1.5 text-[#5c5a55]">{f.language}</td>
                  <td className="p-1.5 text-[#5c5a55]">{f.line_count}</td>
                  <td className="p-1.5 text-[#5c5a55]">{f.churn?.commit_count ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  if (stage === "s2") {
    if (!ast) return <div className="text-sm text-[#7d7c79]">No Stage 2 AST data loaded yet.</div>;
    const files = Object.values(ast.files || {}) as any[];
    const defs = files.flatMap((fp) => fp.definitions || []);
    const imps = files.flatMap((fp) =>
      (fp.imports || []).map((imp: any) => ({ file: fp.file_path, ...imp }))
    );
    const barrelCount = imps.filter((i) => i.via_barrel).length;
    return (
      <div className="space-y-4 text-xs">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <Kpi label="AST Files" value={files.length} />
          <Kpi label="Definitions" value={ast.total_definitions} />
          <Kpi label="References" value={ast.total_references} />
          <Kpi label="Resolved Imports" value={ast.resolved_imports} />
          <Kpi label="Barrel Re-exports" value={barrelCount} />
        </div>
        <div className="max-h-64 overflow-y-auto rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-2">
          <table className="w-full text-left">
            <thead className="text-[#7d7c79]">
              <tr>
                <th className="p-1.5">Kind</th>
                <th className="p-1.5">Symbol</th>
                <th className="p-1.5">Location</th>
              </tr>
            </thead>
            <tbody>
              {defs.slice(0, 100).map((d, idx) => (
                <tr key={idx} className="border-t border-[#ebe9e4]">
                  <td className="p-1.5 font-medium text-[#5338b8]">{d.kind}</td>
                  <td className="p-1.5 font-semibold text-[#141414]">{d.qualified_name}</td>
                  <td className="p-1.5 font-mono text-[#6f6e6b]">
                    {d.file_path}:{d.start_line}-{d.end_line}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="max-h-64 overflow-y-auto rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-2">
          <table className="w-full text-left">
            <thead className="text-[#7d7c79]">
              <tr>
                <th className="p-1.5">Source</th>
                <th className="p-1.5">Specifier</th>
                <th className="p-1.5">True Target</th>
                <th className="p-1.5">Via Barrel</th>
              </tr>
            </thead>
            <tbody>
              {imps.slice(0, 100).map((i, idx) => (
                <tr key={idx} className="border-t border-[#ebe9e4]">
                  <td className="p-1.5 font-mono text-[#1b1b1b]">{i.file}</td>
                  <td className="p-1.5 font-mono text-[#6f6e6b]">{i.raw_specifier}</td>
                  <td className="p-1.5 font-mono text-[#2f6f1e]">{i.resolved_file || "-"}</td>
                  <td className="p-1.5 font-mono text-[#5338b8]">{i.via_barrel || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  if (stage === "s3") {
    if (!graph) return <div className="text-sm text-[#7d7c79]">No Stage 3 Graph data loaded yet.</div>;
    const s = graph.summary;
    const kr = s.keystone_report;
    return (
      <div className="space-y-4 text-xs">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Kpi label="Total Nodes" value={s.node_count} />
          <Kpi label="Total Edges" value={s.edge_count} />
          <Kpi label="IMPORTS Edges" value={s.edge_counts_by_kind?.IMPORTS ?? 0} />
          <Kpi label="EXPOSES_ROUTE" value={s.edge_counts_by_kind?.EXPOSES_ROUTE ?? 0} />
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          <KeystoneCard
            title="Foundational Utilities (PageRank / In-degree)"
            items={kr.foundational_pagerank}
            metric="pagerank"
            onJump={onJumpToFile}
          />
          <KeystoneCard
            title="Orchestrators & Entry Points (Out-degree)"
            items={kr.orchestrators_out_degree}
            metric="out_degree"
            onJump={onJumpToFile}
          />
          <KeystoneCard
            title="Bridge Modules (Betweenness)"
            items={kr.bridges_betweenness}
            metric="betweenness"
            onJump={onJumpToFile}
          />
          <KeystoneCard
            title="Hot Files (Churn)"
            items={kr.hot_files}
            metric="churn_commits"
            onJump={onJumpToFile}
          />
        </div>
      </div>
    );
  }

  if (stage === "s4") {
    if (!domains) return <div className="text-sm text-[#7d7c79]">No Stage 4 Summarization data loaded yet.</div>;
    const doms: any[] = domains.domains || [];
    const fileSums = Object.values(domains.file_summaries || {}) as any[];
    return (
      <div className="space-y-4 text-xs">
        <div className="rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-4 text-sm text-[#191919]">
          {domains.architecture_overview}
        </div>
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
          {doms.map((d) => (
            <div key={d.domain_id} className="rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-3.5">
              <div className="font-semibold text-[#141414]">
                {d.name} <span className="text-[#7d7c79]">({d.files.length} files)</span>
              </div>
              <p className="mt-1 text-[#5c5a55]">{d.description}</p>
            </div>
          ))}
        </div>
        <div className="max-h-72 overflow-y-auto rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-2">
          <table className="w-full text-left">
            <thead className="text-[#7d7c79]">
              <tr>
                <th className="p-1.5">File</th>
                <th className="p-1.5">Responsibility</th>
                <th className="p-1.5">Side Effects</th>
              </tr>
            </thead>
            <tbody>
              {fileSums.slice(0, 80).map((fs) => (
                <tr key={fs.file_path} className="border-t border-[#ebe9e4]">
                  <td className="p-1.5 font-mono text-[#141414]">{fs.file_path}</td>
                  <td className="p-1.5 text-[#2c2c2c]">{fs.responsibility}</td>
                  <td className="p-1.5 text-[#6f6e6b]">{fs.side_effects}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  // Stage 5
  return (
    <div className="space-y-4 text-xs">
      <div className="flex flex-wrap gap-2">
        <input
          type="text"
          value={searchQ}
          onChange={(e) => setSearchQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && runDirectSearch()}
          placeholder="Direct Hybrid Search (Vector + BM25)..."
          className="min-w-[240px] flex-1 rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] px-3.5 py-2 text-sm text-[#141414] outline-none placeholder:text-[#9c9a94] focus:border-[#141414]"
        />
        <BorderBeamButton
          variant="obsidian"
          size="default"
          beamDuration={4}
          beamSize={28}
          hoverSpeedup
          onClick={runDirectSearch}
        >
          Hybrid Search
        </BorderBeamButton>
      </div>
      {searchHits.map((h) => (
        <div key={h.chunk_id} className="rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-3">
          <div className="mb-1 flex justify-between">
            <button onClick={() => onJumpToFile(h.file_path)} className="font-mono font-medium text-[#141414] hover:underline">
              {h.file_path}:{h.start_line}-{h.end_line}
            </button>
            <span className="text-[#2f6f1e]">
              RRF={h.score} (vec={h.vector_rank ?? "-"}, lex={h.lexical_rank ?? "-"})
            </span>
          </div>
          <pre className="overflow-x-auto text-[11px] text-[#2c2c2c]">{h.snippet}</pre>
        </div>
      ))}
      {indexData ? (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Kpi label="AST Chunks" value={indexData.stats?.total_chunks ?? 0} />
            <Kpi label="Vector Backend" value={indexData.stats?.vector_backend ?? "-"} />
            <Kpi label="Lexical Backend" value={indexData.stats?.lexical_backend ?? "-"} />
            <Kpi label="Embedding Provider" value={indexData.stats?.embedding_provider ?? "-"} />
          </div>
          <div className="max-h-72 space-y-2 overflow-y-auto rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-3">
            {(indexData.chunks || []).map((c: any) => (
              <div key={c.chunk_id} className="border-b border-[#ebe9e4] pb-2">
                <div className="font-mono font-medium text-[#141414]">
                  {c.file_path}:{c.start_line}-{c.end_line} ({c.symbol_kind} {c.symbol_name})
                </div>
                <pre className="mt-1 overflow-x-auto text-[11px] text-[#4a4946]">
                  {(c.code_text || "").slice(0, 350)}
                </pre>
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="text-[#7d7c79]">No Stage 5 Dual Index data loaded yet (run ingestion to completion).</div>
      )}
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-3.5">
      <div className="font-serif text-xl font-medium text-[#141414]">{value}</div>
      <div className="text-[11px] text-[#7d7c79]">{label}</div>
    </div>
  );
}

function KeystoneCard({
  title,
  items,
  metric,
  onJump,
}: {
  title: string;
  items: any[];
  metric: string;
  onJump: (p: string) => void;
}) {
  return (
    <div className="rounded-xl border border-[#ebe9e4] bg-[#fdfcfa] p-3.5">
      <h4 className="mb-2 font-semibold text-[#141414]">{title}</h4>
      {items?.length ? (
        <table className="w-full text-left">
          <thead className="text-[#7d7c79]">
            <tr>
              <th>File</th>
              <th>Score</th>
              <th>In</th>
              <th>Out</th>
            </tr>
          </thead>
          <tbody>
            {items.slice(0, 8).map((m) => (
              <tr key={m.file_path} className="border-t border-[#ebe9e4]">
                <td className="py-1">
                  <button
                    onClick={() => onJump(m.file_path)}
                    className="font-mono font-medium text-[#141414] hover:underline"
                  >
                    {m.file_path}
                  </button>
                </td>
                <td className="py-1 text-[#5c5a55]">
                  {typeof m[metric] === "number" &&
                  metric !== "out_degree" &&
                  metric !== "churn_commits"
                    ? m[metric].toFixed(4)
                    : m[metric]}
                </td>
                <td className="py-1 text-[#5c5a55]">{m.in_degree}</td>
                <td className="py-1 text-[#5c5a55]">{m.out_degree}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="text-[#8b8a87]">No entries.</div>
      )}
    </div>
  );
}
