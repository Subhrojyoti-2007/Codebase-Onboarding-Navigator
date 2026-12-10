"""Tests for Stage 2: Multi-Language Tree-sitter AST Parsing & Import/Barrel Resolution."""

from __future__ import annotations

from pathlib import Path

from onboarding_navigator.models import SymbolKind
from onboarding_navigator.pipeline.stage1_acquire import scan_and_filter_workspace
from onboarding_navigator.pipeline.stage2_ast import parse_repository

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


def test_ast_extraction_and_resolution() -> None:
    acq = scan_and_filter_workspace(
        workspace=FIXTURE_REPO,
        repo_name="acme/sample-repo",
        acquisition_method="local_path",
        commit_sha=None,
        churn_map={},
    )
    parsed = parse_repository(acq)

    # 1. TypeScript alias + barrel resolution: gateway.ts imports "@auth/index" -> resolves to src/auth/session.ts
    gateway = parsed.files["src/api/gateway.ts"]
    auth_imp = [i for i in gateway.imports if i.raw_specifier == "@auth/index"][0]
    assert auth_imp.resolved_file == "src/auth/session.ts"
    assert auth_imp.via_barrel == "src/auth/index.ts"

    # "@/billing/stripe_webhook" path alias resolves properly
    billing_imp = [i for i in gateway.imports if i.raw_specifier == "@/billing/stripe_webhook"][0]
    assert billing_imp.resolved_file == "src/billing/stripe_webhook.ts"

    # 2. Inheritance & Interface implementation + Express route detection
    session = parsed.files["src/auth/session.ts"]
    ref_kinds = {(r.edge_kind, r.target_name) for r in session.references}
    assert ("EXTENDS", "BaseService") in ref_kinds
    assert ("IMPLEMENTS", "AuthProvider") in ref_kinds

    billing = parsed.files["src/billing/stripe_webhook.ts"]
    assert "/webhooks/stripe" in billing.route_strings
    assert "STRIPE_WEBHOOK_SECRET" in billing.identifiers

    # 3. Python DB models, FastAPI/Router decorator routes, relative imports, READS_TABLE
    models_py = parsed.files["backend/models.py"]
    db_models = [d for d in models_py.definitions if d.kind == SymbolKind.DB_MODEL]
    assert {m.name for m in db_models} == {"User", "Invoice"}

    routes_py = parsed.files["backend/routes.py"]
    assert "/api/v1/checkout" in routes_py.route_strings
    py_rel = [i for i in routes_py.imports if i.raw_specifier == ".repository"][0]
    assert py_rel.resolved_file == "backend/repository.py"

    repo_py = parsed.files["backend/repository.py"]
    assert any(r.edge_kind == "READS_TABLE" and r.target_name == "User" for r in repo_py.references)

    # 4. Go go.mod import resolution & HTTP route
    go_main = parsed.files["cmd/server/main.go"]
    go_imp = [i for i in go_main.imports if "cmd/workers" in i.raw_specifier][0]
    assert go_imp.resolved_file == "cmd/workers/queue.go"
    assert "/worker/enqueue" in go_main.route_strings
