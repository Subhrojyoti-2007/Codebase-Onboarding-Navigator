import { useEffect, useMemo, useState } from "react";
import ELK from "elkjs/lib/elk.bundled.js";
import {
  ArrowRight,
  ChevronRight,
  ExternalLink,
  Flame,
  GitBranch,
  Layers,
  Zap,
} from "lucide-react";

import { MermaidDiagram } from "@/components/MermaidDiagram";
import { BorderBeamButton } from "@/components/ui/border-beam-button";
import { navigatorApi } from "@/lib/api";
import type {
  ArchitectureMapResponse,
  FileConnectionPanel,
  GuidedWalkthrough,
} from "@/types/navigator";

interface LayoutNodeInput {
  id: string;
  width: number;
  height: number;
  title: string;
  subtitle: string;
  badge?: string;
  color: string;
  opacity?: number;
  selected?: boolean;
  tooltip: string;
  onClick: () => void;
}

interface LayoutEdgeInput {
  source: string;
  target: string;
  weight?: number;
}

const ROLE_COLORS: Record<string, string> = {
  controller: "#6c4ce0",
  service: "#1d70b8",
  model: "#2f7a2c",
  bridge: "#c46b10",
  utility: "#78756e",
};

interface Props {
  repoId: string;
  archMap: ArchitectureMapResponse | null;
  walkthroughs: GuidedWalkthrough[];
  selectedFile: string | null;
  onSelectFile: (filePath: string) => void;
}

export function ArchitectureMapView({
  repoId,
  archMap,
  walkthroughs,
  selectedFile,
  onSelectFile,
}: Props) {
  const [level, setLevel] = useState<1 | 2 | 3>(1);
  const [domainId, setDomainId] = useState<string | null>(null);
  const [moduleId, setModuleId] = useState<string | null>(null);
  const [direction, setDirection] = useState<"RIGHT" | "DOWN">("RIGHT");
  const [blastRadius, setBlastRadius] = useState(false);

  const [connPanel, setConnPanel] = useState<FileConnectionPanel | null>(null);
  const [connLoading, setConnLoading] = useState(false);
  const [activeWtIdx, setActiveWtIdx] = useState(0);
  const [tooltip, setTooltip] = useState<{ x: number; y: number; html: string } | null>(
    null
  );

  const [laidOut, setLaidOut] = useState<{
    width: number;
    height: number;
    pos: Record<string, { x: number; y: number; w: number; h: number }>;
    edges: any[];
    nodes: LayoutNodeInput[];
    rawEdges: LayoutEdgeInput[];
  } | null>(null);

  // Sync zoom level when external citation jumps to a file
  useEffect(() => {
    if (!selectedFile || !archMap) return;
    const fObj = archMap.files.find((f) => f.file_path === selectedFile);
    if (fObj) {
      setDomainId(fObj.domain_id);
      setModuleId(fObj.module_id);
      setLevel(3);
    }
    setConnLoading(true);
    navigatorApi
      .getFileConnections(repoId, selectedFile)
      .then((panel) => setConnPanel(panel))
      .catch(() => setConnPanel(null))
      .finally(() => setConnLoading(false));
  }, [selectedFile, repoId, archMap]);

  const blastUp = useMemo(
    () => new Set(connPanel?.blast_radius_upstream ?? []),
    [connPanel]
  );
  const blastDown = useMemo(
    () => new Set(connPanel?.blast_radius_downstream ?? []),
    [connPanel]
  );

  useEffect(() => {
    if (!archMap) {
      setLaidOut(null);
      return;
    }
    let active = true;
    let nodes: LayoutNodeInput[] = [];
    let rawEdges: LayoutEdgeInput[] = [];

    if (level === 1) {
      nodes = archMap.domains.map((d) => ({
        id: d.domain_id,
        width: 225,
        height: 84,
        title: d.name,
        subtitle: `${d.file_count} files · ${d.entry_points_count} entrypoints`,
        badge: d.integrations.slice(0, 2).join(", "),
        color: "#141414",
        tooltip: `${d.name}\n${d.description}`,
        onClick: () => {
          setDomainId(d.domain_id);
          setModuleId(null);
          setLevel(2);
        },
      }));
      const idSet = new Set(nodes.map((n) => n.id));
      rawEdges = archMap.domain_edges.filter(
        (e) => idSet.has(e.source) && idSet.has(e.target)
      );
    } else if (level === 2) {
      const mods = archMap.modules.filter(
        (m) => !domainId || m.domain_id === domainId
      );
      nodes = mods.map((m) => ({
        id: m.module_id,
        width: 235,
        height: 84,
        title: m.label,
        subtitle: `${m.file_count} files · ${m.entry_points.length} entrypoints`,
        badge: m.integrations.slice(0, 2).join(", "),
        color: m.entry_points.length ? "#2f7a2c" : "#1d70b8",
        tooltip: `${m.label}\n${m.summary || "Module folder"}`,
        onClick: () => {
          setModuleId(m.module_id);
          setLevel(3);
        },
      }));
      const idSet = new Set(nodes.map((n) => n.id));
      rawEdges = archMap.module_edges.filter(
        (e) => idSet.has(e.source) && idSet.has(e.target)
      );
    } else {
      let files = archMap.files;
      if (moduleId) files = files.filter((f) => f.module_id === moduleId);
      else if (domainId) files = files.filter((f) => f.domain_id === domainId);
      files = files.slice(0, 65);
      const idSet = new Set(files.map((f) => f.file_path));

      nodes = files.map((f) => {
        let color = ROLE_COLORS[f.role] ?? "#78756e";
        let opacity = 1.0;
        if (blastRadius && selectedFile) {
          if (f.file_path === selectedFile) color = "#141414";
          else if (blastUp.has(f.file_path)) color = "#2563eb";
          else if (blastDown.has(f.file_path)) color = "#ea580c";
          else opacity = 0.28;
        }
        return {
          id: f.file_path,
          width: 215,
          height: 72,
          title: f.label,
          subtitle: `${f.role} · ${f.line_count}L${f.entry_points.length ? " · ⚡" : ""}`,
          badge: f.external_integrations.slice(0, 2).join(", "),
          color,
          opacity,
          selected: f.file_path === selectedFile,
          tooltip: `${f.file_path} (${f.role})\n${f.summary || "No summary"}\nSymbols: ${f.symbols.slice(0, 5).join(", ")}`,
          onClick: () => onSelectFile(f.file_path),
        };
      });
      rawEdges = archMap.file_edges.filter(
        (e) => idSet.has(e.source) && idSet.has(e.target)
      );
    }

    const elk = new ELK();
    elk
      .layout({
        id: "root",
        layoutOptions: {
          "elk.algorithm": "layered",
          "elk.direction": direction,
          "elk.spacing.nodeNode": "34",
          "elk.layered.spacing.nodeNodeBetweenLayers": "76",
          "elk.edgeRouting": "ORTHOGONAL",
          "elk.padding": "[top=24,left=24,bottom=24,right=24]",
        },
        children: nodes.map((n) => ({
          id: n.id,
          width: n.width,
          height: n.height,
        })),
        edges: rawEdges.map((e, i) => ({
          id: `e${i}`,
          sources: [e.source],
          targets: [e.target],
        })),
      })
      .then((res) => {
        if (!active) return;
        const pos: Record<string, { x: number; y: number; w: number; h: number }> = {};
        for (const c of res.children ?? []) {
          pos[c.id] = {
            x: c.x ?? 0,
            y: c.y ?? 0,
            w: c.width ?? 200,
            h: c.height ?? 72,
          };
        }
        setLaidOut({
          width: Math.max(820, (res.width ?? 820) + 32),
          height: Math.max(460, (res.height ?? 460) + 32),
          pos,
          edges: res.edges ?? [],
          nodes,
          rawEdges,
        });
      })
      .catch(() => {
        if (!active) return;
        const pos: Record<string, { x: number; y: number; w: number; h: number }> = {};
        const cols = Math.max(2, Math.ceil(Math.sqrt(nodes.length)));
        nodes.forEach((n, idx) => {
          pos[n.id] = {
            x: 24 + (idx % cols) * (n.width + 44),
            y: 24 + Math.floor(idx / cols) * (n.height + 40),
            w: n.width,
            h: n.height,
          };
        });
        setLaidOut({
          width: 900,
          height: 500,
          pos,
          edges: [],
          nodes,
          rawEdges,
        });
      });

    return () => {
      active = false;
    };
  }, [archMap, level, domainId, moduleId, direction, blastRadius, selectedFile, blastUp, blastDown, onSelectFile]);

  if (!archMap) {
    return (
      <div className="rounded-2xl border border-[#ebe9e4] bg-[#fdfcfa] p-6 text-sm text-[#6f6e6b]">
        Ingest or select a repository to explore its 3-level ELKjs Architecture Map, Guided Walkthroughs, and File Connection Panels.
      </div>
    );
  }

  const activeDomain = archMap.domains.find((d) => d.domain_id === domainId);
  const activeModule = archMap.modules.find((m) => m.module_id === moduleId);
  const activeWt = walkthroughs[activeWtIdx];

  return (
    <div className="space-y-4">
      {tooltip && (
        <div
          className="pointer-events-none fixed z-50 max-w-xs whitespace-pre-line rounded-xl border border-[#e6e3dc] bg-white/95 px-3 py-2 text-xs text-[#191919] shadow-xl backdrop-blur"
          style={{ left: tooltip.x + 14, top: tooltip.y + 14 }}
        >
          {tooltip.html}
        </div>
      )}

      {/* Controls & Breadcrumbs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1.5 text-sm text-[#6f6e6b]">
          <button
            className="font-semibold text-[#141414] hover:underline"
            onClick={() => {
              setDomainId(null);
              setModuleId(null);
              setLevel(1);
            }}
          >
            Level 1: System Domains
          </button>
          {level >= 2 && (
            <>
              <ChevronRight className="h-4 w-4 text-[#a6a49e]" />
              <button
                className="font-semibold text-[#141414] hover:underline"
                onClick={() => {
                  setModuleId(null);
                  setLevel(2);
                }}
              >
                Level 2: {activeDomain?.name ?? "Modules"}
              </button>
            </>
          )}
          {level === 3 && (
            <>
              <ChevronRight className="h-4 w-4 text-[#a6a49e]" />
              <span className="font-semibold text-[#141414]">
                Level 3: {activeModule?.label ?? "Files & Symbols"}
              </span>
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <BorderBeamButton
            variant={level === 1 ? "obsidian" : "ivory"}
            size="sm"
            beamDuration={4}
            beamSize={26}
            hoverSpeedup
            onClick={() => {
              setDomainId(null);
              setModuleId(null);
              setLevel(1);
            }}
          >
            L1 Domains
          </BorderBeamButton>
          <BorderBeamButton
            variant={level === 2 ? "obsidian" : "ivory"}
            size="sm"
            beamDuration={4}
            beamSize={26}
            hoverSpeedup
            onClick={() => {
              setModuleId(null);
              setLevel(2);
            }}
          >
            L2 Modules
          </BorderBeamButton>
          <BorderBeamButton
            variant={level === 3 ? "obsidian" : "ivory"}
            size="sm"
            beamDuration={4}
            beamSize={26}
            hoverSpeedup
            onClick={() => setLevel(3)}
          >
            L3 Files
          </BorderBeamButton>
          <BorderBeamButton
            variant="ivory"
            size="sm"
            beamDuration={5}
            beamSize={22}
            hoverSpeedup
            onClick={() => setDirection((d) => (d === "RIGHT" ? "DOWN" : "RIGHT"))}
            leftIcon={<Layers className="h-3.5 w-3.5" />}
          >
            {direction === "RIGHT" ? "Left → Right" : "Top → Bottom"}
          </BorderBeamButton>
          <BorderBeamButton
            variant={blastRadius ? "amber-solar" : "ivory"}
            size="sm"
            beamDuration={blastRadius ? 2.5 : 5}
            beamSize={28}
            hoverSpeedup
            onClick={() => setBlastRadius((b) => !b)}
            leftIcon={<Flame className="h-3.5 w-3.5" />}
          >
            Blast Radius: {blastRadius ? "ON" : "OFF"}
          </BorderBeamButton>
        </div>
      </div>

      {/* Role & Blast Radius Legend */}
      <div className="flex flex-wrap items-center gap-4 text-xs text-[#6f6e6b]">
        {Object.entries(ROLE_COLORS).map(([role, color]) => (
          <span key={role} className="flex items-center gap-1.5 capitalize">
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: color }} />
            {role}
          </span>
        ))}
        <span className="flex items-center gap-1.5 text-[#1d5ec4]">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#2563eb]" />
          Blast: Upstream Callers
        </span>
        <span className="flex items-center gap-1.5 text-[#a35208]">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#ea580c]" />
          Blast: Downstream Deps
        </span>
      </div>

      {/* Main Split: ELKjs Map + Walkthroughs | File Connection Panel */}
      <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
        <div className="min-w-0 space-y-4">
          <div className="h-[520px] w-full overflow-auto rounded-2xl border border-[#ebe9e4] bg-[#fdfcfa]">
            {laidOut && (
              <svg
                width={laidOut.width}
                height={laidOut.height}
                viewBox={`0 0 ${laidOut.width} ${laidOut.height}`}
              >
                <defs>
                  <marker
                    id="elkArrow"
                    viewBox="0 0 10 10"
                    refX="9"
                    refY="5"
                    markerWidth="6"
                    markerHeight="6"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#8b8a87" />
                  </marker>
                </defs>

                {laidOut.rawEdges.map((e, idx) => {
                  const a = laidOut.pos[e.source];
                  const b = laidOut.pos[e.target];
                  if (!a || !b) return null;
                  const elkEdge = laidOut.edges[idx];
                  let d = `M ${a.x + a.w / 2} ${a.y + a.h / 2} L ${b.x + b.w / 2} ${b.y + b.h / 2}`;
                  if (elkEdge?.sections?.length) {
                    const sec = elkEdge.sections[0];
                    const pts = [sec.startPoint, ...(sec.bendPoints ?? []), sec.endPoint];
                    d = pts.map((p: any, i: number) => `${i === 0 ? "M" : "L"} ${p.x} ${p.y}`).join(" ");
                  }
                  let stroke = "#c8c4ba";
                  if (blastRadius && selectedFile) {
                    if (e.target === selectedFile || (blastUp.has(e.source) && blastUp.has(e.target))) {
                      stroke = "#2563eb";
                    } else if (e.source === selectedFile || (blastDown.has(e.source) && blastDown.has(e.target))) {
                      stroke = "#ea580c";
                    } else {
                      stroke = "#ebe9e4";
                    }
                  }
                  return (
                    <g key={idx}>
                      <path
                        d={d}
                        fill="none"
                        stroke={stroke}
                        strokeWidth={Math.min(3.4, 1.2 + (e.weight ?? 1) * 0.35)}
                        markerEnd="url(#elkArrow)"
                      />
                      {(e.weight ?? 1) > 1 && level < 3 && (
                        <text
                          x={(a.x + a.w / 2 + b.x + b.w / 2) / 2}
                          y={(a.y + a.h / 2 + b.y + b.h / 2) / 2 - 4}
                          fill="#6f6e6b"
                          fontSize="10"
                          textAnchor="middle"
                        >
                          {e.weight}
                        </text>
                      )}
                    </g>
                  );
                })}

                {laidOut.nodes.map((n) => {
                  const p = laidOut.pos[n.id];
                  if (!p) return null;
                  return (
                    <g
                      key={n.id}
                      style={{ cursor: "pointer", opacity: n.opacity ?? 1 }}
                      onClick={n.onClick}
                      onMouseMove={(ev) =>
                        setTooltip({ x: ev.clientX, y: ev.clientY, html: n.tooltip })
                      }
                      onMouseLeave={() => setTooltip(null)}
                    >
                      <rect
                        x={p.x}
                        y={p.y}
                        width={p.w}
                        height={p.h}
                        rx={12}
                        fill={n.selected ? "#f3f1ec" : "#ffffff"}
                        stroke={n.selected ? "#141414" : "#e2dfd7"}
                        strokeWidth={n.selected ? 2.2 : 1.3}
                      />
                      <rect x={p.x} y={p.y} width={6} height={p.h} rx={3} fill={n.color} />
                      <text x={p.x + 14} y={p.y + 23} fill="#141414" fontSize="12" fontWeight="600">
                        {n.title.slice(0, 25)}
                      </text>
                      <text x={p.x + 14} y={p.y + 42} fill="#6f6e6b" fontSize="10.5">
                        {n.subtitle.slice(0, 32)}
                      </text>
                      {n.badge && (
                        <text x={p.x + 14} y={p.y + 59} fill="#a35208" fontSize="10">
                          ⚡ {n.badge.slice(0, 28)}
                        </text>
                      )}
                    </g>
                  );
                })}
              </svg>
            )}
          </div>

          {/* Guided Walkthroughs */}
          <div className="rounded-2xl border border-[#ebe9e4] bg-[#fdfcfa] p-4">
            <h4 className="mb-2 flex items-center gap-2 font-serif text-base font-medium text-[#141414]">
              <Zap className="h-4 w-4 text-[#2f6f1e]" />
              Auto-Detected Guided Walkthroughs ({walkthroughs.length})
            </h4>
            <div className="mb-3 flex flex-wrap gap-2">
              {walkthroughs.map((w, idx) => (
                <button
                  key={w.walkthrough_id}
                  onClick={() => setActiveWtIdx(idx)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                    idx === activeWtIdx
                      ? "border-[#cde8b5] bg-[#eef8e6] text-[#2f6f1e]"
                      : "border-[#e6e3dc] bg-white text-[#2c2c2c] hover:bg-[#f1efea]"
                  }`}
                >
                  {w.title}
                </button>
              ))}
            </div>
            {activeWt && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  {activeWt.steps.map((s, idx) => (
                    <span key={s.file_path} className="flex items-center gap-1.5">
                      {idx > 0 && <ArrowRight className="h-3.5 w-3.5 text-[#a6a49e]" />}
                      <button
                        onClick={() => onSelectFile(s.file_path)}
                        className="rounded-lg border border-[#e6e3dc] bg-white px-2.5 py-1 font-mono text-[#141414] transition hover:border-[#141414]"
                      >
                        {s.step_index}. {s.file_path}{" "}
                        <span className="font-sans text-[#7d7c79]">({s.role})</span>
                      </button>
                    </span>
                  ))}
                </div>
                <MermaidDiagram code={activeWt.mermaid_sequence} />
              </div>
            )}
          </div>
        </div>

        {/* File Connection Panel */}
        <div className="min-w-0 rounded-2xl border border-[#ebe9e4] bg-[#fdfcfa] p-4">
          <h4 className="mb-2 flex items-center gap-2 font-serif text-base font-medium text-[#141414]">
            <GitBranch className="h-4 w-4 text-[#141414]" />
            File Connection Panel
          </h4>
          {connLoading ? (
            <div className="text-xs text-[#7d7c79]">Loading connections...</div>
          ) : !connPanel ? (
            <div className="text-xs leading-relaxed text-[#6f6e6b]">
              Click any file node in Level 3 (or click a walkthrough step or Q&amp;A citation) to inspect its plain-English role, upstream callers, downstream dependencies, external integrations, 2-hop blast radius, and Mermaid sequence Trace View.
            </div>
          ) : (
            <div className="space-y-4 text-xs">
              <div>
                <div className="font-mono text-sm font-semibold text-[#141414]">
                  {connPanel.file_path}
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  <span className="rounded-full border border-[#dcd3ff] bg-[#f3f0ff] px-2.5 py-0.5 text-[#5338b8]">
                    {connPanel.domain_name}
                  </span>
                  <span className="rounded-full border border-[#cde8b5] bg-[#eef8e6] px-2.5 py-0.5 capitalize text-[#2f6f1e]">
                    {connPanel.role}
                  </span>
                  {connPanel.github_url && (
                    <a
                      href={connPanel.github_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-full border border-[#e6e3dc] bg-white px-2.5 py-0.5 text-[#2c2c2c] hover:text-[#141414]"
                    >
                      GitHub <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              </div>

              <div>
                <div className="mb-1 font-semibold text-[#141414]">Role</div>
                <p className="leading-relaxed text-[#4a4946]">{connPanel.plain_english_role}</p>
              </div>

              <div>
                <div className="mb-1 font-semibold text-[#1d5ec4]">
                  Upstream (Who calls this · {connPanel.blast_radius_upstream.length} in blast radius)
                </div>
                {connPanel.upstream_callers.length ? (
                  <div className="space-y-1">
                    {connPanel.upstream_callers.map((u) => (
                      <div key={u.file_path} className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded-full border border-[#cde1ff] bg-[#edf5ff] px-2 py-0.5 text-[10px] text-[#1d5ec4]">
                          {u.edge_kind}
                        </span>
                        <button
                          onClick={() => onSelectFile(u.file_path)}
                          className="font-mono text-[#1d5ec4] hover:underline"
                        >
                          {u.file_path}
                        </button>
                        {u.invoked_symbols.length > 0 && (
                          <span className="text-[#7d7c79]">
                            ({u.invoked_symbols.slice(0, 3).join(", ")})
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-[#8b8a87]">No internal callers (entry point / root).</div>
                )}
              </div>

              <div>
                <div className="mb-1 font-semibold text-[#a35208]">
                  Downstream (What this relies on · {connPanel.blast_radius_downstream.length} in blast radius)
                </div>
                {connPanel.downstream_internal.length ? (
                  <div className="space-y-1">
                    {connPanel.downstream_internal.map((d) => (
                      <div key={d.file_path} className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded-full border border-[#ffd8ad] bg-[#fff4e6] px-2 py-0.5 text-[10px] text-[#a35208]">
                          {d.edge_kind}
                        </span>
                        <button
                          onClick={() => onSelectFile(d.file_path)}
                          className="font-mono text-[#a35208] hover:underline"
                        >
                          {d.file_path}
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-[#8b8a87]">No internal downstream modules.</div>
                )}
                {connPanel.downstream_external.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {connPanel.downstream_external.map((ext) => (
                      <span
                        key={ext}
                        className="rounded-full border border-[#ffd8ad] bg-[#fff4e6] px-2.5 py-0.5 text-[#a35208]"
                      >
                        {ext}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <div className="mb-1.5 font-semibold text-[#141414]">
                  Trace View (Mermaid Sequence)
                </div>
                <MermaidDiagram code={connPanel.mermaid_sequence} />
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
