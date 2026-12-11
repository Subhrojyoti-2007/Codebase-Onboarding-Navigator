import { useCallback, useEffect, useState } from "react";

import { AuthModal } from "@/components/AuthModal";
import { navigatorApi } from "@/lib/api";
import { DashboardPage, type DashboardTab } from "@/pages/DashboardPage";
import { LandingPage } from "@/pages/LandingPage";
import type {
  ArchitectureMapResponse,
  AuthResponse,
  AuthUser,
  GuidedWalkthrough,
  JobRecord,
} from "@/types/navigator";

type PageRoute = "/" | "/dashboard";

const AUTH_STORAGE_KEY = "nav_auth_token";
const OAUTH_STORAGE_KEY = "nav_oauth_session";

function readRoute(): PageRoute {
  return window.location.pathname.startsWith("/dashboard") ? "/dashboard" : "/";
}

export default function App() {
  const [route, setRoute] = useState<PageRoute>(() => readRoute());

  const [authToken, setAuthToken] = useState<string>(() => {
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("auth_token");
    if (fromUrl) {
      localStorage.setItem(AUTH_STORAGE_KEY, fromUrl);
      return fromUrl;
    }
    return localStorage.getItem(AUTH_STORAGE_KEY) || "";
  });

  const [oauthSession, setOauthSession] = useState<string>(() => {
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("oauth_session");
    if (fromUrl) {
      localStorage.setItem(OAUTH_STORAGE_KEY, fromUrl);
      return fromUrl;
    }
    return localStorage.getItem(OAUTH_STORAGE_KEY) || "";
  });

  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(() => Boolean(authToken));
  const [authModalOpen, setAuthModalOpen] = useState<boolean>(() =>
    new URLSearchParams(window.location.search).has("auth_error")
  );
  const [authModalMode, setAuthModalMode] = useState<"login" | "register">("login");
  const [authExternalError, setAuthExternalError] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("auth_error")
  );
  const [pendingTab, setPendingTab] = useState<DashboardTab | null>(null);

  const [repoUrl, setRepoUrl] = useState("");
  const [refInput, setRefInput] = useState("");
  const [mode, setMode] = useState("auto");
  const [includeChurn, setIncludeChurn] = useState(true);
  const [ingesting, setIngesting] = useState(false);
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);
  const [jobs, setJobs] = useState<JobRecord[]>([]);

  const [activeRepo, setActiveRepo] = useState("");
  const [activeTab, setActiveTab] = useState<DashboardTab>("map");
  const [selectedFile, setSelectedFile] = useState<string | null>(null);

  const [archMap, setArchMap] = useState<ArchitectureMapResponse | null>(null);
  const [walkthroughs, setWalkthroughs] = useState<GuidedWalkthrough[]>([]);
  const [acquisition, setAcquisition] = useState<Record<string, any> | null>(null);
  const [ast, setAst] = useState<Record<string, any> | null>(null);
  const [graph, setGraph] = useState<Record<string, any> | null>(null);
  const [domains, setDomains] = useState<Record<string, any> | null>(null);
  const [indexData, setIndexData] = useState<Record<string, any> | null>(null);

  const navigate = useCallback((to: PageRoute, replace = false) => {
    if (window.location.pathname !== to) {
      if (replace) window.history.replaceState({}, "", to);
      else window.history.pushState({}, "", to);
    }
    setRoute(to);
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
  }, []);

  // Listen to browser back / forward navigation
  useEffect(() => {
    const onPop = () => setRoute(readRoute());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  // Strip auth/oauth query params from URL after reading them
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.has("auth_token") || params.has("oauth_session") || params.has("auth_error")) {
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, []);

  // Verify existing session token on mount / token change
  useEffect(() => {
    if (!authToken) {
      setAuthUser(null);
      setAuthChecking(false);
      return;
    }
    let active = true;
    setAuthChecking(true);
    navigatorApi
      .authMe(authToken)
      .then((res) => {
        if (!active) return;
        setAuthUser(res.user);
        if (res.oauth_session) {
          setOauthSession(res.oauth_session);
          localStorage.setItem(OAUTH_STORAGE_KEY, res.oauth_session);
        }
      })
      .catch(() => {
        if (!active) return;
        localStorage.removeItem(AUTH_STORAGE_KEY);
        setAuthToken("");
        setAuthUser(null);
      })
      .finally(() => {
        if (active) setAuthChecking(false);
      });
    return () => {
      active = false;
    };
  }, [authToken]);

  // Guard /dashboard when unauthenticated
  useEffect(() => {
    if (!authChecking && !authUser && route === "/dashboard") {
      navigate("/", true);
      setAuthModalMode("login");
      setAuthModalOpen(true);
    }
  }, [authChecking, authUser, route, navigate]);

  const loadRepo = useCallback(async (repoId: string) => {
    if (!repoId) return;
    setActiveRepo(repoId);
    setSelectedFile(null);
    const [m, w, acq, astD, g, d, idx] = await Promise.allSettled([
      navigatorApi.getArchitectureMap(repoId),
      navigatorApi.getWalkthroughs(repoId),
      navigatorApi.getAcquisition(repoId),
      navigatorApi.getAst(repoId),
      navigatorApi.getGraph(repoId),
      navigatorApi.getDomains(repoId),
      navigatorApi.getIndex(repoId),
    ]);
    setArchMap(m.status === "fulfilled" ? m.value : null);
    setWalkthroughs(w.status === "fulfilled" ? w.value : []);
    setAcquisition(acq.status === "fulfilled" ? acq.value : null);
    setAst(astD.status === "fulfilled" ? astD.value : null);
    setGraph(g.status === "fulfilled" ? g.value : null);
    setDomains(d.status === "fulfilled" ? d.value : null);
    setIndexData(idx.status === "fulfilled" ? idx.value : null);
  }, []);

  const refreshJobs = useCallback(async () => {
    if (!authUser) return;
    try {
      const list = await navigatorApi.listJobs(12);
      setJobs(list);
      if (!activeRepo && list.length > 0) {
        const firstDone = list.find((j) => j.status === "COMPLETED") || list[0];
        if (firstDone) loadRepo(firstDone.repo_name);
      }
    } catch {
      // Backend offline
    }
  }, [authUser, activeRepo, loadRepo]);

  useEffect(() => {
    if (authUser) {
      refreshJobs();
    }
  }, [authUser, refreshJobs]);

  const openAuth = (openMode: "login" | "register" = "login", tabAfter?: DashboardTab) => {
    if (tabAfter) setPendingTab(tabAfter);
    setAuthModalMode(openMode);
    setAuthModalOpen(true);
  };

  const handleAuthenticated = (res: AuthResponse) => {
    localStorage.setItem(AUTH_STORAGE_KEY, res.token);
    if (res.oauth_session) {
      localStorage.setItem(OAUTH_STORAGE_KEY, res.oauth_session);
      setOauthSession(res.oauth_session);
    }
    setAuthToken(res.token);
    setAuthUser(res.user);
    setAuthModalOpen(false);
    setAuthExternalError(null);
    if (pendingTab) {
      setActiveTab(pendingTab);
      setPendingTab(null);
    }
    navigate("/dashboard");
  };

  const handleSignOut = async () => {
    try {
      if (authToken) await navigatorApi.authLogout(authToken);
    } catch {
      // ignore sign-out errors
    }
    localStorage.removeItem(AUTH_STORAGE_KEY);
    localStorage.removeItem(OAUTH_STORAGE_KEY);
    setAuthToken("");
    setOauthSession("");
    setAuthUser(null);
    navigate("/");
  };

  const connectGitHub = async () => {
    const { authorize_url } = await navigatorApi.githubLoginUrl(
      `${window.location.origin}/dashboard`
    );
    window.location.href = authorize_url;
  };

  const startIngest = async (overrideUrl?: string, overrideMode?: string, overrideChurn?: boolean) => {
    const url = (overrideUrl ?? repoUrl).trim();
    if (!url) return;
    setIngesting(true);
    try {
      const job = await navigatorApi.ingest(
        {
          repo_url: url,
          ref: refInput.trim() || null,
          acquisition_mode: overrideMode ?? mode,
          include_churn: overrideChurn ?? includeChurn,
        },
        oauthSession || undefined
      );
      setActiveJob(job);
      setActiveRepo(job.repo_name);
      const timer = window.setInterval(async () => {
        try {
          const updated = await navigatorApi.getJob(job.job_id);
          setActiveJob(updated);
          if (updated.status === "COMPLETED" || updated.status === "FAILED") {
            window.clearInterval(timer);
            setIngesting(false);
            refreshJobs();
            if (updated.status === "COMPLETED") {
              loadRepo(updated.repo_name);
            }
          }
        } catch {
          window.clearInterval(timer);
          setIngesting(false);
        }
      }, 650);
    } catch {
      setIngesting(false);
    }
  };

  const handleEnterDashboard = (tab: DashboardTab = "map", sampleIngest = false) => {
    setActiveTab(tab);
    navigate("/dashboard");
    if (sampleIngest) {
      setRepoUrl("tests/fixtures/sample_repo");
      setMode("local_path");
      setIncludeChurn(false);
      startIngest("tests/fixtures/sample_repo", "local_path", false);
    }
  };

  const jumpToFileOnMap = (filePath: string) => {
    setActiveTab("map");
    setSelectedFile(filePath);
    navigate("/dashboard");
  };

  return (
    <>
      {route === "/dashboard" && authUser ? (
        <DashboardPage
          authUser={authUser}
          oauthSession={oauthSession}
          onGoLanding={() => navigate("/")}
          onConnectGitHub={() =>
            connectGitHub().catch((e: any) => alert(e?.message || "GitHub OAuth not configured"))
          }
          onSignOut={handleSignOut}
          repoUrl={repoUrl}
          onRepoUrlChange={setRepoUrl}
          refInput={refInput}
          onRefInputChange={setRefInput}
          mode={mode}
          onModeChange={setMode}
          includeChurn={includeChurn}
          onIncludeChurnChange={setIncludeChurn}
          ingesting={ingesting}
          onStartIngest={() => startIngest()}
          activeJob={activeJob}
          jobs={jobs}
          activeRepo={activeRepo}
          onActiveRepoChange={setActiveRepo}
          onLoadRepo={loadRepo}
          activeTab={activeTab}
          onActiveTabChange={setActiveTab}
          selectedFile={selectedFile}
          onSelectFile={setSelectedFile}
          onJumpToFile={jumpToFileOnMap}
          archMap={archMap}
          walkthroughs={walkthroughs}
          acquisition={acquisition}
          ast={ast}
          graph={graph}
          domains={domains}
          indexData={indexData}
        />
      ) : (
        <LandingPage
          authUser={authUser}
          authChecking={authChecking}
          onOpenAuth={openAuth}
          onEnterDashboard={handleEnterDashboard}
        />
      )}

      <AuthModal
        open={authModalOpen}
        initialMode={authModalMode}
        externalError={authExternalError}
        onClose={() => {
          setAuthModalOpen(false);
          setAuthExternalError(null);
        }}
        onAuthenticated={handleAuthenticated}
        onGitHubOAuth={connectGitHub}
      />
    </>
  );
}
