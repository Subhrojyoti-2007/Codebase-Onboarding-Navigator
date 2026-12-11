"""Interactive 3-level Architecture Map, Auto-Detected Entry Points, Guided Walkthroughs, and File Connection Panels."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

import networkx as nx

from onboarding_navigator.models import (
    ArchitectureMapResponse,
    ConnectionItem,
    FileConnectionPanel,
    GuidedWalkthrough,
    MapDomainNode,
    MapEdge,
    MapEntryPoint,
    MapFileNode,
    MapIntegration,
    MapModuleNode,
    WalkthroughStep,
)
from onboarding_navigator.storage.graph_store import GraphStore
from onboarding_navigator.storage.job_store import JobStore

_INTEGRATION_CATALOG: dict[str, tuple[str, str]] = {
    "stripe": ("Stripe", "payments"),
    "razorpay": ("Razorpay", "payments"),
    "paypal": ("PayPal", "payments"),
    "redis": ("Redis", "cache"),
    "ioredis": ("Redis", "cache"),
    "bullmq": ("BullMQ / Redis", "messaging"),
    "pg": ("PostgreSQL", "database"),
    "postgres": ("PostgreSQL", "database"),
    "psycopg": ("PostgreSQL", "database"),
    "prisma": ("Prisma DB", "database"),
    "@prisma/client": ("Prisma DB", "database"),
    "sqlalchemy": ("SQLAlchemy", "database"),
    "mongoose": ("MongoDB", "database"),
    "mongodb": ("MongoDB", "database"),
    "supabase": ("Supabase", "database"),
    "firebase": ("Firebase", "database"),
    "kafkajs": ("Kafka", "messaging"),
    "confluent": ("Kafka", "messaging"),
    "amqplib": ("RabbitMQ", "messaging"),
    "celery": ("Celery", "messaging"),
    "axios": ("Axios HTTP", "http"),
    "httpx": ("HTTPX", "http"),
    "requests": ("Requests HTTP", "http"),
    "openai": ("OpenAI API", "ai"),
    "@google/genai": ("Gemini API", "ai"),
    "anthropic": ("Anthropic API", "ai"),
    "next-auth": ("NextAuth", "auth"),
    "jsonwebtoken": ("JWT Auth", "auth"),
    "pyjwt": ("JWT Auth", "auth"),
    "clerk": ("Clerk Auth", "auth"),
    "@clerk": ("Clerk Auth", "auth"),
    "fastapi": ("FastAPI", "framework"),
    "express": ("Express", "framework"),
    "next": ("Next.js", "framework"),
    "react": ("React", "framework"),
}


def _safe_mermaid_id(idx: int) -> str:
    return f"P{idx}"


def _short_label(path: str) -> str:
    parts = PurePosixPath(path).parts
    if len(parts) <= 2:
        return path
    return "/".join(parts[-2:])


def _classify_file_role(
    file_path: str,
    fp: dict[str, Any] | None,
    graph_attrs: dict[str, Any],
    entry_points: list[MapEntryPoint],
) -> str:
    low = file_path.lower()
    if entry_points or any(k in low for k in ("route", "controller", "gateway", "endpoint", "pages/", "/app/")):
        return "controller"
    defs = fp.get("definitions", []) if fp else []
    refs = fp.get("references", []) if fp else []
    if any(d.get("kind") == "db_model" for d in defs) or any(
        r.get("edge_kind") == "READS_TABLE" for r in refs
    ) or any(k in low for k in ("model", "schema", "entity", "prisma", "repository")):
        return "model"
    bw = float(graph_attrs.get("betweenness", 0.0))
    if bw >= 0.08:
        return "bridge"
    in_deg = int(graph_attrs.get("in_degree", 0))
    out_deg = int(graph_attrs.get("out_degree", 0))
    if any(k in low for k in ("service", "billing", "webhook", "auth", "worker", "queue", "handler", "manager")):
        return "service"
    if out_deg > in_deg and out_deg >= 1:
        return "service"
    return "utility"


def _detect_integrations_for_file(fp: dict[str, Any] | None) -> list[tuple[str, str, str]]:
    """Return list of `(integration_id, display_name, category)` used by a file."""
    if not fp:
        return []
    found: dict[str, tuple[str, str, str]] = {}
    for imp in fp.get("imports", []):
        if imp.get("resolved_file"):
            continue
        spec = str(imp.get("raw_specifier", "")).strip()
        if not spec or spec.startswith("."):
            continue
        low = spec.lower()
        pkg_root = "/".join(low.split("/")[:2]) if low.startswith("@") else low.split("/")[0]
        for key, (disp, cat) in _INTEGRATION_CATALOG.items():
            if pkg_root == key or key in low:
                found[key] = (f"ext:{key}", disp, cat)
    # Also detect browser fetch() calls as external HTTP
    for ref in fp.get("references", []):
        if ref.get("metadata", {}).get("http_client") and "axios" not in found:
            tname = str(ref.get("target_name", "")).lower()
            if tname.startswith("fetch"):
                found["fetch"] = ("ext:fetch", "Fetch HTTP", "http")
    return list(found.values())


def _detect_entry_points_for_file(
    file_path: str,
    fp: dict[str, Any] | None,
    domain_id: str,
    module_id: str,
) -> list[MapEntryPoint]:
    entries: list[MapEntryPoint] = []
    seen_labels: set[str] = set()
    low_path = file_path.lower()

    # 1. Explicit route symbols from AST
    if fp:
        for d in fp.get("definitions", []):
            name = d.get("name", "")
            qual = d.get("qualified_name", name)
            line = int(d.get("start_line", 1))
            if d.get("route_path"):
                lbl = f"{d.get('route_method') or 'HTTP'} {d.get('route_path')}"
                if lbl not in seen_labels:
                    seen_labels.add(lbl)
                    entries.append(
                        MapEntryPoint(
                            entry_id=f"ep:{file_path}:{line}",
                            kind="http_route",
                            label=lbl,
                            file_path=file_path,
                            symbol_name=qual,
                            line=line,
                            domain_id=domain_id,
                            module_id=module_id,
                        )
                    )
            elif name.lower() in {"main", "bootstrap", "bootstrapapp", "startserver", "startworkerserver", "app"} and d.get("kind") in {"function", "route"}:
                lbl = f"main: {qual}()"
                if lbl not in seen_labels:
                    seen_labels.add(lbl)
                    entries.append(
                        MapEntryPoint(
                            entry_id=f"ep:{file_path}:{line}",
                            kind="main_entrypoint",
                            label=lbl,
                            file_path=file_path,
                            symbol_name=qual,
                            line=line,
                            domain_id=domain_id,
                            module_id=module_id,
                        )
                    )
            elif any("command" in dec.lower() for dec in d.get("decorators", [])):
                lbl = f"cli: {qual}"
                entries.append(
                    MapEntryPoint(
                        entry_id=f"ep:{file_path}:{line}",
                        kind="cli_command",
                        label=lbl,
                        file_path=file_path,
                        symbol_name=qual,
                        line=line,
                        domain_id=domain_id,
                        module_id=module_id,
                    )
                )

        # Detect cron / queue consumer patterns in references & identifiers
        idents_low = {i.lower() for i in fp.get("identifiers", [])}
        if any(k in idents_low for k in ("cron", "nodecron", "schedule", "celery")):
            entries.append(
                MapEntryPoint(
                    entry_id=f"ep:{file_path}:cron",
                    kind="cron_job",
                    label=f"cron: {PurePosixPath(file_path).name}",
                    file_path=file_path,
                    line=1,
                    domain_id=domain_id,
                    module_id=module_id,
                )
            )
        if any(k in idents_low for k in ("consumer", "enqueuesyncjob", "onmessage", "subscribe")):
            entries.append(
                MapEntryPoint(
                    entry_id=f"ep:{file_path}:queue",
                    kind="queue_consumer",
                    label=f"worker: {PurePosixPath(file_path).name}",
                    file_path=file_path,
                    line=1,
                    domain_id=domain_id,
                    module_id=module_id,
                )
            )

    # 2. Next.js App Router / Pages Router conventions
    if re.search(r"(^|/)(app|src/app)/.*/?page\.(tsx|jsx|ts|js)$", low_path) or re.search(
        r"(^|/)(pages|src/pages)/.*\.(tsx|jsx|ts|js)$", low_path
    ):
        route_guess = "/" + re.sub(
            r"^(src/)?(app|pages)/|/page\.(tsx|jsx|ts|js)$|\.(tsx|jsx|ts|js)$",
            "",
            file_path,
        ).strip("/")
        entries.append(
            MapEntryPoint(
                entry_id=f"ep:{file_path}:page",
                kind="nextjs_page",
                label=f"PAGE {route_guess or '/'}",
                file_path=file_path,
                line=1,
                domain_id=domain_id,
                module_id=module_id,
            )
        )
    elif re.search(r"(^|/)(app|src/app)/api/.*/route\.(ts|js)$", low_path):
        route_guess = "/" + re.sub(r"^(src/)?app/|/route\.(ts|js)$", "", file_path).strip("/")
        entries.append(
            MapEntryPoint(
                entry_id=f"ep:{file_path}:api",
                kind="http_route",
                label=f"API {route_guess}",
                file_path=file_path,
                line=1,
                domain_id=domain_id,
                module_id=module_id,
            )
        )

    return entries


def _load_repo_artifacts(
    repo_id: str, job_store: JobStore, graph_store: GraphStore
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], nx.DiGraph]:
    acq = job_store.load_artifact(repo_id, "acquisition") or {}
    ast = job_store.load_artifact(repo_id, "ast_parse") or {}
    dom = job_store.load_artifact(repo_id, "summarization") or {}
    graph = graph_store.load_graph(repo_id) or nx.DiGraph()
    return acq, ast, dom, graph


def build_architecture_map(
    repo_id: str, job_store: JobStore, graph_store: GraphStore
) -> ArchitectureMapResponse:
    """Build the 3-level progressive-disclosure Architecture Map (Domains -> Modules -> Files)."""
    acq, ast, dom, graph = _load_repo_artifacts(repo_id, job_store, graph_store)
    acq_files = acq.get("files", [])
    ast_files = ast.get("files", {})
    file_summaries = dom.get("file_summaries", {})
    dir_summaries = dom.get("directory_summaries", {})
    domains_raw = dom.get("domains", [])

    file_to_domain: dict[str, str] = {}
    for d in domains_raw:
        did = d.get("domain_id", "domain-1")
        for f in d.get("files", []):
            file_to_domain[f] = did

    if not domains_raw and acq_files:
        domains_raw = [
            {
                "domain_id": "domain-1",
                "name": "Core System",
                "description": "Primary repository modules.",
                "files": [f["rel_path"] for f in acq_files],
                "keystone_files": [],
            }
        ]
        for f in acq_files:
            file_to_domain[f["rel_path"]] = "domain-1"

    # Build Level 3 File nodes, Level 2 Module groups, Entry points & Integrations
    map_files: list[MapFileNode] = []
    all_entry_points: list[MapEntryPoint] = []
    integrations_map: dict[str, MapIntegration] = {}
    modules_acc: dict[str, dict[str, Any]] = {}

    for af in acq_files:
        fpath = af["rel_path"]
        domain_id = file_to_domain.get(fpath, domains_raw[0]["domain_id"] if domains_raw else "domain-1")
        dir_path = PurePosixPath(fpath).parent.as_posix()
        dir_path = "." if dir_path == "" else dir_path
        module_id = f"mod:{domain_id}:{dir_path}"

        fp = ast_files.get(fpath)
        g_attrs = dict(graph.nodes[f"file:{fpath}"]) if f"file:{fpath}" in graph else {}
        eps = _detect_entry_points_for_file(fpath, fp, domain_id, module_id)
        all_entry_points.extend(eps)
        role = _classify_file_role(fpath, fp, g_attrs, eps)

        ext_list = _detect_integrations_for_file(fp)
        ext_names: list[str] = []
        for int_id, disp, cat in ext_list:
            ext_names.append(disp)
            if int_id not in integrations_map:
                integrations_map[int_id] = MapIntegration(
                    integration_id=int_id, name=disp, category=cat, used_by_files=[]
                )
            if fpath not in integrations_map[int_id].used_by_files:
                integrations_map[int_id].used_by_files.append(fpath)

        fs_obj = file_summaries.get(fpath, {})
        summary_text = fs_obj.get("responsibility", "")
        syms = [d.get("name", "") for d in (fp.get("definitions", []) if fp else []) if d.get("parent_symbol") is None][:10]

        map_files.append(
            MapFileNode(
                file_path=fpath,
                label=PurePosixPath(fpath).name,
                module_id=module_id,
                domain_id=domain_id,
                role=role,
                language=af.get("language", "text"),
                line_count=int(af.get("line_count", 0)),
                summary=summary_text,
                symbols=syms,
                entry_points=[e.label for e in eps],
                external_integrations=ext_names,
                pagerank=float(g_attrs.get("pagerank", 0.0)),
                in_degree=int(g_attrs.get("in_degree", 0)),
                out_degree=int(g_attrs.get("out_degree", 0)),
                is_hot=bool(g_attrs.get("is_hot", False)),
            )
        )

        mod = modules_acc.setdefault(
            module_id,
            {
                "module_id": module_id,
                "dir_path": dir_path,
                "label": dir_path if dir_path != "." else "(root)",
                "domain_id": domain_id,
                "summary": dir_summaries.get(dir_path, {}).get("role", ""),
                "files": [],
                "entry_points": [],
                "integrations": set(),
            },
        )
        mod["files"].append(fpath)
        mod["entry_points"].extend(eps)
        mod["integrations"].update(ext_names)

    file_lookup = {f.file_path: f for f in map_files}

    # Build File edges, Module edges, Domain edges from Knowledge Graph
    file_edges: list[MapEdge] = []
    mod_edge_acc: dict[tuple[str, str], dict[str, Any]] = {}
    dom_edge_acc: dict[tuple[str, str], dict[str, Any]] = {}

    for u, v, attrs in graph.edges(data=True):
        if (
            graph.nodes[u].get("kind") == "File"
            and graph.nodes[v].get("kind") == "File"
            and attrs.get("kind") in {"IMPORTS", "CALLS", "EXTENDS", "IMPLEMENTS"}
        ):
            up = graph.nodes[u]["path"]
            vp = graph.nodes[v]["path"]
            if up == vp or up not in file_lookup or vp not in file_lookup:
                continue
            ekind = str(attrs.get("kind", "IMPORTS"))
            file_edges.append(
                MapEdge(
                    source=up,
                    target=vp,
                    kind=ekind,
                    weight=1,
                    sample_labels=[ekind],
                )
            )
            mu = file_lookup[up].module_id
            mv = file_lookup[vp].module_id
            if mu != mv:
                me = mod_edge_acc.setdefault(
                    (mu, mv), {"weight": 0, "labels": set()}
                )
                me["weight"] += 1
                me["labels"].add(f"{PurePosixPath(up).name} -> {PurePosixPath(vp).name}")

            du = file_lookup[up].domain_id
            dv = file_lookup[vp].domain_id
            if du != dv:
                de = dom_edge_acc.setdefault(
                    (du, dv), {"weight": 0, "labels": set()}
                )
                de["weight"] += 1
                de["labels"].add(f"{_short_label(up)} -> {_short_label(vp)}")

    module_nodes = [
        MapModuleNode(
            module_id=m["module_id"],
            dir_path=m["dir_path"],
            label=m["label"],
            domain_id=m["domain_id"],
            summary=m["summary"],
            file_count=len(m["files"]),
            files=sorted(m["files"]),
            entry_points=m["entry_points"],
            integrations=sorted(m["integrations"]),
        )
        for m in modules_acc.values()
    ]

    domain_nodes: list[MapDomainNode] = []
    for d in domains_raw:
        did = d.get("domain_id", "domain-1")
        d_mods = [m for m in module_nodes if m.domain_id == did]
        d_ints = sorted({i for m in d_mods for i in m.integrations})
        d_eps = sum(len(m.entry_points) for m in d_mods)
        domain_nodes.append(
            MapDomainNode(
                domain_id=did,
                name=d.get("name", did),
                description=d.get("description", ""),
                file_count=len(d.get("files", [])),
                modules=[m.module_id for m in d_mods],
                keystone_files=d.get("keystone_files", []),
                entry_points_count=d_eps,
                integrations=d_ints,
            )
        )

    module_edges = [
        MapEdge(
            source=u,
            target=v,
            kind="DEPENDS_ON",
            weight=data["weight"],
            sample_labels=sorted(data["labels"])[:4],
        )
        for (u, v), data in mod_edge_acc.items()
    ]
    domain_edges = [
        MapEdge(
            source=u,
            target=v,
            kind="FLOWS_TO",
            weight=data["weight"],
            sample_labels=sorted(data["labels"])[:4],
        )
        for (u, v), data in dom_edge_acc.items()
    ]

    return ArchitectureMapResponse(
        repo_id=repo_id,
        domains=domain_nodes,
        domain_edges=domain_edges,
        modules=module_nodes,
        module_edges=module_edges,
        files=map_files,
        file_edges=file_edges,
        entry_points=all_entry_points,
        integrations=sorted(integrations_map.values(), key=lambda x: len(x.used_by_files), reverse=True),
    )


def _compute_blast_radius(
    graph: nx.DiGraph, file_path: str, max_hops: int = 2
) -> tuple[list[str], list[str]]:
    """Return `(upstream_callers, downstream_dependencies)` within `max_hops` on file subgraph."""
    dep = nx.DiGraph()
    for u, v, attrs in graph.edges(data=True):
        if (
            graph.nodes[u].get("kind") == "File"
            and graph.nodes[v].get("kind") == "File"
            and attrs.get("kind") in {"IMPORTS", "CALLS", "EXTENDS", "IMPLEMENTS"}
        ):
            dep.add_edge(graph.nodes[u]["path"], graph.nodes[v]["path"])
    if file_path not in dep:
        return [], []

    upstream: list[str] = []
    seen_up = {file_path}
    frontier = [file_path]
    for _ in range(max_hops):
        nxt: list[str] = []
        for node in frontier:
            for pred in dep.predecessors(node):
                if pred not in seen_up:
                    seen_up.add(pred)
                    upstream.append(pred)
                    nxt.append(pred)
        frontier = nxt

    downstream: list[str] = []
    seen_down = {file_path}
    frontier = [file_path]
    for _ in range(max_hops):
        nxt = []
        for node in frontier:
            for succ in dep.successors(node):
                if succ not in seen_down:
                    seen_down.add(succ)
                    downstream.append(succ)
                    nxt.append(succ)
        frontier = nxt

    return upstream, downstream


def build_github_permalink(
    repo_id: str, commit_sha: str | None, file_path: str, start_line: int | None = None, end_line: int | None = None
) -> str | None:
    if "/" not in repo_id or repo_id.startswith("/") or ":" in repo_id:
        return None
    ref = commit_sha or "HEAD"
    base = f"https://github.com/{repo_id}/blob/{ref}/{file_path}"
    if start_line is not None and end_line is not None and start_line > 0:
        return f"{base}#L{start_line}-L{end_line}"
    if start_line is not None and start_line > 0:
        return f"{base}#L{start_line}"
    return base


def build_file_connections(
    repo_id: str, file_path: str, job_store: JobStore, graph_store: GraphStore
) -> FileConnectionPanel | None:
    """Build the File Connection Panel: role, ranked upstream/downstream, blast radius, and Mermaid sequence diagram."""
    acq, ast, dom, graph = _load_repo_artifacts(repo_id, job_store, graph_store)
    ast_files = ast.get("files", {})
    if f"file:{file_path}" not in graph and file_path not in ast_files:
        return None

    arch = build_architecture_map(repo_id, job_store, graph_store)
    file_node_map = {f.file_path: f for f in arch.files}
    dom_lookup = {d.domain_id: d.name for d in arch.domains}
    fnode = file_node_map.get(file_path)

    fs_obj = dom.get("file_summaries", {}).get(file_path, {})
    role_text = fs_obj.get("responsibility", "")
    io_text = fs_obj.get("inputs_outputs", "")
    plain_role = f"{role_text} {io_text}".strip() or f"Module located at {file_path}."

    # Rank upstream callers (who imports/calls this file + invoked symbols)
    upstream_map: dict[str, ConnectionItem] = {}
    downstream_map: dict[str, ConnectionItem] = {}

    for fp_path, fp in ast_files.items():
        for ref in fp.get("references", []):
            ekind = ref.get("edge_kind", "")
            tgt_file = ref.get("target_file")
            if fp_path != file_path and tgt_file == file_path and ekind in {"IMPORTS", "CALLS", "EXTENDS", "IMPLEMENTS"}:
                item = upstream_map.setdefault(
                    fp_path,
                    ConnectionItem(
                        file_path=fp_path,
                        edge_kind=ekind,
                        role=file_node_map[fp_path].role if fp_path in file_node_map else "utility",
                        weight=0,
                    ),
                )
                item.weight += 1
                sym = ref.get("target_symbol") or ref.get("target_name")
                if sym and sym not in item.invoked_symbols:
                    item.invoked_symbols.append(sym)
            elif fp_path == file_path and tgt_file and tgt_file != file_path and ekind in {"IMPORTS", "CALLS", "EXTENDS", "IMPLEMENTS"}:
                item = downstream_map.setdefault(
                    tgt_file,
                    ConnectionItem(
                        file_path=tgt_file,
                        edge_kind=ekind,
                        role=file_node_map[tgt_file].role if tgt_file in file_node_map else "utility",
                        weight=0,
                    ),
                )
                item.weight += 1
                sym = ref.get("target_symbol") or ref.get("target_name")
                if sym and sym not in item.invoked_symbols:
                    item.invoked_symbols.append(sym)

    upstream_list = sorted(upstream_map.values(), key=lambda x: x.weight, reverse=True)
    downstream_list = sorted(downstream_map.values(), key=lambda x: x.weight, reverse=True)
    downstream_ext = fnode.external_integrations if fnode else []
    blast_up, blast_down = _compute_blast_radius(graph, file_path, max_hops=2)

    # Generate concrete Mermaid sequenceDiagram passing through `file_path`
    lines = ["sequenceDiagram"]
    participants: dict[str, str] = {}

    def add_participant(key: str, display: str) -> str:
        if key not in participants:
            pid = _safe_mermaid_id(len(participants))
            participants[key] = pid
            safe_disp = display.replace('"', "'")
            lines.append(f'    participant {pid} as "{safe_disp}"')
        return participants[key]

    caller_id = None
    if upstream_list:
        top_up = upstream_list[0]
        caller_id = add_participant(top_up.file_path, _short_label(top_up.file_path))
    else:
        caller_id = add_participant("__client__", "Client / Entrypoint")

    self_id = add_participant(file_path, _short_label(file_path))
    call_label = (
        ", ".join(upstream_list[0].invoked_symbols[:2])
        if upstream_list and upstream_list[0].invoked_symbols
        else (fnode.entry_points[0] if fnode and fnode.entry_points else "invoke()")
    )
    lines.append(f"    {caller_id}->>+{self_id}: {call_label}")

    for ds in downstream_list[:3]:
        ds_id = add_participant(ds.file_path, _short_label(ds.file_path))
        ds_lbl = ", ".join(ds.invoked_symbols[:2]) or ds.edge_kind
        lines.append(f"    {self_id}->>+{ds_id}: {ds_lbl}")
        lines.append(f"    {ds_id}-->>-{self_id}: result")

    for ext in downstream_ext[:2]:
        ext_id = add_participant(f"ext:{ext}", f"[{ext}]")
        lines.append(f"    {self_id}->>{ext_id}: external call")

    lines.append(f"    {self_id}-->>-{caller_id}: response")

    return FileConnectionPanel(
        repo_id=repo_id,
        file_path=file_path,
        domain_name=dom_lookup.get(fnode.domain_id, "Core") if fnode else "Core",
        role=fnode.role if fnode else "utility",
        plain_english_role=plain_role,
        upstream_callers=upstream_list,
        downstream_internal=downstream_list,
        downstream_external=downstream_ext,
        blast_radius_upstream=blast_up,
        blast_radius_downstream=blast_down,
        mermaid_sequence="\n".join(lines),
        github_url=build_github_permalink(repo_id, acq.get("commit_sha"), file_path),
    )


def build_guided_walkthroughs(
    repo_id: str, job_store: JobStore, graph_store: GraphStore, max_walkthroughs: int = 8
) -> list[GuidedWalkthrough]:
    """Auto-detect entry points and trace execution paths forward through the call/import graph."""
    arch = build_architecture_map(repo_id, job_store, graph_store)
    file_map = {f.file_path: f for f in arch.files}

    # Build adjacency from file_edges prioritizing CALLS over IMPORTS
    adj: dict[str, list[tuple[str, str]]] = {}
    for e in arch.file_edges:
        adj.setdefault(e.source, []).append((e.target, e.kind))

    # Deduplicate entry points by file (pick strongest entry point per file first)
    priority = {"http_route": 0, "nextjs_page": 1, "main_entrypoint": 2, "cli_command": 3, "queue_consumer": 4, "cron_job": 5}
    sorted_eps = sorted(arch.entry_points, key=lambda ep: priority.get(ep.kind, 9))

    walkthroughs: list[GuidedWalkthrough] = []
    seen_files: set[str] = set()

    for idx, ep in enumerate(sorted_eps):
        if ep.file_path in seen_files and len(walkthroughs) >= 3:
            continue
        seen_files.add(ep.file_path)

        # Trace forward up to 6 steps BFS
        visited = {ep.file_path}
        steps: list[WalkthroughStep] = []
        queue: list[tuple[str, str | None]] = [(ep.file_path, None)]
        while queue and len(steps) < 6:
            curr, edge_lbl = queue.pop(0)
            fn = file_map.get(curr)
            steps.append(
                WalkthroughStep(
                    step_index=len(steps) + 1,
                    file_path=curr,
                    role=fn.role if fn else "utility",
                    summary=fn.summary if fn else "",
                    edge_from_prev=edge_lbl,
                )
            )
            neighbors = sorted(
                adj.get(curr, []),
                key=lambda x: (0 if x[1] == "CALLS" else 1, -file_map.get(x[0], MapFileNode(file_path=x[0], label=x[0], module_id="", domain_id="", role="utility")).out_degree),
            )
            for nxt, ekind in neighbors:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append((nxt, ekind))

        seq = ["sequenceDiagram", f'    participant User as "Caller ({ep.kind})"']
        pids: dict[str, str] = {}
        for s_idx, st in enumerate(steps):
            pid = f"S{s_idx}"
            pids[st.file_path] = pid
            seq.append(f'    participant {pid} as "{_short_label(st.file_path)}"')
        if steps:
            seq.append(f"    User->>+{pids[steps[0].file_path]}: {ep.label}")
        for i in range(1, len(steps)):
            prev_id = pids[steps[i - 1].file_path]
            curr_id = pids[steps[i].file_path]
            seq.append(f"    {prev_id}->>+{curr_id}: {steps[i].edge_from_prev or 'CALLS'}")
        for i in range(len(steps) - 1, 0, -1):
            prev_id = pids[steps[i - 1].file_path]
            curr_id = pids[steps[i].file_path]
            seq.append(f"    {curr_id}-->>-{prev_id}: return")
        if steps:
            seq.append(f"    {pids[steps[0].file_path]}-->>-User: response")

        walkthroughs.append(
            GuidedWalkthrough(
                walkthrough_id=f"wt-{idx + 1}",
                title=f"{ep.label} ({_short_label(ep.file_path)})",
                entry_point=ep,
                steps=steps,
                mermaid_sequence="\n".join(seq),
            )
        )
        if len(walkthroughs) >= max_walkthroughs:
            break

    return walkthroughs
