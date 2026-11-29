"""Bulk import of medicines, allergy classes and interactions from CSV files.

The files use the columns of the curated files in `data/`. All the files of one import are checked as one change,
so an interaction may name an ingredient whose medicine arrives in the same import. Nothing is written unless
every row passes, and then every row goes live together as a single knowledge-base revision.

A row replaces the live entry it identifies (by its ID, or failing that by what it describes) and otherwise adds
one. A row identical to the live entry is skipped, so importing the same file twice changes nothing. An import
never removes an entry.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .. import security
from ..contracts.audit import AuditEvent
from ..kb.loader import (BaseRows, KnowledgeBase, KnowledgeBaseError, OverlayEntry, build_kb, build_tolerant, norm,
                         split_ingredients, split_multi)
from ..store import knowledge as store
from ..store import repo
from ..store.db import Database
from . import models, overlay, review
from .changes import ImpactNotAcknowledged, InvalidChange
from .reload import KbWatcher

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
# Looking for look-alike entries compares each new row with the whole catalogue, so only so many are looked at.
MAX_SIMILARITY_ROWS = 100
MAX_WARNINGS = 50

KINDS: tuple[str, ...] = ("drug", "allergy_class", "interaction")  # medicines first: the others name them
ID_COLUMN = {"drug": "catalogue_id", "allergy_class": "allergy_class", "interaction": "rule_id"}


@dataclass(frozen=True)
class Columns:
    required: tuple[str, ...]
    optional: tuple[str, ...]
    renamed: dict[str, str]  # file column -> body field
    lists: tuple[str, ...]  # ";" separates the items

    @property
    def all(self) -> tuple[str, ...]:
        return (*self.required, *self.optional)


COLUMNS = {
    "drug": Columns(
        required=("brand_names", "active_ingredients", "strength", "form", "drug_class", "source"),
        optional=("catalogue_id", "rxcui_ingredient", "duplicate_groups"),
        renamed={"rxcui_ingredient": "rxcui"}, lists=("brand_names", "duplicate_groups")),
    "allergy_class": Columns(
        required=("allergy_class", "trigger_ingredients", "cross_reactive_ingredients", "cross_reactivity_notes",
                  "recommended_action", "source"),
        optional=("aliases", "trigger_severity", "trigger_disposition", "cross_severity", "cross_disposition"),
        renamed={"allergy_class": "name"}, lists=("trigger_ingredients", "cross_reactive_ingredients", "aliases")),
    "interaction": Columns(
        required=("drug_a", "drug_b", "severity", "mechanism_effect", "recommended_action", "source"),
        optional=("rule_id",), renamed={}, lists=()),
}
# The order the template lists them in: as in the curated files, then the extras.
TEMPLATE_ORDER = {
    "drug": ("catalogue_id", "brand_names", "active_ingredients", "strength", "form", "rxcui_ingredient",
             "drug_class", "source", "duplicate_groups"),
    "allergy_class": COLUMNS["allergy_class"].all,
    "interaction": ("rule_id", "drug_a", "drug_b", "severity", "mechanism_effect", "recommended_action", "source"),
}


@dataclass(frozen=True)
class Upload:
    kind: str
    name: str
    data: bytes


@dataclass
class Row:
    kind: str
    file: str
    line: int  # as a spreadsheet numbers it: the header is line 1
    given_id: str | None
    body: dict[str, Any]
    columns: frozenset[str]  # body fields the file had a column for
    key: str = ""
    action: str = ""  # add | replace | unchanged
    before: dict[str, Any] | None = None


@dataclass(frozen=True)
class Problem:
    file: str
    message: str
    line: int | None = None
    column: str | None = None

    def text(self) -> str:
        where = f"{self.file} line {self.line}" if self.line else self.file
        return f"{where}: {self.column + ': ' if self.column else ''}{self.message}"

    def public(self) -> dict[str, Any]:
        return {"file": self.file, "line": self.line, "column": self.column, "message": self.message}


@dataclass
class Plan:
    rows: list[Row]
    errors: list[Problem]
    warnings: list[str] = field(default_factory=list)
    impact: dict[str, Any] | None = None
    version_before: str = ""
    kb: KnowledgeBase | None = None  # the candidate, when every row passes
    entries: list[OverlayEntry] = field(default_factory=list)  # the candidate's overlay

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def changes(self) -> list[Row]:
        return [r for r in self.rows if r.action in ("add", "replace")]

    @property
    def changes_cases(self) -> bool:
        return bool(self.impact and self.impact.get("changed_cases"))

    def counts(self) -> dict[str, int]:
        return {action: sum(r.action == action for r in self.rows) for action in ("add", "replace", "unchanged")}


# --- reading the files ------------------------------------------------------------

def parse_csv(upload: Upload) -> tuple[list[Row], list[Problem]]:
    """The rows of one file, each cleaned like an entry typed into the form, and everything wrong with it."""
    spec, name = COLUMNS[upload.kind], upload.name

    def refuse(message: str) -> tuple[list[Row], list[Problem]]:
        return [], [Problem(name, message)]

    if len(upload.data) > MAX_FILE_BYTES:
        return refuse(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB. Split it.")
    try:
        text = upload.data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return refuse("The file is not UTF-8 text. In a spreadsheet, save it as 'CSV UTF-8'.")
    if "\0" in text:
        return refuse("This is not a CSV file.")
    try:
        records = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as exc:
        return refuse(f"The file could not be read as CSV: {exc}.")
    if not records:
        return refuse("The file is empty.")

    header = [h.strip().lower() for h in records[0]]
    while header and not header[-1]:
        header.pop()
    problems = []
    missing = [c for c in spec.required if c not in header]
    unknown = [h for h in header if h not in spec.all]
    repeated = sorted({h for h in header if header.count(h) > 1})
    if missing:
        problems.append(f"Missing column(s): {', '.join(missing)}.")
    if unknown:
        problems.append(f"Unknown column(s): {', '.join(h or '(blank)' for h in unknown)}. "
                        f"This file may have: {', '.join(TEMPLATE_ORDER[upload.kind])}.")
    if repeated:
        problems.append(f"Column(s) listed twice: {', '.join(repeated)}.")
    if problems:
        return [], [Problem(name, message, line=1) for message in problems]

    data = [(number, cells) for number, cells in enumerate(records[1:], start=2) if any(c.strip() for c in cells)]
    if not data:
        return refuse("The file has a header but no rows.")
    if len(data) > MAX_ROWS:
        return refuse(f"The file has {len(data)} rows; one import takes up to {MAX_ROWS} per file.")

    rows: list[Row] = []
    errors: list[Problem] = []
    for number, cells in data:
        if any(c.strip() for c in cells[len(header):]) or len(cells) < len(header):
            errors.append(Problem(name, f"Expected {len(header)} values but found {len(cells)}. Put quotes around "
                                        "text that contains commas.", line=number))
            continue
        values = {column: cells[i].strip() for i, column in enumerate(header)}
        given_id = values.pop("catalogue_id", "") or values.pop("rule_id", "") or None
        body: dict[str, Any] = {}
        for column, value in values.items():
            key = spec.renamed.get(column, column)
            if column in spec.lists:
                body[key] = split_multi(value)
            elif value:
                body[key] = value.lower() if column.endswith(("severity", "disposition")) else value
            elif column in spec.required:
                body[key] = value  # reported as missing by the entry's own check
        rows.append(Row(upload.kind, name, number, given_id, body,
                        frozenset(spec.renamed.get(c, c) for c in values)))
    return rows, errors


def _check_row(row: Row, inherited: dict[str, Any] | None) -> list[Problem]:
    """Check the row as an entry. A column the file does not have keeps what the live entry already says."""
    spec = COLUMNS[row.kind]
    body = dict(row.body)
    if inherited:
        for key, value in inherited.items():
            if key not in row.columns:
                body[key] = value
    try:
        row.body = models.parse_body(row.kind, body)
    except ValidationError as exc:
        back = {v: k for k, v in spec.renamed.items()}
        problems = []
        for error in exc.errors():
            field_name = str(error["loc"][0]) if error["loc"] else None
            message = error["msg"].removeprefix("Value error, ")
            if error["type"] == "string_too_short" and not error.get("input"):
                message = "This value is missing."
            column = back.get(field_name, field_name) if field_name else None
            problems.append(Problem(row.file, message, line=row.line, column=column))
        return problems
    if review.mentions_nic(row.body):
        return [Problem(row.file, review.NIC_MESSAGE, line=row.line)]
    return []


# --- working out what each row does -------------------------------------------------

def _keys(label: str) -> frozenset[str]:
    return frozenset(norm(i) for i in split_ingredients(label))


def _pair(body: dict[str, Any]) -> frozenset[frozenset[str]]:
    return frozenset((_keys(body["drug_a"]), _keys(body["drug_b"])))


class _Index:
    """The live entries by what a row can name them with, so a large import does not search them once per row."""

    def __init__(self, kb: KnowledgeBase, entries: list[OverlayEntry]) -> None:
        self.kb = kb
        self.overlay = {(e.kind, e.key): e for e in entries}
        self.products: dict[tuple, list] = {}
        for drug in kb.drugs.values():
            self.products.setdefault((drug.ingredient_keys, norm(drug.strength), norm(drug.form)), []).append(drug)
        self.pairs: dict[frozenset, list[str]] = {}
        for rule in kb.interactions:
            pair = frozenset((rule.side_a.ingredient_keys, rule.side_b.ingredient_keys))
            self.pairs.setdefault(pair, []).append(rule.rule_id)

    def current(self, kind: str, key: str) -> dict[str, Any] | None:
        entry = self.overlay.get((kind, key))
        return overlay.current_body(self.kb, [entry] if entry else [], kind, key)

    def matches(self, row: Row) -> list[str]:
        """Live entries that describe the same thing as a row that names none by ID."""
        body = row.body
        if row.kind == "drug":
            product = (_keys(str(body.get("active_ingredients", ""))), norm(str(body.get("strength", ""))),
                       norm(str(body.get("form", ""))))
            brands = {norm(str(b)) for b in body.get("brand_names", [])}
            return [d.catalogue_id for d in self.products.get(product, []) if brands & {norm(b) for b in d.brand_names}]
        if row.kind == "interaction":
            if not (body.get("drug_a") and body.get("drug_b")):
                return []
            return list(self.pairs.get(_pair(body), []))
        name = re.sub(r"[\s-]+", "_", str(body.get("name", "")).strip().lower())
        return [name] if name in self.kb.allergy_classes else []


def _resolve(row: Row, index: _Index, known: dict[str, frozenset[str]], warnings: list[str]) -> list[Problem]:
    """Decide which entry a row is about, check it and say whether it adds, replaces or changes nothing."""
    key = None
    if row.given_id:
        if row.given_id in known[row.kind] or index.current(row.kind, row.given_id) is not None:
            key = row.given_id
        else:
            warnings.append(f"{row.file} line {row.line}: there is no entry {row.given_id}; the ID is ignored.")
    if key is None:
        found = index.matches(row)
        if len(found) > 1:
            return [Problem(row.file, f"This matches {', '.join(sorted(found))}. Give the {ID_COLUMN[row.kind]} "
                                      "of the one to replace.", line=row.line)]
        key = found[0] if found else None
    current = index.current(row.kind, key) if key else None
    problems = _check_row(row, current)
    if problems:
        return problems
    if key is None:
        # Placeholders until the import is applied, when real keys are allocated.
        key = row.body["name"] if row.kind == "allergy_class" else f"new-{row.kind}-{row.line}"
        row.action = "add"
    elif row.kind == "allergy_class" and row.body["name"] != key:
        return [Problem(row.file, "An allergy class cannot be renamed.", line=row.line, column="allergy_class")]
    else:
        # An entry that was removed comes back; one that never existed is new.
        row.action = "replace" if current is not None or key in known[row.kind] else "add"
    row.key, row.before = key, current
    if current is not None:
        try:
            if models.parse_body(row.kind, current) == row.body:
                row.action = "unchanged"
        except ValidationError:
            pass  # a curated row the form would not accept as it is: the file's version replaces it
    return []


def _reference_problems(kb: KnowledgeBase, changes: list[Row]) -> list[Problem]:
    """Names a row relies on that nothing provides, reported against the row rather than as a failed build."""
    products = {d.catalogue_id: d.ingredient_keys for d in kb.drugs.values()}
    for row in changes:
        if row.kind == "drug":
            products[row.key] = _keys(row.body["active_ingredients"])
    available = frozenset().union(*products.values())
    groups = {r.rule_id for r in kb.duplicates}
    problems = []
    for row in changes:
        if row.kind == "drug":
            unknown = sorted(set(row.body.get("duplicate_groups") or ()) - groups)
            if unknown:
                problems.append(Problem(row.file, f"Unknown duplicate group(s): {', '.join(unknown)}.",
                                        line=row.line, column="duplicate_groups"))
            continue
        sides = ([(c, row.body[c]) for c in ("drug_a", "drug_b")] if row.kind == "interaction" else
                 [(c, label) for c in ("trigger_ingredients", "cross_reactive_ingredients") for label in row.body[c]])
        for column, label in sides:
            missing = [part for part in split_ingredients(label) if norm(part) not in available]
            if missing:
                problems.append(Problem(
                    row.file, f"No medicine contains {', '.join(missing)}. Add one to the medicines file, or "
                              "correct the spelling.", line=row.line, column=column))
    return problems


def _conflict_problems(candidate: KnowledgeBase, changes: list[Row]) -> list[Problem]:
    """What the loader would accept but must not happen, checked with the whole import in place so that two rows
    of the same file cannot clash unnoticed."""
    pairs: dict[frozenset, list[str]] = {}
    for rule in candidate.interactions:
        pairs.setdefault(frozenset((rule.side_a.ingredient_keys, rule.side_b.ingredient_keys)), []).append(rule.rule_id)
    lines = {r.key: r.line for r in changes}
    problems = []
    for row in changes:
        if row.kind == "drug":
            found = overlay._conflicts(candidate, "drug", "change", row.key, row.body)
        elif row.kind == "interaction":
            others = [k for k in pairs.get(_pair(row.body), []) if k != row.key]
            found = [f"{_describe_key(k, lines)} already covers {row.body['drug_a']} with {row.body['drug_b']}."
                     for k in others]
        else:
            found = []  # one class per name is settled when keys are resolved; aliases when the whole is built
        for message in found:
            for key, line in lines.items():
                if key.startswith("new-"):
                    message = message.replace(key, f"line {line}")
            problems.append(Problem(row.file, message, line=row.line))
    return problems


def _describe_key(key: str, lines: dict[str, int]) -> str:
    return f"Line {lines[key]}" if key.startswith("new-") else key


def _candidate_entry(kb: KnowledgeBase, base: BaseRows, row: Row, key: str, entry_id: str) -> OverlayEntry:
    action = "add" if row.action == "add" else "change"
    return overlay.candidate_entry(kb, base, row.kind, action, key, row.body, entry_id=entry_id, origin="admin")


def plan_batch(base: BaseRows, kb: KnowledgeBase, entries: list[OverlayEntry], uploads: list[Upload],
               data_dir: Path, known: dict[str, frozenset[str]] | None = None, *,
               with_impact: bool = True) -> Plan:
    """Dry run of a whole import against the live knowledge base (`kb` built from `base` and `entries`).

    `known` holds the keys of each kind that exist in history, so a removed entry can be restored by its ID."""
    known = known or {kind: frozenset() for kind in KINDS}
    rows: list[Row] = []
    errors: list[Problem] = []
    warnings: list[str] = []
    for upload in sorted(uploads, key=lambda u: KINDS.index(u.kind)):
        parsed, problems = parse_csv(upload)
        rows.extend(parsed)
        errors.extend(problems)

    seen: dict[tuple[str, str], int] = {}
    resolved: list[Row] = []
    index = _Index(kb, entries)
    for row in rows:
        problems = _resolve(row, index, known, warnings)
        if problems:
            errors.extend(problems)
            continue
        first = seen.setdefault((row.kind, row.key), row.line)
        if first != row.line:
            what = row.key if not row.key.startswith("new-") else "the same entry"
            errors.append(Problem(row.file, f"Line {first} is already about {what}.", line=row.line))
            continue
        resolved.append(row)

    changes = [r for r in resolved if r.action != "unchanged"]
    errors.extend(_reference_problems(kb, changes))
    plan = Plan(rows=rows, errors=errors, warnings=warnings, version_before=kb.version)

    if not errors:
        changed = {(r.kind, r.key) for r in changes}
        added = [_candidate_entry(kb, base, r, r.key, f"{overlay.PREVIEW_ID}_{i}") for i, r in enumerate(changes)]
        plan.entries = [*(e for e in entries if (e.kind, e.key) not in changed), *added]
        try:
            plan.kb = build_kb(base, plan.entries) if changes else kb
        except KnowledgeBaseError as exc:
            message = str(exc)
            culprit = next((r for r in changes if re.search(rf"(?<![\w-]){re.escape(r.key)}(?![\w-])", message)), None)
            if culprit:
                plan.errors.append(Problem(culprit.file, message.replace(culprit.key, "this entry"),
                                           line=culprit.line))
            else:
                plan.errors.append(Problem("The files together", message))
        else:
            plan.errors.extend(_conflict_problems(plan.kb, changes))

    if plan.errors:
        plan.kb = None
    elif plan.kb is not None:
        new = [r for r in changes if r.action == "add"]
        for row in new[:MAX_SIMILARITY_ROWS]:
            plan.warnings.extend(f"{row.file} line {row.line}: {w}"
                                 for w in overlay.similar_entries(kb, row.kind, row.key, row.body))
        if len(new) > MAX_SIMILARITY_ROWS:
            plan.warnings.insert(0, f"Only the first {MAX_SIMILARITY_ROWS} new rows were compared with existing "
                                    "entries for look-alikes.")
        if with_impact and changes:
            plan.impact = overlay.screening_impact(data_dir, kb, plan.kb)
    if len(plan.warnings) > MAX_WARNINGS:
        hidden = len(plan.warnings) - MAX_WARNINGS
        plan.warnings = [*plan.warnings[:MAX_WARNINGS], f"… and {hidden} more warnings."]
    plan.errors.sort(key=lambda p: (p.file, p.line or 0))
    return plan


async def known_keys(db: Database) -> dict[str, frozenset[str]]:
    return {kind: await store.known_keys(db, kind) for kind in KINDS}


# --- applying -----------------------------------------------------------------------

class Stale(Exception):
    """The knowledge base changed after the administrator looked at the preview."""


@dataclass(frozen=True)
class Applied:
    import_id: str
    counts: dict[str, int]
    version_before: str
    version_after: str
    entry_ids: tuple[str, ...]


def file_facts(uploads: list[Upload], rows: list[Row]) -> list[dict[str, Any]]:
    return [{"kind": u.kind, "name": u.name, "sha256": hashlib.sha256(u.data).hexdigest(),
             "rows": sum(r.kind == u.kind for r in rows)} for u in uploads]


async def apply_batch(db: Database, watcher: KbWatcher, data_dir: Path, *, uploads: list[Upload], actor_id: str,
                      actor_role: str, reason: str, expected_version: str, impact_acknowledged: bool) -> Applied:
    """Check the import again against the knowledge base as it is now and, if every row holds, make it live.

    One transaction holding the revision lock writes the import record, the entries, their audit events and the new
    revision. Raises Stale, InvalidChange or ImpactNotAcknowledged without changing anything."""
    known = await known_keys(db)
    import_id = security.new_id("kbi")
    async with db.pool.connection() as conn, conn.transaction():
        await store.lock_revision(conn)
        entries = await store.live_entries_in(conn)
        current, used, _ = await asyncio.to_thread(build_tolerant, watcher.base, entries)
        if current.version != expected_version:
            raise Stale()
        plan = await asyncio.to_thread(plan_batch, watcher.base, current, used, uploads, data_dir, known)
        if not plan.ok:
            raise InvalidChange([p.text() for p in plan.errors])
        changes = plan.changes
        if not changes:
            raise InvalidChange(["Every row is already live: there is nothing to import."])
        if plan.changes_cases and not impact_acknowledged:
            raise ImpactNotAcknowledged(plan.impact or {})

        written: list[tuple[Row, OverlayEntry]] = []
        for row in changes:
            key = row.key
            if key.startswith("new-"):
                key = await store.next_key(conn, row.kind)
            written.append((row, _candidate_entry(current, watcher.base, row, key, security.new_id("kbe"))))
        replaced = {(e.kind, e.key) for _, e in written}
        final = await asyncio.to_thread(
            build_kb, watcher.base,
            [*(e for e in used if (e.kind, e.key) not in replaced), *(e for _, e in written)])

        counts = plan.counts()
        files = file_facts(uploads, plan.rows)
        await store.create_import(conn, import_id=import_id, created_by=actor_id, reason=reason, files=files,
                                  counts=counts, before=current.version, after=final.version)
        note = f"Bulk import {import_id}: {reason}"
        for row, entry in written:
            await store.write_entry(conn, entry=entry, proposal_id=None, reason=note, created_by=actor_id,
                                    import_id=import_id)
            # The same events as a change made one at a time, so an entry's history reads the same either way.
            await repo.audit_in(conn, AuditEvent(
                actor_id=actor_id, actor_role=actor_role,
                action="kb.entry.added" if row.action == "add" else "kb.entry.changed", entity=entry.entry_id,
                before={"kb_version": current.version, "body": row.before},
                after={"kb_version": final.version, "key": entry.key, "kind": row.kind, "body": entry.body},
                note=note, kb_version=final.version))
        await repo.audit_in(conn, AuditEvent(
            actor_id=actor_id, actor_role=actor_role, action="kb.import.applied", entity=import_id,
            before={"kb_version": current.version},
            after={"kb_version": final.version, "counts": counts, "files": files}, note=reason,
            kb_version=final.version))
        await store.bump_revision(conn, final.version)
    await watcher.refresh()  # this worker serves the new version from the reply onwards
    return Applied(import_id, counts, current.version, final.version, tuple(e.entry_id for _, e in written))


# --- templates ----------------------------------------------------------------------

def template(kind: str, kb: KnowledgeBase) -> str:
    """A header row and one live entry as an example, so that importing the template unedited changes nothing."""
    spec, columns = COLUMNS[kind], TEMPLATE_ORDER[kind]
    key = next(iter({"drug": kb.drugs, "allergy_class": kb.allergy_classes,
                     "interaction": [r.rule_id for r in kb.interactions]}[kind]), None)
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(columns)
    body = overlay.current_body(kb, [], kind, key) if key else None
    if body:
        cells = []
        for column in columns:
            value = key if column == ID_COLUMN[kind] else body.get(spec.renamed.get(column, column))
            cells.append("; ".join(value) if isinstance(value, (list, tuple)) else value or "")
        writer.writerow(cells)
    return out.getvalue()
