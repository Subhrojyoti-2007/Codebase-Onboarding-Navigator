export interface StageTiming {
  stage: string;
  duration_ms: number | null;
  details: Record<string, unknown>;
}

export interface JobRecord {
  job_id: string;
  repo_url: string;
  repo_name: string;
  ref: string | null;
  status: string;
  current_stage: string;
  progress_pct: number;
  error: string | null;
  timings: StageTiming[];
  stats: Record<string, unknown>;
}

export interface MapEntryPoint {
  entry_id: string;
  kind: string;
  label: string;
  file_path: string;
  symbol_name?: string | null;
  line: number;
  domain_id: string;
  module_id: string;
}

export interface MapIntegration {
  integration_id: string;
  name: string;
  category: string;
  used_by_files: string[];
}

export interface MapFileNode {
  file_path: string;
  label: string;
  module_id: string;
  domain_id: string;
  role: string;
  language: string;
  line_count: number;
  summary: string;
  symbols: string[];
  entry_points: string[];
  external_integrations: string[];
  pagerank: number;
  in_degree: number;
  out_degree: number;
  is_hot: boolean;
}

export interface MapModuleNode {
  module_id: string;
  dir_path: string;
  label: string;
  domain_id: string;
  summary: string;
  file_count: number;
  files: string[];
  entry_points: MapEntryPoint[];
  integrations: string[];
}

export interface MapDomainNode {
  domain_id: string;
  name: string;
  description: string;
  file_count: number;
  modules: string[];
  keystone_files: string[];
  entry_points_count: number;
  integrations: string[];
}

export interface MapEdge {
  source: string;
  target: string;
  kind: string;
  weight: number;
  sample_labels: string[];
}

export interface ArchitectureMapResponse {
  repo_id: string;
  domains: MapDomainNode[];
  domain_edges: MapEdge[];
  modules: MapModuleNode[];
  module_edges: MapEdge[];
  files: MapFileNode[];
  file_edges: MapEdge[];
  entry_points: MapEntryPoint[];
  integrations: MapIntegration[];
}

export interface ConnectionItem {
  file_path: string;
  edge_kind: string;
  invoked_symbols: string[];
  role: string;
  weight: number;
}

export interface FileConnectionPanel {
  repo_id: string;
  file_path: string;
  domain_name: string;
  role: string;
  plain_english_role: string;
  upstream_callers: ConnectionItem[];
  downstream_internal: ConnectionItem[];
  downstream_external: string[];
  blast_radius_upstream: string[];
  blast_radius_downstream: string[];
  mermaid_sequence: string;
  github_url?: string | null;
}

export interface WalkthroughStep {
  step_index: number;
  file_path: string;
  role: string;
  summary: string;
  edge_from_prev?: string | null;
}

export interface GuidedWalkthrough {
  walkthrough_id: string;
  title: string;
  entry_point: MapEntryPoint;
  steps: WalkthroughStep[];
  mermaid_sequence: string;
}

export interface Citation {
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name?: string | null;
  verified: boolean;
  github_url?: string | null;
}

export interface SearchHit {
  chunk_id: string;
  file_path: string;
  symbol_name?: string | null;
  symbol_kind?: string | null;
  domain_name: string;
  start_line: number;
  end_line: number;
  score: number;
  vector_rank?: number | null;
  lexical_rank?: number | null;
  file_summary: string;
  snippet: string;
  graph_neighbors: string[];
}

export interface GraphExpansionNode {
  file_path: string;
  hop: number;
  relation: string;
  via_file: string;
  role: string;
  summary: string;
}

export interface AskResponse {
  repo_id: string;
  decomposition: {
    raw_query: string;
    intent: string;
    keywords: string[];
    expanded_terms: string[];
  };
  answer: string;
  citations: Citation[];
  retrieved_chunks: SearchHit[];
  graph_expanded_nodes: GraphExpansionNode[];
  model_used: string;
}

export interface AuthUser {
  user_id: string;
  email: string;
  name: string;
  provider: "local" | "github" | string;
  github_login?: string | null;
  avatar_url?: string | null;
  created_at: string;
}

export interface AuthResponse {
  token: string;
  user: AuthUser;
  oauth_session?: string | null;
}

export interface AuthMeResponse {
  user: AuthUser;
  oauth_session?: string | null;
}
