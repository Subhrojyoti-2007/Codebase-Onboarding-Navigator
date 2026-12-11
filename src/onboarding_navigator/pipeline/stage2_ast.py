"""Stage 2: Multi-Language AST Parsing (Tree-sitter) & Import/Alias/Barrel Resolution."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import tree_sitter_go as tsgo
import tree_sitter_javascript as tsjs
import tree_sitter_python as tspython
import tree_sitter_typescript as tsts
from tree_sitter import Language, Node, Parser

from onboarding_navigator.models import (
    AcquisitionResult,
    ExportRecord,
    FileParseResult,
    ImportStatement,
    ParseResult,
    ReferenceRecord,
    SymbolDef,
    SymbolKind,
)

# Initialize Tree-sitter Languages once
_LANGUAGES: dict[str, Language] = {
    "python": Language(tspython.language()),
    "typescript": Language(tsts.language_typescript()),
    "tsx": Language(tsts.language_tsx()),
    "javascript": Language(tsjs.language()),
    "jsx": Language(tsjs.language()),
    "go": Language(tsgo.language()),
}

_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "use", "route", "handlefunc", "handle"}
_HTTP_CLIENTS = {"fetch", "axios", "requests", "httpx", "got", "superagent", "http"}
_DB_BASE_CLASSES = {"Base", "DeclarativeBase", "SQLModel", "Model", "db.Model"}
_DB_CALL_PATTERNS = re.compile(
    r"\b(?:SELECT|INSERT|UPDATE|DELETE)\b.*?\b(?:FROM|INTO|UPDATE|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)",
    re.IGNORECASE,
)

_TS_EXTENSIONS = [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"]
_BARREL_FILES = {"index.ts", "index.tsx", "index.js", "index.jsx", "__init__.py"}


def _make_parser(lang: Language) -> Parser:
    try:
        return Parser(lang)
    except TypeError:
        parser = Parser()
        parser.language = lang
        return parser


def _node_text(node: Node | None, source: bytes) -> str:
    if node is None:
        return ""
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _strip_quotes(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] in ("'", '"', "`") and text[-1] == text[0]:
        return text[1:-1]
    return text


def _strip_json_comments(raw: str) -> str:
    # Remove /* ... */ and // ... comments outside strings, plus trailing commas
    out: list[str] = []
    i = 0
    n = len(raw)
    in_str = False
    escape = False
    while i < n:
        ch = raw[i]
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif raw.startswith("//", i):
            nl = raw.find("\n", i)
            i = n if nl == -1 else nl
        elif raw.startswith("/*", i):
            end = raw.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(ch)
            i += 1
    cleaned = "".join(out)
    return re.sub(r",\s*([}\]])", r"\1", cleaned)


def _walk_nodes(root: Node):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        for child in reversed(node.children):
            stack.append(child)


def _collect_identifiers_and_strings(
    root: Node, source: bytes
) -> tuple[list[str], list[str]]:
    identifiers: set[str] = set()
    strings: set[str] = set()
    for node in _walk_nodes(root):
        ntype = node.type
        if ntype in {"identifier", "type_identifier", "property_identifier", "field_identifier"}:
            tok = _node_text(node, source)
            if tok and len(tok) > 1:
                identifiers.add(tok)
        elif ntype in {"string", "string_literal", "interpreted_string_literal", "raw_string_literal", "template_string"}:
            val = _strip_quotes(_node_text(node, source))
            if val and len(val) <= 200:
                strings.add(val)
    return sorted(identifiers), sorted(strings)


# ---------------------------------------------------------------------------
# Python AST Extraction
# ---------------------------------------------------------------------------


def _extract_python_docstring(body_node: Node | None, source: bytes) -> str:
    if body_node is None or not body_node.children:
        return ""
    first = body_node.children[0]
    if first.type == "expression_statement" and first.children:
        expr = first.children[0]
        if expr.type == "string":
            raw = _node_text(expr, source)
            return raw.strip("\"' \n\t")[:300]
    return ""


def _parse_python(file_path: str, tree_root: Node, source: bytes) -> FileParseResult:
    definitions: list[SymbolDef] = []
    imports: list[ImportStatement] = []
    exports: list[ExportRecord] = []
    references: list[ReferenceRecord] = []
    route_strings: set[str] = set()

    def parse_decorator_route(dec_text: str) -> tuple[str, str] | None:
        m = re.search(
            r"@[\w.]+\.(get|post|put|patch|delete|options|head|route)\(\s*['\"]([^'\"]+)['\"]",
            dec_text,
            re.IGNORECASE,
        )
        if m:
            return m.group(1).upper(), m.group(2)
        return None

    def handle_class(node: Node, decorators: list[str]) -> None:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return
        name = _node_text(name_node, source)
        body = node.child_by_field_name("body")
        doc = _extract_python_docstring(body, source)
        bases: list[str] = []
        sup_node = node.child_by_field_name("superclasses")
        if sup_node:
            for ch in sup_node.children:
                if ch.type in {"identifier", "attribute"}:
                    bases.append(_node_text(ch, source))

        is_db_model = any(
            b in _DB_BASE_CLASSES or b.endswith(".Model") or b.endswith("Base")
            for b in bases
        )
        table_name: str | None = None
        if is_db_model and body:
            m = re.search(r"__tablename__\s*=\s*['\"]([^'\"]+)['\"]", _node_text(body, source))
            table_name = m.group(1) if m else name.lower() + "s"

        kind = SymbolKind.DB_MODEL if is_db_model else SymbolKind.CLASS
        definitions.append(
            SymbolDef(
                symbol_id=f"{file_path}::{name}",
                file_path=file_path,
                name=name,
                qualified_name=name,
                kind=kind,
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                signature=f"class {name}({', '.join(bases)})" if bases else f"class {name}",
                docstring=doc,
                decorators=decorators,
                table_name=table_name,
            )
        )
        for base in bases:
            references.append(
                ReferenceRecord(
                    source_file=file_path,
                    source_symbol=name,
                    edge_kind="EXTENDS",
                    target_name=base,
                    line=node.start_point[0] + 1,
                )
            )
        if body:
            for child in body.children:
                if child.type == "function_definition":
                    handle_function(child, [], parent_class=name)
                elif child.type == "decorated_definition":
                    handle_decorated(child, parent_class=name)

    def handle_function(
        node: Node,
        decorators: list[str],
        parent_class: str | None = None,
    ) -> None:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return
        name = _node_text(name_node, source)
        params_node = node.child_by_field_name("parameters")
        params = _node_text(params_node, source) if params_node else "()"
        body = node.child_by_field_name("body")
        doc = _extract_python_docstring(body, source)
        qual = f"{parent_class}.{name}" if parent_class else name

        route_info: tuple[str, str] | None = None
        for dec in decorators:
            route_info = parse_decorator_route(dec)
            if route_info:
                break

        kind = (
            SymbolKind.ROUTE
            if route_info
            else (SymbolKind.METHOD if parent_class else SymbolKind.FUNCTION)
        )
        definitions.append(
            SymbolDef(
                symbol_id=f"{file_path}::{qual}",
                file_path=file_path,
                name=name,
                qualified_name=qual,
                kind=kind,
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                signature=f"def {name}{params}",
                docstring=doc,
                decorators=decorators,
                route_method=route_info[0] if route_info else None,
                route_path=route_info[1] if route_info else None,
                parent_symbol=parent_class,
            )
        )
        if route_info:
            route_str = f"{route_info[0]} {route_info[1]}"
            route_strings.add(route_info[1])
            references.append(
                ReferenceRecord(
                    source_file=file_path,
                    source_symbol=qual,
                    edge_kind="EXPOSES_ROUTE",
                    target_name=route_str,
                    line=node.start_point[0] + 1,
                    metadata={"method": route_info[0], "path": route_info[1]},
                )
            )

    def handle_decorated(node: Node, parent_class: str | None = None) -> None:
        decs = [
            _node_text(c, source) for c in node.children if c.type == "decorator"
        ]
        defn = node.child_by_field_name("definition")
        if defn is None:
            for c in node.children:
                if c.type in {"function_definition", "class_definition"}:
                    defn = c
                    break
        if defn is None:
            return
        if defn.type == "function_definition":
            handle_function(defn, decs, parent_class=parent_class)
        elif defn.type == "class_definition":
            handle_class(defn, decs)

    for child in tree_root.children:
        if child.type == "class_definition":
            handle_class(child, [])
        elif child.type == "function_definition":
            handle_function(child, [])
        elif child.type == "decorated_definition":
            handle_decorated(child)
        elif child.type == "expression_statement" and child.children:
            assign = child.children[0]
            if assign.type == "assignment":
                left = assign.child_by_field_name("left")
                right = assign.child_by_field_name("right")
                lhs = _node_text(left, source)
                if lhs == "__all__" and right:
                    for item in _walk_nodes(right):
                        if item.type == "string":
                            exports.append(
                                ExportRecord(exported_name=_strip_quotes(_node_text(item, source)))
                            )
                elif lhs.isupper() and lhs.isidentifier():
                    definitions.append(
                        SymbolDef(
                            symbol_id=f"{file_path}::{lhs}",
                            file_path=file_path,
                            name=lhs,
                            qualified_name=lhs,
                            kind=SymbolKind.CONSTANT,
                            start_line=child.start_point[0] + 1,
                            end_line=child.end_point[0] + 1,
                            signature=_node_text(child, source)[:120],
                        )
                    )
        elif child.type == "import_statement":
            for n in child.children:
                if n.type in {"dotted_name", "aliased_import"}:
                    raw_mod = (
                        _node_text(n.child_by_field_name("name"), source)
                        if n.type == "aliased_import"
                        else _node_text(n, source)
                    )
                    imports.append(ImportStatement(raw_specifier=raw_mod))
        elif child.type == "import_from_statement":
            mod_node = child.child_by_field_name("module_name")
            mod_name = _node_text(mod_node, source) if mod_node else ""
            # Handle relative dots before module_name (e.g., `from . import foo`)
            if not mod_name:
                text_prefix = _node_text(child, source).split("import")[0].replace("from", "").strip()
                mod_name = text_prefix
            else:
                prefix_text = _node_text(child, source)
                m = re.match(r"from\s+(\.+[\w.]*)\s+import", prefix_text)
                if m:
                    mod_name = m.group(1)
            names: list[str] = []
            is_star = False
            saw_import_kw = False
            for sub in child.children:
                if sub.type == "import":
                    saw_import_kw = True
                    continue
                if not saw_import_kw:
                    continue
                if sub.type == "wildcard_import":
                    is_star = True
                elif sub.type == "dotted_name":
                    names.append(_node_text(sub, source))
                elif sub.type == "aliased_import":
                    nm = sub.child_by_field_name("name")
                    if nm:
                        names.append(_node_text(nm, source))
            imports.append(
                ImportStatement(
                    raw_specifier=mod_name,
                    imported_names=names,
                    is_namespace=is_star,
                )
            )
            if file_path.endswith("__init__.py"):
                for nm in names:
                    exports.append(
                        ExportRecord(
                            exported_name=nm,
                            local_name=nm,
                            reexport_source=mod_name,
                        )
                    )
                if is_star:
                    exports.append(
                        ExportRecord(
                            exported_name="*",
                            reexport_source=mod_name,
                            is_star=True,
                        )
                    )

    # Walk full AST for calls, HTTP client calls, and DB reads
    def enclosing_symbol(line: int) -> str | None:
        for d in definitions:
            if d.start_line <= line <= d.end_line and d.kind in {
                SymbolKind.FUNCTION,
                SymbolKind.METHOD,
                SymbolKind.ROUTE,
            }:
                return d.qualified_name
        return None

    for node in _walk_nodes(tree_root):
        if node.type == "call":
            fn_node = node.child_by_field_name("function")
            fn_name = _node_text(fn_node, source)
            line = node.start_point[0] + 1
            src_sym = enclosing_symbol(line)
            if fn_name:
                root_client = fn_name.split(".")[0].lower()
                is_http_client = root_client in _HTTP_CLIENTS
                references.append(
                    ReferenceRecord(
                        source_file=file_path,
                        source_symbol=src_sym,
                        edge_kind="CALLS",
                        target_name=fn_name,
                        line=line,
                        metadata={"http_client": True} if is_http_client else {},
                    )
                )
            # Detect DB table reads (SQLAlchemy query/select or raw SQL)
            args_text = _node_text(node.child_by_field_name("arguments"), source)
            if fn_name.endswith((".query", "select")) and args_text:
                m_model = re.match(r"\(\s*([A-Z][A-Za-z0-9_]*)", args_text)
                if m_model:
                    references.append(
                        ReferenceRecord(
                            source_file=file_path,
                            source_symbol=src_sym,
                            edge_kind="READS_TABLE",
                            target_name=m_model.group(1),
                            line=line,
                        )
                    )
            for m_sql in _DB_CALL_PATTERNS.finditer(args_text):
                references.append(
                    ReferenceRecord(
                        source_file=file_path,
                        source_symbol=src_sym,
                        edge_kind="READS_TABLE",
                        target_name=m_sql.group(1),
                        line=line,
                    )
                )

    identifiers, strings = _collect_identifiers_and_strings(tree_root, source)
    return FileParseResult(
        file_path=file_path,
        language="python",
        definitions=definitions,
        imports=imports,
        exports=exports,
        references=references,
        identifiers=identifiers,
        string_literals=strings,
        route_strings=sorted(route_strings),
    )


# ---------------------------------------------------------------------------
# TypeScript / TSX / JavaScript / JSX AST Extraction
# ---------------------------------------------------------------------------


def _parse_ts_js(
    file_path: str, language: str, tree_root: Node, source: bytes
) -> FileParseResult:
    definitions: list[SymbolDef] = []
    imports: list[ImportStatement] = []
    exports: list[ExportRecord] = []
    references: list[ReferenceRecord] = []
    route_strings: set[str] = set()

    def handle_class(node: Node) -> None:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return
        name = _node_text(name_node, source)
        body = node.child_by_field_name("body")
        line = node.start_point[0] + 1
        definitions.append(
            SymbolDef(
                symbol_id=f"{file_path}::{name}",
                file_path=file_path,
                name=name,
                qualified_name=name,
                kind=SymbolKind.CLASS,
                start_line=line,
                end_line=node.end_point[0] + 1,
                signature=f"class {name}",
            )
        )
        for ch in node.children:
            if ch.type == "class_heritage":
                for clause in ch.children:
                    clause_text = _node_text(clause, source)
                    if clause.type == "extends_clause" or clause_text.startswith("extends"):
                        for sub in clause.children:
                            if sub.type in {"identifier", "type_identifier"}:
                                references.append(
                                    ReferenceRecord(
                                        source_file=file_path,
                                        source_symbol=name,
                                        edge_kind="EXTENDS",
                                        target_name=_node_text(sub, source),
                                        line=line,
                                    )
                                )
                    elif clause.type == "implements_clause" or clause_text.startswith("implements"):
                        for sub in clause.children:
                            if sub.type in {"identifier", "type_identifier"}:
                                references.append(
                                    ReferenceRecord(
                                        source_file=file_path,
                                        source_symbol=name,
                                        edge_kind="IMPLEMENTS",
                                        target_name=_node_text(sub, source),
                                        line=line,
                                    )
                                )
        if body:
            for member in body.children:
                if member.type == "method_definition":
                    mname_node = member.child_by_field_name("name")
                    if mname_node:
                        mname = _node_text(mname_node, source)
                        qual = f"{name}.{mname}"
                        definitions.append(
                            SymbolDef(
                                symbol_id=f"{file_path}::{qual}",
                                file_path=file_path,
                                name=mname,
                                qualified_name=qual,
                                kind=SymbolKind.METHOD,
                                start_line=member.start_point[0] + 1,
                                end_line=member.end_point[0] + 1,
                                signature=f"{mname}(...)",
                                parent_symbol=name,
                            )
                        )

    def handle_declaration(node: Node) -> None:
        if node.type == "class_declaration":
            handle_class(node)
        elif node.type in {"interface_declaration", "type_alias_declaration"}:
            name_node = node.child_by_field_name("name")
            if name_node:
                name = _node_text(name_node, source)
                kind = (
                    SymbolKind.INTERFACE
                    if node.type == "interface_declaration"
                    else SymbolKind.TYPE_ALIAS
                )
                definitions.append(
                    SymbolDef(
                        symbol_id=f"{file_path}::{name}",
                        file_path=file_path,
                        name=name,
                        qualified_name=name,
                        kind=kind,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"{kind.value} {name}",
                    )
                )
        elif node.type == "function_declaration":
            name_node = node.child_by_field_name("name")
            if name_node:
                name = _node_text(name_node, source)
                params = _node_text(node.child_by_field_name("parameters"), source)
                definitions.append(
                    SymbolDef(
                        symbol_id=f"{file_path}::{name}",
                        file_path=file_path,
                        name=name,
                        qualified_name=name,
                        kind=SymbolKind.FUNCTION,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"function {name}{params}",
                    )
                )
        elif node.type in {"lexical_declaration", "variable_declaration"}:
            for ch in node.children:
                if ch.type == "variable_declarator":
                    name_node = ch.child_by_field_name("name")
                    val_node = ch.child_by_field_name("value")
                    if not name_node:
                        continue
                    name = _node_text(name_node, source)
                    if val_node and val_node.type in {"arrow_function", "function_expression", "function"}:
                        params = _node_text(val_node.child_by_field_name("parameters"), source)
                        definitions.append(
                            SymbolDef(
                                symbol_id=f"{file_path}::{name}",
                                file_path=file_path,
                                name=name,
                                qualified_name=name,
                                kind=SymbolKind.FUNCTION,
                                start_line=node.start_point[0] + 1,
                                end_line=node.end_point[0] + 1,
                                signature=f"const {name} = {params} => ...",
                            )
                        )
                    elif name.isupper() and name.isidentifier():
                        definitions.append(
                            SymbolDef(
                                symbol_id=f"{file_path}::{name}",
                                file_path=file_path,
                                name=name,
                                qualified_name=name,
                                kind=SymbolKind.CONSTANT,
                                start_line=node.start_point[0] + 1,
                                end_line=node.end_point[0] + 1,
                                signature=_node_text(node, source)[:120],
                            )
                        )

    def handle_import(node: Node) -> None:
        src_node = node.child_by_field_name("source")
        if not src_node:
            return
        spec = _strip_quotes(_node_text(src_node, source))
        names: list[str] = []
        is_default = False
        is_ns = False
        for ch in _walk_nodes(node):
            if ch.type == "import_specifier":
                nm = ch.child_by_field_name("name")
                if nm:
                    names.append(_node_text(nm, source))
            elif ch.type == "namespace_import":
                is_ns = True
                for sub in ch.children:
                    if sub.type == "identifier":
                        names.append(_node_text(sub, source))
            elif ch.type == "import_clause":
                for sub in ch.children:
                    if sub.type == "identifier":
                        is_default = True
                        names.append(_node_text(sub, source))
        imports.append(
            ImportStatement(
                raw_specifier=spec,
                imported_names=names,
                is_default=is_default,
                is_namespace=is_ns,
            )
        )

    def handle_export(node: Node) -> None:
        src_node = node.child_by_field_name("source")
        reexport_src = _strip_quotes(_node_text(src_node, source)) if src_node else None
        is_default = any(c.type == "default" for c in node.children)
        node_text = _node_text(node, source)

        if reexport_src:
            imports.append(
                ImportStatement(
                    raw_specifier=reexport_src,
                    imported_names=[],
                    is_namespace="*" in node_text,
                )
            )
            if re.search(r"export\s+\*\s+from", node_text):
                exports.append(
                    ExportRecord(
                        exported_name="*",
                        reexport_source=reexport_src,
                        is_star=True,
                    )
                )
            for sp in _walk_nodes(node):
                if sp.type == "export_specifier":
                    nm = sp.child_by_field_name("name")
                    alias = sp.child_by_field_name("alias")
                    local_n = _node_text(nm, source)
                    exp_n = _node_text(alias, source) if alias else local_n
                    exports.append(
                        ExportRecord(
                            exported_name=exp_n,
                            local_name=local_n,
                            reexport_source=reexport_src,
                        )
                    )
                    imports[-1].imported_names.append(local_n)
            return

        decl = node.child_by_field_name("declaration")
        if decl is not None:
            handle_declaration(decl)
            name_node = decl.child_by_field_name("name")
            if name_node:
                exp_name = _node_text(name_node, source)
                exports.append(
                    ExportRecord(
                        exported_name="default" if is_default else exp_name,
                        local_name=exp_name,
                        is_default=is_default,
                    )
                )
            return

        for sp in _walk_nodes(node):
            if sp.type == "export_specifier":
                nm = sp.child_by_field_name("name")
                alias = sp.child_by_field_name("alias")
                local_n = _node_text(nm, source)
                exp_n = _node_text(alias, source) if alias else local_n
                exports.append(
                    ExportRecord(
                        exported_name=exp_n,
                        local_name=local_n,
                        is_default=is_default,
                    )
                )

    for child in tree_root.children:
        if child.type == "import_statement":
            handle_import(child)
        elif child.type == "export_statement":
            handle_export(child)
        else:
            handle_declaration(child)

    def enclosing_symbol(line: int) -> str | None:
        for d in definitions:
            if d.start_line <= line <= d.end_line and d.kind in {
                SymbolKind.FUNCTION,
                SymbolKind.METHOD,
                SymbolKind.ROUTE,
            }:
                return d.qualified_name
        return None

    # Walk calls, Express/Fastify routes, require(), DB queries
    for node in _walk_nodes(tree_root):
        if node.type == "call_expression":
            fn_node = node.child_by_field_name("function")
            args_node = node.child_by_field_name("arguments")
            fn_name = _node_text(fn_node, source)
            args_text = _node_text(args_node, source)
            line = node.start_point[0] + 1
            src_sym = enclosing_symbol(line)

            if fn_name == "require" and args_node:
                for sub in args_node.children:
                    if sub.type == "string":
                        imports.append(
                            ImportStatement(raw_specifier=_strip_quotes(_node_text(sub, source)))
                        )
                        break

            # Express / Hono / Fastify route detection: app.get('/path', handler)
            if "." in fn_name:
                method_part = fn_name.rsplit(".", 1)[-1].lower()
                if method_part in _HTTP_METHODS and args_node:
                    first_str = None
                    for sub in args_node.children:
                        if sub.type == "string":
                            first_str = _strip_quotes(_node_text(sub, source))
                            break
                    if first_str and first_str.startswith("/"):
                        route_label = f"{method_part.upper()} {first_str}"
                        route_strings.add(first_str)
                        definitions.append(
                            SymbolDef(
                                symbol_id=f"{file_path}::route:{route_label}@{line}",
                                file_path=file_path,
                                name=route_label,
                                qualified_name=route_label,
                                kind=SymbolKind.ROUTE,
                                start_line=line,
                                end_line=node.end_point[0] + 1,
                                signature=f"{fn_name}('{first_str}', ...)",
                                route_method=method_part.upper(),
                                route_path=first_str,
                            )
                        )
                        references.append(
                            ReferenceRecord(
                                source_file=file_path,
                                source_symbol=src_sym or route_label,
                                edge_kind="EXPOSES_ROUTE",
                                target_name=route_label,
                                line=line,
                                metadata={"method": method_part.upper(), "path": first_str},
                            )
                        )

            if fn_name:
                root_client = fn_name.split(".")[0].lower()
                is_http_client = root_client in _HTTP_CLIENTS
                references.append(
                    ReferenceRecord(
                        source_file=file_path,
                        source_symbol=src_sym,
                        edge_kind="CALLS",
                        target_name=fn_name,
                        line=line,
                        metadata={"http_client": True} if is_http_client else {},
                    )
                )

            # Prisma / SQL / ORM table read detection
            m_prisma = re.match(r"^(?:prisma|db)\.([a-zA-Z_][a-zA-Z0-9_]*)\.(?:find|select|query|count)", fn_name)
            if m_prisma:
                references.append(
                    ReferenceRecord(
                        source_file=file_path,
                        source_symbol=src_sym,
                        edge_kind="READS_TABLE",
                        target_name=m_prisma.group(1),
                        line=line,
                    )
                )
            for m_sql in _DB_CALL_PATTERNS.finditer(args_text):
                references.append(
                    ReferenceRecord(
                        source_file=file_path,
                        source_symbol=src_sym,
                        edge_kind="READS_TABLE",
                        target_name=m_sql.group(1),
                        line=line,
                    )
                )

    identifiers, strings = _collect_identifiers_and_strings(tree_root, source)
    return FileParseResult(
        file_path=file_path,
        language=language,
        definitions=definitions,
        imports=imports,
        exports=exports,
        references=references,
        identifiers=identifiers,
        string_literals=strings,
        route_strings=sorted(route_strings),
    )


# ---------------------------------------------------------------------------
# Go AST Extraction
# ---------------------------------------------------------------------------


def _parse_go(file_path: str, tree_root: Node, source: bytes) -> FileParseResult:
    definitions: list[SymbolDef] = []
    imports: list[ImportStatement] = []
    references: list[ReferenceRecord] = []
    route_strings: set[str] = set()

    for child in tree_root.children:
        if child.type == "import_declaration":
            for spec in _walk_nodes(child):
                if spec.type == "import_spec":
                    pnode = spec.child_by_field_name("path")
                    if pnode:
                        imports.append(
                            ImportStatement(raw_specifier=_strip_quotes(_node_text(pnode, source)))
                        )
        elif child.type == "type_declaration":
            for spec in _walk_nodes(child):
                if spec.type == "type_spec":
                    nm = spec.child_by_field_name("name")
                    tp = spec.child_by_field_name("type")
                    if nm:
                        name = _node_text(nm, source)
                        kind = (
                            SymbolKind.INTERFACE
                            if tp and tp.type == "interface_type"
                            else SymbolKind.STRUCT
                        )
                        definitions.append(
                            SymbolDef(
                                symbol_id=f"{file_path}::{name}",
                                file_path=file_path,
                                name=name,
                                qualified_name=name,
                                kind=kind,
                                start_line=spec.start_point[0] + 1,
                                end_line=spec.end_point[0] + 1,
                                signature=f"type {name} {kind.value}",
                            )
                        )
        elif child.type in {"function_declaration", "method_declaration"}:
            nm = child.child_by_field_name("name")
            if nm:
                name = _node_text(nm, source)
                params = _node_text(child.child_by_field_name("parameters"), source)
                kind = (
                    SymbolKind.METHOD
                    if child.type == "method_declaration"
                    else SymbolKind.FUNCTION
                )
                definitions.append(
                    SymbolDef(
                        symbol_id=f"{file_path}::{name}",
                        file_path=file_path,
                        name=name,
                        qualified_name=name,
                        kind=kind,
                        start_line=child.start_point[0] + 1,
                        end_line=child.end_point[0] + 1,
                        signature=f"func {name}{params}",
                    )
                )

    for node in _walk_nodes(tree_root):
        if node.type == "call_expression":
            fn = _node_text(node.child_by_field_name("function"), source)
            args = node.child_by_field_name("arguments")
            line = node.start_point[0] + 1
            if fn:
                references.append(
                    ReferenceRecord(
                        source_file=file_path,
                        edge_kind="CALLS",
                        target_name=fn,
                        line=line,
                    )
                )
            if "." in fn and fn.rsplit(".", 1)[-1].lower() in _HTTP_METHODS and args:
                for sub in args.children:
                    if sub.type == "interpreted_string_literal":
                        route_p = _strip_quotes(_node_text(sub, source))
                        if route_p.startswith("/"):
                            route_strings.add(route_p)
                            references.append(
                                ReferenceRecord(
                                    source_file=file_path,
                                    edge_kind="EXPOSES_ROUTE",
                                    target_name=route_p,
                                    line=line,
                                )
                            )
                        break

    identifiers, strings = _collect_identifiers_and_strings(tree_root, source)
    return FileParseResult(
        file_path=file_path,
        language="go",
        definitions=definitions,
        imports=imports,
        references=references,
        identifiers=identifiers,
        string_literals=strings,
        route_strings=sorted(route_strings),
    )


# ---------------------------------------------------------------------------
# Import, Path Alias & Barrel File Resolution
# ---------------------------------------------------------------------------


class PathAliasResolver:
    """Resolves relative imports, tsconfig/pyproject/go.mod aliases, and barrel re-exports."""

    def __init__(self, workspace: Path, known_files: set[str]) -> None:
        self.workspace = workspace
        self.known_files = known_files
        self.ts_base_url: str = ""
        self.ts_paths: dict[str, list[str]] = {}
        self.python_roots: list[str] = [""]
        self.go_module: str | None = None
        self._load_configs()

    def _load_configs(self) -> None:
        for cfg_name in ("tsconfig.json", "jsconfig.json"):
            cfg_path = self.workspace / cfg_name
            if cfg_path.exists():
                try:
                    raw = cfg_path.read_text(encoding="utf-8", errors="ignore")
                    data = json.loads(_strip_json_comments(raw))
                    comp = data.get("compilerOptions", {})
                    self.ts_base_url = str(comp.get("baseUrl", "")).strip("./")
                    paths = comp.get("paths", {})
                    if isinstance(paths, dict):
                        self.ts_paths = {
                            str(k): [str(v) for v in (vals if isinstance(vals, list) else [vals])]
                            for k, vals in paths.items()
                        }
                    break
                except Exception:
                    pass

        pyproject = self.workspace / "pyproject.toml"
        if pyproject.exists():
            try:
                data = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="ignore"))
                if (self.workspace / "src").is_dir():
                    self.python_roots.append("src")
                pytest_opts = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
                for p in pytest_opts.get("pythonpath", []):
                    if p not in self.python_roots:
                        self.python_roots.append(str(p).strip("./"))
            except Exception:
                pass
        elif (self.workspace / "src").is_dir():
            self.python_roots.append("src")

        gomod = self.workspace / "go.mod"
        if gomod.exists():
            for line in gomod.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("module "):
                    self.go_module = line.split()[1].strip()
                    break

    def _probe_candidate(self, rel_candidate: str, language: str) -> str | None:
        norm = Path(rel_candidate).as_posix().lstrip("./")
        if norm in self.known_files:
            return norm
        if language == "python":
            for suffix in (".py", "/__init__.py"):
                cand = f"{norm}{suffix}"
                if cand in self.known_files:
                    return cand
        elif language in {"typescript", "tsx", "javascript", "jsx"}:
            for ext in _TS_EXTENSIONS:
                cand = f"{norm}{ext}"
                if cand in self.known_files:
                    return cand
            for ext in _TS_EXTENSIONS:
                cand = f"{norm}/index{ext}"
                if cand in self.known_files:
                    return cand
        elif language == "go":
            prefix = f"{norm}/"
            matches = sorted(
                f for f in self.known_files if f.startswith(prefix) and f.endswith(".go")
            )
            if matches:
                return matches[0]
        return None

    def resolve_import_target(
        self, source_file: str, language: str, specifier: str
    ) -> str | None:
        if not specifier:
            return None
        source_dir = Path(source_file).parent

        if language == "python":
            if specifier.startswith("."):
                dots = len(specifier) - len(specifier.lstrip("."))
                remainder = specifier[dots:]
                base = source_dir
                for _ in range(dots - 1):
                    base = base.parent
                sub = remainder.replace(".", "/")
                target_rel = (base / sub).as_posix() if sub else base.as_posix()
                return self._probe_candidate(target_rel, "python")
            mod_path = specifier.replace(".", "/")
            for root in self.python_roots:
                cand = f"{root}/{mod_path}" if root else mod_path
                hit = self._probe_candidate(cand, "python")
                if hit:
                    return hit
            return None

        if language in {"typescript", "tsx", "javascript", "jsx"}:
            if specifier.startswith("."):
                joined = Path(os.path.normpath((source_dir / specifier).as_posix())).as_posix()
                return self._probe_candidate(joined, language)
            # Check tsconfig paths aliases (e.g. "@/*": ["src/*"])
            for pattern, replacements in self.ts_paths.items():
                if "*" in pattern:
                    prefix, suffix = pattern.split("*", 1)
                    if specifier.startswith(prefix) and specifier.endswith(suffix):
                        captured = specifier[len(prefix) : len(specifier) - len(suffix) if suffix else None]
                        for rep in replacements:
                            mapped = rep.replace("*", captured)
                            if self.ts_base_url and not mapped.startswith(self.ts_base_url):
                                mapped = f"{self.ts_base_url}/{mapped}"
                            hit = self._probe_candidate(mapped, language)
                            if hit:
                                return hit
                elif specifier == pattern:
                    for rep in replacements:
                        mapped = f"{self.ts_base_url}/{rep}" if self.ts_base_url else rep
                        hit = self._probe_candidate(mapped, language)
                        if hit:
                            return hit
            # Check baseUrl direct import
            if self.ts_base_url:
                hit = self._probe_candidate(f"{self.ts_base_url}/{specifier}", language)
                if hit:
                    return hit
            return None

        if language == "go" and self.go_module and specifier.startswith(self.go_module):
            rel = specifier[len(self.go_module) :].lstrip("/")
            return self._probe_candidate(rel, "go")

        return None


import os  # noqa: E402


def _follow_barrel_reexport(
    target_file: str,
    imported_names: list[str],
    parsed_files: dict[str, FileParseResult],
    resolver: PathAliasResolver,
    visited: set[str] | None = None,
) -> tuple[str, str | None]:
    """If `target_file` is a barrel file re-exporting symbols, resolve to the true source file."""
    if visited is None:
        visited = set()
    if target_file in visited:
        return target_file, None
    visited.add(target_file)

    fname = Path(target_file).name
    if fname not in _BARREL_FILES:
        return target_file, None

    fp = parsed_files.get(target_file)
    if fp is None or not fp.exports:
        return target_file, None

    # Match requested imported symbols against re-exports
    for imp_name in imported_names:
        for exp in fp.exports:
            if exp.reexport_source and (exp.exported_name == imp_name or exp.is_star):
                next_file = resolver.resolve_import_target(
                    target_file, fp.language, exp.reexport_source
                )
                if next_file:
                    true_file, _ = _follow_barrel_reexport(
                        next_file, [imp_name], parsed_files, resolver, visited
                    )
                    return true_file, target_file

    # Fallback: if barrel has a single star or re-export target and no named match
    reexports = [e for e in fp.exports if e.reexport_source]
    if len(reexports) == 1:
        next_file = resolver.resolve_import_target(
            target_file, fp.language, reexports[0].reexport_source or ""
        )
        if next_file:
            true_file, _ = _follow_barrel_reexport(
                next_file, imported_names, parsed_files, resolver, visited
            )
            return true_file, target_file

    return target_file, None


def parse_repository(acquisition: AcquisitionResult) -> ParseResult:
    """Stage 2 entry point: parse all supported files with Tree-sitter and resolve edges."""
    workspace = Path(acquisition.workspace_path)
    parsers: dict[str, Parser] = {
        lang: _make_parser(ts_lang) for lang, ts_lang in _LANGUAGES.items()
    }

    parsed_files: dict[str, FileParseResult] = {}
    for af in acquisition.files:
        parser = parsers.get(af.language)
        if parser is None:
            continue
        full_path = workspace / af.rel_path
        source = full_path.read_bytes()
        tree = parser.parse(source)
        if af.language == "python":
            res = _parse_python(af.rel_path, tree.root_node, source)
        elif af.language in {"typescript", "tsx", "javascript", "jsx"}:
            res = _parse_ts_js(af.rel_path, af.language, tree.root_node, source)
        elif af.language == "go":
            res = _parse_go(af.rel_path, tree.root_node, source)
        else:
            continue
        res.parse_errors = 1 if tree.root_node.has_error else 0
        parsed_files[af.rel_path] = res

    known_files = set(acquisition.files[i].rel_path for i in range(len(acquisition.files)))
    resolver = PathAliasResolver(workspace, known_files)

    # Index top-level definitions by file & name for CALLS/EXTENDS resolution
    defs_by_name: dict[str, list[SymbolDef]] = {}
    for fp in parsed_files.values():
        for d in fp.definitions:
            defs_by_name.setdefault(d.name, []).append(d)

    resolved_imports = 0
    unresolved_imports = 0

    for fp in parsed_files.values():
        imported_symbol_to_file: dict[str, str] = {}
        for imp in fp.imports:
            direct = resolver.resolve_import_target(
                fp.file_path, fp.language, imp.raw_specifier
            )
            if direct:
                true_target, barrel = _follow_barrel_reexport(
                    direct, imp.imported_names, parsed_files, resolver
                )
                imp.resolved_file = true_target
                imp.via_barrel = barrel
                resolved_imports += 1
                for nm in imp.imported_names:
                    imported_symbol_to_file[nm] = true_target
                fp.references.append(
                    ReferenceRecord(
                        source_file=fp.file_path,
                        edge_kind="IMPORTS",
                        target_name=imp.raw_specifier,
                        target_file=true_target,
                        metadata={"via_barrel": barrel} if barrel else {},
                    )
                )
            else:
                unresolved_imports += 1

        # Resolve CALLS / EXTENDS / IMPLEMENTS target_file where possible
        local_names = {d.name for d in fp.definitions}
        for ref in fp.references:
            if ref.edge_kind in {"CALLS", "EXTENDS", "IMPLEMENTS"} and not ref.target_file:
                base_name = ref.target_name.split(".")[-1].split("(")[0]
                root_name = ref.target_name.split(".")[0]
                if base_name in imported_symbol_to_file:
                    ref.target_file = imported_symbol_to_file[base_name]
                    ref.target_symbol = base_name
                elif root_name in imported_symbol_to_file:
                    ref.target_file = imported_symbol_to_file[root_name]
                    ref.target_symbol = base_name
                elif base_name in local_names:
                    ref.target_file = fp.file_path
                    ref.target_symbol = base_name
                elif base_name in defs_by_name and len(defs_by_name[base_name]) == 1:
                    ref.target_file = defs_by_name[base_name][0].file_path
                    ref.target_symbol = base_name

    total_defs = sum(len(fp.definitions) for fp in parsed_files.values())
    total_refs = sum(len(fp.references) for fp in parsed_files.values())

    return ParseResult(
        repo_name=acquisition.repo_name,
        files=parsed_files,
        total_definitions=total_defs,
        total_references=total_refs,
        resolved_imports=resolved_imports,
        unresolved_imports=unresolved_imports,
    )
