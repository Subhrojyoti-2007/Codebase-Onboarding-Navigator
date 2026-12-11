import { ArrowLeft, Github, LogOut, Play, RefreshCw, ShieldCheck } from "lucide-react";

import { ArchitectureMapView } from "@/components/ArchitectureMapView";
import { GraphRAGPanel } from "@/components/GraphRAGPanel";
import { StagesInspector } from "@/components/StagesInspector";
import { BorderBeamButton } from "@/components/ui/border-beam-button";
import type {
  ArchitectureMapResponse,
  AuthUser,
  GuidedWalkthrough,
  JobRecord,
} from "@/types/navigator";

export type DashboardTab = "map" | "ask" | "s1" | "s2" | "s3" | "s4" | "s5";

interface DashboardPageProps {
  authUser: AuthUser;
  oauthSession: string;
  onGoLanding: () => void;
  onConnectGitHub: () => void;
  onSignOut: () => void;

  repoUrl: string;
  onRepoUrlChange: (v: string) => void;
  refInput: string;
  onRefInputChange: (v: string) => void;
  mode: string;
  onModeChange: (v: string) => void;
  includeChurn: boolean;
  onIncludeChurnChange: (v: boolean) => void;
  ingesting: boolean;
  onStartIngest: () => void;
  activeJob: JobRecord | null;
  jobs: JobRecord[];

  activeRepo: string;
  onActiveRepoChange: (v: string) => void;
  onLoadRepo: (repoId: string) => void;
  activeTab: DashboardTab;
  onActiveTabChange: (tab: DashboardTab) => void;
  selectedFile: string | null;
  onSelectFile: (filePath: string | null) => void;
  onJumpToFile: (filePath: string) => void;

  archMap: ArchitectureMapResponse | null;
  walkthroughs: GuidedWalkthrough[];
  acquisition: Record<string, any> | null;
  ast: Record<string, any> | null;
  graph: Record<string, any> | null;
  domains: Record<string, any> | null;
  indexData: Record<string, any> | null;
}

export function DashboardPage({
  authUser,
  oauthSession,
  onGoLanding,
  onConnectGitHub,
  onSignOut,
  repoUrl,
  onRepoUrlChange,
  refInput,
  onRefInputChange,
  mode,
  onModeChange,
  includeChurn,
  onIncludeChurnChange,
  ingesting,
  onStartIngest,
  activeJob,
  jobs,
  activeRepo,
  onActiveRepoChange,
  onLoadRepo,
  activeTab,
  onActiveTabChange,
  selectedFile,
  onSelectFile,
  onJumpToFile,
  archMap,
  walkthroughs,
  acquisition,
  ast,
  graph,
  domains,
  indexData,
}: DashboardPageProps) {
  return (
    <div className="min-h-screen bg-[#fbfaf7] text-[#141414]">
      {/* Top Navbar Matching OrbitHero Landing Aesthetic */}
      <header className="sticky top-0 z-30 border-b border-[#ebe9e4] bg-[#fbfaf7]/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1380px] flex-wrap items-center justify-between gap-3 px-5 py-3.5">
          <div className="flex items-center gap-3">
            <button
              onClick={onGoLanding}
              className="text-xl font-semibold tracking-tight text-[#121212]"
            >
              Navigator<sup className="ml-0.5 text-[10px] font-medium">°</sup>
            </button>
            <BorderBeamButton
              variant="ivory"
              size="sm"
              beamDuration={5}
              beamSize={22}
              hoverSpeedup
              onClick={onGoLanding}
              leftIcon={<ArrowLeft className="h-3 w-3" />}
            >
              Landing
            </BorderBeamButton>
          </div>

          {/* Center Pill Nav */}
          <nav className="hidden items-center gap-1 rounded-full border border-[#ebe9e4] bg-[#f7f5f0] p-1 shadow-[inset_0_0_0_1px_rgba(255,255,255,0.6)] md:flex">
            {(
              [
                ["map", "Architecture Map"],
                ["ask", "GraphRAG Q&A"],
                ["s2", "AST & Graph"],
                ["s5", "Dual Index"],
              ] as [DashboardTab, string][]
            ).map(([id, label]) => (
              <button
                key={id}
                onClick={() => onActiveTabChange(id)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                  activeTab === id
                    ? "bg-white text-[#141414] shadow-[0_1px_2px_rgba(0,0,0,0.06),0_4px_10px_-4px_rgba(0,0,0,0.08)]"
                    : "text-[#6f6e6b] hover:text-[#141414]"
                }`}
              >
                {label}
              </button>
            ))}
          </nav>

          {/* Right User + Auth Actions */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-2 rounded-full border border-[#ebe9e4] bg-white py-1 pl-1.5 pr-3">
              {authUser.avatar_url ? (
                <img
                  src={authUser.avatar_url}
                  alt={authUser.name}
                  className="h-6 w-6 rounded-full border border-[#e6e3dc] object-cover"
                />
              ) : (
                <div className="grid h-6 w-6 place-items-center rounded-full bg-[#141414] text-[10px] font-semibold text-white">
                  {authUser.name.slice(0, 2).toUpperCase()}
                </div>
              )}
              <span className="text-xs font-medium text-[#141414]">{authUser.name}</span>
              <span className="inline-flex items-center gap-1 rounded-full border border-[#cde8b5] bg-[#eef8e6] px-2 py-0.5 text-[10px] font-medium text-[#2f6f1e]">
                <ShieldCheck className="h-2.5 w-2.5" />
                {authUser.provider === "github"
                  ? `@${authUser.github_login || "github"}`
                  : "Signed in"}
              </span>
            </div>

            {oauthSession ? (
              <span className="rounded-full border border-[#cde8b5] bg-[#eef8e6] px-3 py-1.5 text-xs font-medium text-[#2f6f1e]">
                GitHub Connected
              </span>
            ) : (
              <BorderBeamButton
                variant="ivory"
                size="sm"
                beamDuration={4.5}
                beamSize={24}
                hoverSpeedup
                onClick={onConnectGitHub}
                leftIcon={<Github className="h-3.5 w-3.5" />}
              >
                Connect GitHub
              </BorderBeamButton>
            )}

            <BorderBeamButton
              variant="obsidian"
              size="sm"
              beamDuration={4}
              beamSize={26}
              hoverSpeedup
              onClick={onSignOut}
              leftIcon={<LogOut className="h-3.5 w-3.5" />}
            >
              Sign out
            </BorderBeamButton>
          </div>
        </div>
      </header>

      {/* Dashboard Main Content */}
      <main className="mx-auto max-w-[1380px] space-y-5 px-5 py-8">
        {/* Ingestion Bar */}
        <section className="rounded-3xl border border-[#ebe9e4] bg-white p-6 shadow-[0_4px_20px_-10px_rgba(20,20,20,0.08)]">
          <div className="mb-3.5 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="font-serif text-2xl font-medium tracking-tight text-[#121212]">
                Repository Ingestion &amp; Indexing Pipeline
              </h1>
              <p className="text-xs text-[#7d7c79]">
                Paste a public/private GitHub URL or local path to run all 5 async stages.
              </p>
            </div>
            <div className="text-xs text-[#7d7c79]">{authUser.email}</div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <input
              type="text"
              value={repoUrl}
              onChange={(e) => onRepoUrlChange(e.target.value)}
              placeholder="https://github.com/owner/repo or tests/fixtures/sample_repo"
              className="min-w-[260px] flex-1 rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] px-3.5 py-2 text-sm text-[#141414] outline-none placeholder:text-[#9c9a94] focus:border-[#141414]"
            />
            <input
              type="text"
              value={refInput}
              onChange={(e) => onRefInputChange(e.target.value)}
              placeholder="Branch / ref"
              className="w-36 rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] px-3.5 py-2 text-sm text-[#141414] outline-none placeholder:text-[#9c9a94] focus:border-[#141414]"
            />
            <select
              value={mode}
              onChange={(e) => onModeChange(e.target.value)}
              className="rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] px-3.5 py-2 text-sm text-[#141414] outline-none focus:border-[#141414]"
            >
              <option value="auto">Mode: Auto</option>
              <option value="git_clone">Git Shallow Clone</option>
              <option value="github_tarball">GitHub Tarball API</option>
              <option value="local_path">Local Path</option>
            </select>
            <label className="flex items-center gap-1.5 text-xs text-[#4a4946]">
              <input
                type="checkbox"
                checked={includeChurn}
                onChange={(e) => onIncludeChurnChange(e.target.checked)}
                className="accent-[#141414]"
              />
              Churn (500 commits)
            </label>
            <BorderBeamButton
              variant="obsidian"
              size="default"
              beamDuration={4}
              beamSize={28}
              hoverSpeedup
              onClick={onStartIngest}
              isLoading={ingesting}
              leftIcon={<Play className="h-3.5 w-3.5" />}
            >
              Ingest Repository
            </BorderBeamButton>
          </div>

          {activeJob && (
            <div className="mt-4 space-y-2 rounded-2xl border border-[#ebe9e4] bg-[#fbfaf7] p-3.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2.5 py-0.5 font-semibold ${
                    activeJob.status === "COMPLETED"
                      ? "border border-[#cde8b5] bg-[#eef8e6] text-[#2f6f1e]"
                      : activeJob.status === "FAILED"
                      ? "border border-rose-200 bg-rose-50 text-rose-700"
                      : "border border-[#ffd8ad] bg-[#fff4e6] text-[#a35208]"
                  }`}
                >
                  {activeJob.status}
                </span>
                <span className="font-semibold text-[#141414]">{activeJob.repo_name}</span>
                <span className="text-[#6f6e6b]">
                  ({activeJob.progress_pct}%) — {activeJob.current_stage}
                </span>
              </div>
              {activeJob.error && <div className="text-rose-700">{activeJob.error}</div>}
              <div className="flex flex-wrap gap-1.5">
                {activeJob.timings.map((t) => (
                  <span
                    key={t.stage}
                    className="rounded-full border border-[#e6e3dc] bg-white px-2.5 py-0.5 text-[#4a4946]"
                  >
                    {t.stage}: {t.duration_ms !== null ? `${t.duration_ms} ms` : "running..."}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Main Explorer Tabs */}
        <section className="rounded-3xl border border-[#ebe9e4] bg-white p-6 shadow-[0_4px_20px_-10px_rgba(20,20,20,0.08)]">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-[#7d7c79]">
                Active Repo:
              </span>
              <input
                type="text"
                value={activeRepo}
                onChange={(e) => onActiveRepoChange(e.target.value)}
                placeholder="owner/repo"
                className="w-64 rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] px-3 py-1.5 text-sm text-[#141414] outline-none focus:border-[#141414]"
              />
              <BorderBeamButton
                variant="ivory"
                size="sm"
                beamDuration={4.5}
                beamSize={24}
                hoverSpeedup
                onClick={() => onLoadRepo(activeRepo)}
                leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
              >
                Load
              </BorderBeamButton>
            </div>
          </div>

          <div className="mb-5 flex flex-wrap gap-2 border-b border-[#ebe9e4] pb-3.5">
            {(
              [
                ["map", "Interactive Architecture Map & Walkthroughs"],
                ["ask", '"Where is X Handled?" Q&A (GraphRAG)'],
                ["s1", "1. Acquisition & Filtering"],
                ["s2", "2. AST & Barrels"],
                ["s3", "3. Graph & Keystones"],
                ["s4", "4. Summarization"],
                ["s5", "5. Dual Index"],
              ] as [DashboardTab, string][]
            ).map(([id, label]) => (
              <BorderBeamButton
                key={id}
                variant={activeTab === id ? "obsidian" : "ivory"}
                size="sm"
                beamDuration={activeTab === id ? 4 : 5.5}
                beamSize={activeTab === id ? 28 : 20}
                hoverSpeedup
                onClick={() => onActiveTabChange(id)}
              >
                {label}
              </BorderBeamButton>
            ))}
          </div>

          {activeTab === "map" && (
            <ArchitectureMapView
              repoId={activeRepo}
              archMap={archMap}
              walkthroughs={walkthroughs}
              selectedFile={selectedFile}
              onSelectFile={(p) => onSelectFile(p)}
            />
          )}
          {activeTab === "ask" && (
            <GraphRAGPanel repoId={activeRepo} onJumpToFile={onJumpToFile} />
          )}
          {(activeTab === "s1" ||
            activeTab === "s2" ||
            activeTab === "s3" ||
            activeTab === "s4" ||
            activeTab === "s5") && (
            <StagesInspector
              stage={activeTab}
              repoId={activeRepo}
              acquisition={acquisition}
              ast={ast}
              graph={graph}
              domains={domains}
              indexData={indexData}
              onJumpToFile={onJumpToFile}
            />
          )}
        </section>

        {/* Recent Jobs */}
        <section className="rounded-3xl border border-[#ebe9e4] bg-white p-6 shadow-[0_4px_20px_-10px_rgba(20,20,20,0.08)]">
          <h3 className="mb-2.5 font-serif text-lg font-medium text-[#141414]">Recent Jobs</h3>
          {jobs.length ? (
            <div className="space-y-2 text-xs">
              {jobs.map((j) => (
                <div key={j.job_id} className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-semibold ${
                      j.status === "COMPLETED"
                        ? "border border-[#cde8b5] bg-[#eef8e6] text-[#2f6f1e]"
                        : j.status === "FAILED"
                        ? "border border-rose-200 bg-rose-50 text-rose-700"
                        : "border border-[#ffd8ad] bg-[#fff4e6] text-[#a35208]"
                    }`}
                  >
                    {j.status}
                  </span>
                  <button
                    onClick={() => onLoadRepo(j.repo_name)}
                    className="font-semibold text-[#141414] hover:underline"
                  >
                    {j.repo_name}
                  </button>
                  <span className="text-[#7d7c79]">
                    ({j.job_id} · {j.current_stage})
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-xs text-[#7d7c79]">No ingestion jobs yet.</div>
          )}
        </section>
      </main>
    </div>
  );
}
