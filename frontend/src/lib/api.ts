import type {
  ArchitectureMapResponse,
  AskResponse,
  AuthMeResponse,
  AuthResponse,
  FileConnectionPanel,
  GuidedWalkthrough,
  JobRecord,
  SearchHit,
} from "@/types/navigator";

const API_BASE = "/api";

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, init);
  if (!res.ok) {
    const txt = await res.text();
    let msg = txt || `HTTP ${res.status}`;
    try {
      const parsed = JSON.parse(txt);
      if (parsed?.detail) msg = String(parsed.detail);
    } catch {
      // plain text error
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const navigatorApi = {
  authRegister: (payload: { email: string; name: string; password: string }) =>
    reqJson<AuthResponse>(`/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  authLogin: (payload: { email: string; password: string }) =>
    reqJson<AuthResponse>(`/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  authGitHubToken: (token: string) =>
    reqJson<AuthResponse>(`/auth/github/token`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    }),
  authMe: (token: string) =>
    reqJson<AuthMeResponse>(`/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    }),
  authLogout: (token: string) =>
    reqJson<{ status: string }>(`/auth/logout`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  listJobs: (limit = 12) => reqJson<JobRecord[]>(`/jobs?limit=${limit}`),
  getJob: (jobId: string) => reqJson<JobRecord>(`/jobs/${jobId}`),
  githubLoginUrl: (nextUrl?: string) => {
    const qs = nextUrl ? `?next_url=${encodeURIComponent(nextUrl)}` : "";
    return reqJson<{ authorize_url: string }>(`/auth/github/login${qs}`);
  },
  ingest: (
    payload: {
      repo_url: string;
      ref?: string | null;
      acquisition_mode: string;
      include_churn: boolean;
    },
    oauthSession?: string
  ) => {
    const qs = oauthSession ? `?oauth_session=${encodeURIComponent(oauthSession)}` : "";
    return reqJson<JobRecord>(`/ingest${qs}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },
  getArchitectureMap: (repoId: string) =>
    reqJson<ArchitectureMapResponse>(`/repos/${encodeURIComponent(repoId)}/architecture-map`),
  getWalkthroughs: (repoId: string) =>
    reqJson<GuidedWalkthrough[]>(`/repos/${encodeURIComponent(repoId)}/walkthroughs`),
  getFileConnections: (repoId: string, filePath: string) =>
    reqJson<FileConnectionPanel>(
      `/repos/${encodeURIComponent(repoId)}/file-connections?file_path=${encodeURIComponent(filePath)}`
    ),
  askRepo: (repoId: string, query: string, top_k = 6) =>
    reqJson<AskResponse>(`/repos/${encodeURIComponent(repoId)}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, top_k }),
    }),
  searchRepo: (repoId: string, query: string, top_k = 6) =>
    reqJson<{ hits: SearchHit[] }>(`/repos/${encodeURIComponent(repoId)}/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, top_k }),
    }),
  getAcquisition: (repoId: string) =>
    reqJson<Record<string, any>>(`/repos/${encodeURIComponent(repoId)}/acquisition`),
  getAst: (repoId: string) =>
    reqJson<Record<string, any>>(`/repos/${encodeURIComponent(repoId)}/ast`),
  getGraph: (repoId: string) =>
    reqJson<Record<string, any>>(`/repos/${encodeURIComponent(repoId)}/graph`),
  getDomains: (repoId: string) =>
    reqJson<Record<string, any>>(`/repos/${encodeURIComponent(repoId)}/domains`),
  getIndex: (repoId: string) =>
    reqJson<Record<string, any>>(`/repos/${encodeURIComponent(repoId)}/index?limit=40`),
};
