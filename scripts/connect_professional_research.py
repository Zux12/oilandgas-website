#!/usr/bin/env python3
"""Validate public professional research reports and publish the Connect overlay.

The scheduled research agent searches the web and writes immutable reports in
connect-data/research-batches/. This module validates identities and provenance,
maintains the next research queue, and publishes accepted findings. No network
access, generated email addresses, inferred job titles, or outreach is involved.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
BATCH_SIZE = 40
CLASSES = {"Core I&C", "I&C-Related", "Other Disciplines", "Needs role verification"}
OUTCOMES = {"supported", "no_match", "ambiguous", "source_unavailable"}
RETRY_DAYS = {"supported": 90, "no_match": 7, "ambiguous": 7, "source_unavailable": 1}
EVIDENCE_PATH = "connect-data/professional-role-evidence.json"
STATE_PATH = "connect-data/professional-research-state.json"
QUEUE_PATH = "connect-data/professional-research-queue.json"
ENRICHMENT_PATH = "connect-data/contact-enrichment.json"
PROGRESS_PATH = "connect-data/enrichment-progress.json"
LEGACY_PATH = "connect-data/verified-role-evidence-2026-12-09.json"
PUBLISHED_PATHS = [EVIDENCE_PATH, STATE_PATH, QUEUE_PATH, ENRICHMENT_PATH, PROGRESS_PATH]
DISCIPLINE_SOURCES = {"linkedin_about", "linkedin_about_excerpt", "professional_bio",
                      "professional_profile", "technical_source"}


def now_utc():
    return dt.datetime.now(UTC).replace(microsecond=0)


def iso(value):
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def norm(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", str(value or "")).lower()).strip()


def name_tokens(value):
    words = re.sub(r"[^a-z0-9 ]", " ", norm(value)).split()
    particles = {"ir", "ts", "dr", "prof", "professor", "dato", "datuk", "bin", "binti", "bt", "b", "al"}
    return ["m" if w in {"mohd", "mohammad", "muhammad"} else w for w in words if w not in particles]


def person_key(name, company):
    # A counting key only: never used to merge email records or identities.
    org = "petronas" if re.search(r"petronas|mrcsb|ppmsb|malaysian refining|melaka refining", norm(company)) else norm(company)
    return " ".join(name_tokens(name)) + "|" + org


def public_https(value):
    try:
        p = urlsplit(str(value or ""))
        host = (p.hostname or "").lower()
        if p.scheme != "https" or not host or "." not in host or p.username or p.password or p.port not in (None, 443):
            return False
        if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".localhost")):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            return True
    except (ValueError, TypeError):
        return False


def read_json(root, path, default=None, required=False):
    file = root / path
    if not file.exists():
        if required:
            raise ValueError("Required source is missing: " + path)
        return copy.deepcopy(default)
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("Invalid JSON source: " + path) from exc


def write_json(root, path, value):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if target.exists() and target.read_text(encoding="utf-8") == payload:
        return
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_text(payload, encoding="utf-8")
    temp.replace(target)


def parse_timestamp(value, label="timestamp"):
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("timezone missing")
        return parsed.astimezone(UTC)
    except (TypeError, ValueError) as exc:
        raise ValueError(label + " must be an ISO timestamp with timezone") from exc


def checked_timestamp(value):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value or "")):
        return dt.datetime.combine(dt.date.fromisoformat(value), dt.time(), UTC)
    return parse_timestamp(value, "checked_at")


def source_date(value, checked_at):
    value = str(value or "")
    if not value:
        return ""
    if not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
        raise ValueError("Source date must be YYYY, YYYY-MM, YYYY-MM-DD or empty when unknown")
    try:
        first = dt.date.fromisoformat(value + ("-01-01" if len(value) == 4 else "-01" if len(value) == 7 else ""))
    except ValueError as exc:
        raise ValueError("Invalid source date") from exc
    if first > checked_at.date():
        raise ValueError("Source date cannot be later than the actual research")
    return value


def classify(record):
    if record.get("classification") in CLASSES:
        return record["classification"]
    text = norm(str(record.get("role") or "") + " " + str(record.get("discipline") or ""))
    if not text:
        return "Needs role verification"
    if re.search(r"sales|distributor|training coordination|recruitment|marketing|procurement|business development|commercial", text):
        return "I&C-Related"
    if re.search(r"instrumentation|process control|process automation|control system|control engineer|metering engineer|dcs|scada|sis|plc|paco|analyzer engineer|analyser engineer|advanced process control|control valve", text):
        return "Core I&C"
    if re.search(r"instrument|measurement|meter|analy[sz]|safety|digital|engineering|technology|process|automation|electrical|research|reliability|analytics", text):
        return "I&C-Related"
    return "Other Disciplines"


def load_directory(root=ROOT):
    manifest = read_json(root, "connect-data/contact-directory-manifest.json", required=True)
    paths = manifest.get("email_source_files")
    if not isinstance(paths, list) or not paths:
        raise ValueError("Manifest has no email sources; refusing to replace existing data")
    class_file = read_json(root, manifest["classification_file"], required=True)
    classes = {norm(r.get("email")): r.get("classification") for r in class_file.get("records", [])}
    instruments = set()
    for key in ("instrument_override_file", "gts_ic_override_file"):
        if manifest.get(key):
            instruments.update(norm(email) for email in read_json(root, manifest[key], required=True).get("emails", []))
    merged, source_rows = {}, 0
    for path in paths:
        if not re.fullmatch(r"connect-data/[a-zA-Z0-9._-]+\.json", str(path)):
            raise ValueError("Unexpected manifest source path")
        data = read_json(root, path, required=True)
        rows = data.get("records", data.get("contacts", data.get("professionals", data.get("leads", []))))
        for row in rows:
            email = norm(row.get("email"))
            company = row.get("company") or row.get("organization")
            if not row.get("name") or not company or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}", email):
                continue
            source_rows += 1
            if email in merged:
                continue  # First-source precedence matches connect.html.
            entry = {"email": email, "name": row["name"], "company": company,
                     "role": row.get("role") or "", "discipline": row.get("discipline") or "",
                     "source_url": row.get("source_url") or "", "source_year": row.get("source_year") or ""}
            entry["classification"] = ("Core I&C" if email in instruments else
                                       row.get("classification") or classes.get(email) or classify(row))
            if email in instruments:
                entry["discipline"] = "Instrumentation (user classified, Feb 2023)"
            merged[email] = entry
    if not merged:
        raise ValueError("No valid directory records; refusing to replace existing data")
    return merged, source_rows


def validate_discipline(value, sources, timestamp):
    """Keep a professional focus separate from any job or employer assertion."""
    if not isinstance(value, dict):
        raise ValueError("discipline_evidence must be an object")
    detail = {}
    for field, limit in (("label", 100), ("summary", 700), ("identity_match_basis", 700),
                         ("source_type", 40), ("source_url", 2048)):
        raw = value.get(field)
        if not isinstance(raw, str) or not 0 < len(raw.strip()) <= limit:
            raise ValueError("Invalid discipline field: " + field)
        detail[field] = raw.strip()
    if re.search(r"\b(?:unsure|unknown|unverified|unconfirmed|unspecified|uncertain|possibly|maybe|tbc|tbd)\b|\?",
                 detail["label"], re.I) or not any(c.isalpha() for c in detail["label"]):
        raise ValueError("Omit a discipline if the specialty is not supported")
    kind, url = detail["source_type"], detail["source_url"]
    if kind not in DISCIPLINE_SOURCES or url not in sources or not public_https(url) or re.search(r"[\s\\]", url):
        raise ValueError("Provide a recognised discipline source and its checked public URL")
    if kind.startswith("linkedin_about"):
        parsed = urlsplit(url)
        # LinkedIn can append a two-letter language code to the public
        # profile slug. Keep the exact URL that was checked in the report.
        if not (re.fullmatch(r"(?:(?:www|[a-z]{2})\.)?linkedin\.com", parsed.hostname or "")
                and re.fullmatch(r"/in/[^/]+(?:/[a-z]{2})?/?", parsed.path)):
            raise ValueError("LinkedIn About evidence requires a LinkedIn profile URL")
    detail["source_date"] = source_date(value.get("source_date"), timestamp)
    detail["checked_at"] = iso(timestamp)
    return detail


def evidence_and_state(root, directory):
    legacy = read_json(root, LEGACY_PATH, {"profiles": {}})
    evidence = read_json(root, EVIDENCE_PATH, {"schema_version": 2, "profiles": {}})
    state = read_json(root, STATE_PATH, {"schema_version": 1, "contacts": {}, "processed_batches": {}, "runs": []})
    for doc, key in ((legacy, "profiles"), (evidence, "profiles"), (state, "contacts"), (state, "processed_batches")):
        if not isinstance(doc.get(key), dict):
            raise ValueError("Invalid " + key + " dictionary")
    combined = {email: copy.deepcopy(value) for email, value in legacy["profiles"].items() if email in directory}
    for email, value in evidence["profiles"].items():
        if email not in directory:
            raise ValueError("Evidence email is not in the published directory")
        if not public_https(value.get("verified_role_source")) or not value.get("verified_role"):
            raise ValueError("Accepted evidence has no role or public source")
        combined[email] = copy.deepcopy(value)
    disciplines = evidence.get("disciplines", {})
    if not isinstance(disciplines, dict):
        raise ValueError("Invalid discipline dictionary")
    for email, value in disciplines.items():
        if email not in directory or not isinstance(value, dict):
            raise ValueError("Invalid discipline or unknown directory contact")
        validate_discipline(value, [value.get("source_url")], parse_timestamp(value.get("checked_at")))
    return evidence, state, combined


def validate_report(report, directory, now):
    if report.get("schema_version") != 1 or not re.fullmatch(r"[a-zA-Z0-9._-]{6,120}", str(report.get("run_id", ""))):
        raise ValueError("Report needs schema_version 1 and a unique safe run_id")
    researcher = report.get("researcher")
    if researcher not in {"scheduled_web_research", "interactive_web_research"}:
        raise ValueError("Unknown researcher")
    timestamp = parse_timestamp(report.get("researched_at"), "researched_at")
    if timestamp > now + dt.timedelta(minutes=5):
        raise ValueError("Report is dated in the future")
    records = report.get("records")
    if not isinstance(records, list) or not 1 <= len(records) <= 50:
        raise ValueError("Report must contain 1–50 actual research attempts")
    by_email = {norm(item.get("email")): item for item in records}
    clean, seen = [], set()
    for item in records:
        email = norm(item.get("email"))
        person = directory.get(email)
        if not person or email in seen:
            raise ValueError("Unknown or duplicate report email")
        seen.add(email)
        if name_tokens(item.get("name")) != name_tokens(person["name"]) or norm(item.get("company")) != norm(person["company"]):
            raise ValueError("Report identity does not match the queued contact")
        outcome = item.get("outcome")
        queries = item.get("queries_checked")
        if outcome not in OUTCOMES or not isinstance(queries, int) or isinstance(queries, bool) or queries < 0:
            raise ValueError("Attempt needs an explicit outcome and nonnegative queries_checked")
        sources = item.get("sources_checked", [])
        if not isinstance(sources, list) or any(not public_https(url) for url in sources):
            raise ValueError("sources_checked must contain public HTTPS URLs")
        # Source-driven discovery can identify several people from one page
        # without generating another search request for each person.
        source_driven = (outcome == "supported" and bool(sources) and
                         (item.get("evidence") or {}).get("verified_role_source") in sources)
        shared_email = norm(item.get("shared_research_with"))
        if shared_email:
            primary = by_email.get(shared_email)
            primary_person = directory.get(shared_email)
            if not primary or not primary_person or shared_email == email or primary.get("shared_research_with"):
                raise ValueError("Shared research needs a direct primary record in the same report; no chains")
            if person_key(person["name"], person["company"]) != person_key(primary_person["name"], primary_person["company"]):
                raise ValueError("Shared research belongs to a different person")
            primary_queries = primary.get("queries_checked")
            primary_sources = primary.get("sources_checked", [])
            primary_source_driven = (primary.get("outcome") == "supported" and bool(primary_sources) and
                                     (primary.get("evidence") or {}).get("verified_role_source") in primary_sources)
            if (not isinstance(primary_queries, int) or isinstance(primary_queries, bool) or primary_queries < 0 or
                    not (primary_queries > 0 or primary_source_driven)):
                raise ValueError("Shared research primary has no actual query or checked supporting source")
            if outcome != primary.get("outcome") or not set(sources).issubset(primary_sources):
                raise ValueError("Shared research must retain the primary outcome and actually checked sources")
        if queries == 0 and not source_driven and not shared_email:
            raise ValueError("Zero-query unresolved attempt needs shared_research_with; otherwise positive queries_checked is required")
        record = {"email": email, "name": person["name"], "company": person["company"],
                  "outcome": outcome, "queries_checked": queries, "sources_checked": list(dict.fromkeys(sources)),
                  "notes": str(item.get("notes") or "")[:1200]}
        if shared_email:
            record["shared_research_with"] = shared_email
        if "discipline_evidence" in item:
            if outcome not in {"supported", "no_match"}:
                raise ValueError("Discipline evidence requires an accessible source and a matched identity")
            record["discipline_evidence"] = validate_discipline(item["discipline_evidence"], sources, timestamp)
        if outcome == "supported":
            supplied = item.get("evidence") or {}
            for key in ("verified_role", "verified_discipline", "role_verification_status", "evidence_summary", "identity_match_basis"):
                if not isinstance(supplied.get(key), str) or not supplied[key].strip():
                    raise ValueError("Supported role requires " + key)
            if supplied.get("classification") not in CLASSES:
                raise ValueError("Supported role needs a recognised discipline classification")
            # A source may establish a job title without establishing its technical
            # specialty. Preserve that distinction and leave its classification open.
            source = supplied.get("verified_role_source")
            if not public_https(source) or source not in sources:
                raise ValueError("Role source must be a public URL actually checked in this attempt")
            if supplied.get("name") and name_tokens(supplied["name"]) != name_tokens(person["name"]):
                raise ValueError("Evidence belongs to a different person")
            ev = {key: supplied[key].strip() for key in ("verified_role", "verified_discipline", "classification", "role_verification_status", "evidence_summary", "identity_match_basis")}
            ev.update({"name": person["name"], "company": person["company"], "verified_role_source": source,
                       "verified_role_source_date": source_date(supplied.get("verified_role_source_date"), timestamp),
                       "checked_at": iso(timestamp), "person_key": person_key(person["name"], person["company"]),
                       "prior_classification": person["classification"],
                       "classification_changed": person["classification"] != ev["classification"],
                       "researcher": researcher, "research_run_id": report["run_id"]})
            if supplied.get("secondary_sources"):
                if not isinstance(supplied["secondary_sources"], list):
                    raise ValueError("secondary_sources must be a list")
                ev["secondary_sources"] = []
                for secondary in supplied["secondary_sources"]:
                    if not public_https(secondary.get("url")) or secondary["url"] not in sources:
                        raise ValueError("Secondary source was not checked")
                    ev["secondary_sources"].append({"url": secondary["url"], "source_date": source_date(secondary.get("source_date"), timestamp), "summary": str(secondary.get("summary") or "")[:1000]})
            record["evidence"] = ev
        elif item.get("evidence"):
            raise ValueError("Unresolved attempt cannot contain accepted role evidence")
        clean.append(record)
    return timestamp, clean


def apply_report(report, directory, evidence, state, now):
    timestamp, records = validate_report(report, directory, now)
    fingerprint = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    run_id = report["run_id"]
    previous = state["processed_batches"].get(run_id)
    if previous:
        if previous != fingerprint:
            raise ValueError("An imported run_id was changed; submit a new correction report")
        return False
    outcomes = {key: 0 for key in OUTCOMES}
    applied = 0
    for row in records:
        email = row["email"]
        prior = state["contacts"].get(email, {})
        if prior.get("attempted_at") and parse_timestamp(prior["attempted_at"]) > timestamp:
            continue  # Late arrival cannot roll back a newer finding.
        outcome = row["outcome"]
        state["contacts"][email] = {"attempted_at": iso(timestamp), "outcome": outcome,
                 "attempt_count": int(prior.get("attempt_count", 0)) + 1,
                 "next_check_at": iso(timestamp + dt.timedelta(days=RETRY_DAYS[outcome])),
                 "queries_checked": row["queries_checked"], "sources_checked": row["sources_checked"],
                 "notes": row["notes"], "research_run_id": run_id}
        if row.get("shared_research_with"):
            state["contacts"][email]["shared_research_with"] = row["shared_research_with"]
        if "discipline_evidence" in row:
            evidence.setdefault("disciplines", {})[email] = {
                **row["discipline_evidence"], "research_run_id": run_id, "researcher": report["researcher"]}
            evidence["updated_at"] = max(evidence.get("updated_at", ""), iso(timestamp))
        if outcome == "supported":
            accepted = row["evidence"]
            prior_evidence = evidence["profiles"].get(email, {})
            accepted["first_supported_at"] = prior_evidence.get("first_supported_at") or iso(timestamp)
            evidence["profiles"][email] = accepted
        # A failed refresh never deletes previously supported role evidence.
        outcomes[outcome] += 1
        applied += 1
    state["processed_batches"][run_id] = fingerprint
    summary = {"run_id": run_id, "researched_at": iso(timestamp), "researcher": report["researcher"],
               "attempted": len(records), "applied": applied,
               "queries_checked": sum(row["queries_checked"] for row in records),
               "unique_source_urls_checked": len({url for row in records for url in row["sources_checked"]}), **outcomes}
    state["runs"].append(summary)
    state["runs"] = sorted(state["runs"], key=lambda run: run["researched_at"])[-200:]
    state["last_run"] = state["runs"][-1]
    state["updated_at"] = state["last_run"]["researched_at"]
    if outcomes["supported"]:
        evidence["updated_at"] = max(evidence.get("updated_at", ""), iso(timestamp))
    return True


def priority(person):
    """Rank the employer; a contractor on an operator's project is still a contractor."""
    company = norm(person["company"])
    if re.search(r"emerson|honeywell|yokogawa|endress|pepperl|\babb\b|contractor|siemens|\bhima\b|vinson", company):
        return 3
    if re.search(r"universit|training|instep", company):
        return 4
    if re.search(r"mrcsb|ppmsb|malaysian refining|melaka refining|penapisan \(melaka\)", company):
        return 0
    if re.search(r"petronas|\bgts\b|\bprpc\b|\bpepsb\b|\bpc ina\b|prefchem", company):
        return 1
    if re.search(r"exxon|shell|\bbp\b|chevron|totalenergies|santos|aramco|qatar|adnoc|pttep|engen|misc", company):
        return 2
    return 4


# These terms order searches only. A directory label, department or successful
# keyword match never writes a professional role or changes classification.
SPECIALTIES = (
    (r"\b(?:metering|measurement|flow ?meters?|custody transfer|tank gauging)\b", "measurement / metering"),
    (r"\b(?:analy[sz]ers?|analy[sz]er systems|cems|pems|tdls|ftnir)\b", "analyser / analyzer"),
    (r"\b(?:process control|process automation|control systems?|control engineer|industrial automation|apc|dcs|plc|scada|paco|sis)\b", "process control / automation"),
    (r"\b(?:instruments?|instrumentation|i\s*&\s*c|control valves?)\b", "instrumentation and control"),
)
SOURCE_TYPES = ("employer biographies and project news", "public LinkedIn About / Perihal, profiles and posts",
                "conference agendas and speaker biographies", "technical papers and presentations",
                "professional association programmes")


def specialty_terms(person):
    # "Mechanical maintenance; not I&C" and training/recruitment contacts
    # must not outrank genuine technical specialists by keyword alone.
    if person["classification"] == "Other Disciplines":
        return []
    role = person.get("role", "")
    if re.fullmatch(r"[A-Z&]+/PLC", role):
        role = ""  # Historical department codes such as LEO/PLC are not controls roles.
    text = norm(role + "; " + person.get("discipline", ""))
    if re.search(r"recruitment|training coordination|programme coordination", text):
        return []
    text = " ".join(part for part in text.split(";")
                    if not re.search(r"\b(?:not|unconfirmed|unverified)\b", part))
    return [term for pattern, term in SPECIALTIES if re.search(pattern, text)]


def search_rank(person):
    employer = priority(person)
    specialties = specialty_terms(person)
    core = person["classification"] == "Core I&C"
    # Within the operator pool, move strong specialty leads above generic
    # unresolved contacts. Keep suppliers and other groups behind operators.
    focus = (0 if core or specialties else 1 if person["classification"] == "I&C-Related"
             else 2 if person["classification"] == "Needs role verification" else 3)
    return (max(2, employer), focus, employer, not core,
            not any(term != "instrumentation and control" for term in specialties))


def name_variants(name):
    """Produce search spellings only, preserving the directory identity exactly."""
    words = re.findall(r"[^\W_]+", name, flags=re.UNICODE)
    titles = {"ir", "ts", "dr", "prof", "professor", "dato", "datuk", "ceng"}
    plain = [word for word in words if word.lower() not in titles]
    short = [word for word in plain if word.lower() not in {"bin", "binti", "bt", "b", "hj", "haji"}]
    forms = {"b": "Bin", "bin": "B", "bt": "Binti", "binti": "Bt", "hj": "Haji", "haji": "Hj"}
    variants = [" ".join(plain), " ".join(short), " ".join(forms.get(w.lower(), w) for w in plain)]
    for expansion in ("Mohd", "Muhammad", "M"):
        spelling = [expansion if w.lower() in {"m", "mohd", "mohammad", "mohamad", "muhammad"}
                    else "Abdul" if w.lower() == "abd" else w for w in short]
        variants.append(" ".join(spelling))
    if len(short) > 2 and len(short[0]) > 1:
        variants.append(" ".join([short[0][0] + ".", *short[1:]]))
    return list(dict.fromkeys(x for x in variants if x))


def employer_terms(person):
    company = person["company"]
    context = norm(company + " " + person.get("role", ""))
    terms = [company]
    if priority(person) == 0 or priority(person) == 1:
        if re.search(r"mrcsb|malaysian refining", context):
            terms.extend(["MRCSB", "Malaysian Refining Company", "Sungai Udang"])
        if re.search(r"ppmsb|penapisan \(melaka\)", context):
            terms.extend(["PPMSB", "PETRONAS Penapisan Melaka", "Melaka refinery"])
        if re.search(r"\bgts\b|group technical solutions", context):
            terms.extend(["GTS", "Group Technical Solutions"])
        if re.search(r"petronas|mrcsb|ppmsb|malaysian refining|\bgts\b", context):
            terms.append("PETRONAS")
    return list(dict.fromkeys(terms))


def alias_key(person):
    # The directory contains both corporate domains. Exact mailbox, employer
    # family AND name are required even to suggest a link. No aliases generated.
    mailbox, _, domain = person["email"].rpartition("@")
    key = person_key(person["name"], person["company"])
    if domain in {"petronas.com", "petronas.com.my"} and key.endswith("|petronas"):
        return (key, mailbox)
    return ("", person["email"])


def candidate_aliases(person, aliases):
    for other in aliases[alias_key(person)]:
        if other["email"] == person["email"]:
            continue
        # Never suggest that the same name at two different sites is one
        # person. A generic PETRONAS label must share the department as well.
        org, other_org = norm(person["company"]), norm(other["company"])
        role, other_role = norm(person.get("role")), norm(other.get("role"))
        if org != other_org and not ("petronas" in {org, other_org} and role and role == other_role):
            continue
        if role and other_role and role != other_role:
            continue
        yield other


def queue_entry(person, aliases, selected, state, evidence):
    email = person["email"]
    previous = state["contacts"].get(email, {})
    profile = evidence.get(email, {})
    leads = [person.get("source_url"), profile.get("verified_role_source")]
    sources = list(SOURCE_TYPES)
    row = {"email": email, "name": person["name"], "company": person["company"],
           "classification": person["classification"], "existing_role": person.get("role", ""),
           "existing_discipline": person.get("discipline", ""),
           "search_name": " ".join(name_tokens(person["name"])), "name_variants": name_variants(person["name"]),
           "employer_terms": employer_terms(person), "specialty_terms": specialty_terms(person),
           "previous_outcome": previous.get("outcome"), "previous_attempted_at": previous.get("attempted_at")}
    candidates = []
    for other in candidate_aliases(person, aliases):
        other_email = other["email"]
        prior = state["contacts"].get(other_email, {})
        ref = evidence.get(other_email, {}).get("verified_role_source")
        candidate = {"email": other_email, "in_batch": other_email in selected}
        if public_https(ref):
            candidate["role_source"] = ref
            leads.append(ref)
        if prior:
            candidate["previous_outcome"] = prior["outcome"]
            candidate["previous_sources"] = prior.get("sources_checked", [])
        candidates.append(candidate)
    if candidates:
        row["alias_candidates"] = candidates
    if previous or profile:
        outcome = previous.get("outcome", "supported")
        routes = {
            "source_unavailable": (2, "Seek an accessible independent source. Do not repeat a blocked request."),
            "ambiguous": (0, "Disambiguate with the full name, site, employer and dated project evidence."),
            "no_match": (3, "Use a different name variant, employer name, source type and search engine."),
            "supported": (0, "Check for a newer dated role. Preserve accepted evidence on an unsuccessful refresh."),
        }
        start, approach = routes[outcome]
        start = (start + max(previous.get("attempt_count", 1) - 1, 0)) % len(sources)
        sources = sources[start:] + sources[:start]
        checked = previous.get("sources_checked", [])
        row["retry"] = {"previous_sources": checked, "previous_notes": previous.get("notes", ""),
                        "approach": approach, "prior_attempts": previous.get("attempt_count", 1)}
        if outcome == "source_unavailable":
            leads = [url for url in leads if url not in checked]
    row["source_types"] = sources
    row["source_leads"] = list(dict.fromkeys(url for url in leads if public_https(url)))
    return row


def research_queue(directory, state, evidence, now, limit=BATCH_SIZE):
    limit = max(0, min(limit, BATCH_SIZE))
    fresh, retries, ineligible = [], [], []
    aliases = {}
    for email, person in directory.items():
        aliases.setdefault(alias_key(person), []).append(person)
        if len([word for word in name_tokens(person["name"]) if len(word) > 1]) < 2:
            ineligible.append(email)
            continue
        attempt = state["contacts"].get(email, {})
        if attempt:
            due = parse_timestamp(attempt["next_check_at"])
            if due <= now:
                retries.append((due, person))
        elif email in evidence:
            checked = evidence[email].get("checked_at")
            due = checked_timestamp(checked) + dt.timedelta(days=90) if checked else dt.datetime(1970, 1, 1, tzinfo=UTC)
            if due <= now:
                retries.append((due, person))
        else:
            fresh.append(person)
    # Queue neighbouring rows for compatible aliases of equal priority.
    # Keep every email as its own attempt and never consume a future retry.
    fresh.sort(key=lambda p: (search_rank(p), alias_key(p), p["email"]))
    retries.sort(key=lambda item: (item[0], search_rank(item[1]), alias_key(item[1]), item[1]["email"]))
    reserve = min(len(retries), max(1, limit // 4)) if limit > 1 else 0
    selected = fresh[:limit - reserve]
    selected += [p for _, p in retries[:limit - len(selected)]]
    emails = {p["email"] for p in selected}
    return [queue_entry(p, aliases, emails, state, evidence) for p in selected], ineligible


def build_outputs(root=ROOT, now=None, import_paths=None, persist=True):
    now = now or now_utc()
    directory, source_rows = load_directory(root)
    evidence, state, combined = evidence_and_state(root, directory)
    # A one-file CLI import still needs the original reports for historical
    # metrics. Identical run IDs are idempotent, conflicting records are not.
    imports = sorted((root / "connect-data/research-batches").glob("*.json"))
    imports.extend(import_paths or [])
    by_id = {}
    for path in imports:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        run_id = report.get("run_id")
        if run_id in by_id and by_id[run_id] != report:
            raise ValueError("An imported run_id was changed; submit a new correction report")
        by_id[run_id] = report
    reports = sorted(by_id.values(), key=lambda value: parse_timestamp(value.get("researched_at")))
    for report in reports:
        apply_report(report, directory, evidence, state, now)
    combined.update(evidence["profiles"])
    disciplines = evidence.get("disciplines", {})
    old = read_json(root, ENRICHMENT_PATH, {"profiles": {}})
    enriched = {email: copy.deepcopy(old.get("profiles", {}).get(email, {})) for email in directory}
    for email, person in directory.items():
        entry = enriched[email]
        entry.setdefault("name", person["name"])
        entry.setdefault("company", person["company"])
        entry.setdefault("historical_organisation", person["company"])
        if person["role"]:
            entry.setdefault("historical_department", person["role"])
            entry.setdefault("historical_department_source", "existing_collected_directory")
        entry.setdefault("verification_status", "historical_unverified")
        if email in combined:
            entry.update(copy.deepcopy(combined[email]))
        if email in disciplines:
            entry["discipline_evidence"] = copy.deepcopy(disciplines[email])
        if email in state["contacts"]:
            attempted = state["contacts"][email]
            entry["last_professional_researched_at"] = attempted["attempted_at"]
            entry["professional_research_outcome"] = attempted["outcome"]
            entry["next_professional_check_at"] = attempted["next_check_at"]
    attempted = {email: value for email, value in state["contacts"].items() if email in directory}
    counts = {outcome: sum(value.get("outcome") == outcome for value in attempted.values()) for outcome in sorted(OUTCOMES)}
    resolved = sum(directory[email]["classification"] == "Needs role verification" and
                   ev.get("classification", "Needs role verification") != "Needs role verification"
                   for email, ev in combined.items())
    reclassified = sum(directory[email]["classification"] != ev.get("classification", directory[email]["classification"]) for email, ev in combined.items())
    people = {person_key(directory[email]["name"], directory[email]["company"]) for email in combined}
    queue, ineligible = research_queue(directory, state, combined, now)
    last_run = state.get("last_run", {})
    previous = read_json(root, PROGRESS_PATH, {})
    metadata_attempts = sum(bool(entry.get("last_researched_at")) for entry in enriched.values())
    progress = {**previous, "schema_version": 2, "updated_at": iso(now), "total_records": len(directory),
                "source_rows_read": source_rows,
                "historical_org_and_department": sum(bool(e.get("historical_department")) and bool(e.get("historical_organisation")) for e in enriched.values()),
                "public_scholarly_matches": sum(bool(e.get("scholarly_profile_url")) for e in enriched.values()),
                "existing_linkedin_links": sum(bool(e.get("linkedin_url")) for e in enriched.values()),
                "indexed_linkedin_candidates": sum(bool(e.get("linkedin_candidate_url")) for e in enriched.values()),
                "externally_sourced_role_records": len(combined), "professional_evidence_records": len(combined),
                "professional_evidence_people": len(people), "reclassified_records": reclassified,
                "discipline_evidence_records": len(disciplines),
                "discipline_only_records": len(disciplines.keys() - combined.keys()),
                "previously_needs_role_verification_resolved": resolved,
                "research_unique_attempted": len(attempted), "research_remaining": len(directory) - len(attempted),
                "research_eligible_records": len(directory) - len(ineligible), "research_name_review_required": len(ineligible),
                "research_status_counts": counts, "last_professional_research_at": last_run.get("researched_at"),
                "professional_research_batch_size": BATCH_SIZE, "professional_research_schedule": "Hourly public-source research",
                "professional_research_this_run": {key: last_run.get(key, 0) for key in ("attempted", "supported", "no_match", "ambiguous", "source_unavailable", "queries_checked", "unique_source_urls_checked")},
                "research_attempted_this_run": last_run.get("attempted", 0), "legacy_metadata_unique_attempted": metadata_attempts,
                "legacy_metadata_last_batch": previous.get("legacy_metadata_last_batch", previous.get("research_attempted_this_run", 0)),
                "legacy_metadata_updated_at": previous.get("legacy_metadata_updated_at", previous.get("updated_at")),
                "priority_order": "Operator I&C and measurement first, led by MRCSB/PPMSB and PETRONAS, then other operators, vendors and remaining contacts",
                "research_source": "Public LinkedIn evidence, employer pages, conference biographies, technical publications and professional associations",
                "verification_note": "Professional sources support documented roles or disciplines; current employment is not presumed.",
                "updated_by": "validated_professional_research_pipeline"}
    if __package__:
        from .connect_research_metrics import enrich_progress
    else:
        from connect_research_metrics import enrich_progress
    enrich_progress(progress, directory, state, combined, reports, now, person_key=person_key,
                    ineligible=ineligible, legacy=read_json(root, LEGACY_PATH, {"profiles": {}})["profiles"])
    evidence.update({"schema_version": 2, "total_people": len({person_key(directory[e]["name"], directory[e]["company"]) for e in evidence["profiles"]}),
                     "total_records": len(evidence["profiles"])})
    queue_doc = {"schema_version": 1, "generated_at": iso(now), "batch_size": BATCH_SIZE, "records": queue,
                 "name_review_required_count": len(ineligible), "selection": "Operator I&C first, with room for due retries. Verify every identity, alias and role independently. Hints are not evidence."}
    # Reconciliation alone is not new research. Keep publication timestamps (and
    # multi-megabyte output files) unchanged when their actual contents are equal.
    if {k: v for k, v in progress.items() if k != "updated_at"} == {k: v for k, v in previous.items() if k != "updated_at"}:
        progress["updated_at"] = previous.get("updated_at", iso(now))
    prior_queue = read_json(root, QUEUE_PATH, {})
    if {k: v for k, v in queue_doc.items() if k != "generated_at"} == {k: v for k, v in prior_queue.items() if k != "generated_at"}:
        queue_doc["generated_at"] = prior_queue.get("generated_at", iso(now))
    enrichment_updated = (old.get("updated_at", iso(now))
                          if old.get("schema_version") == 2 and old.get("profiles") == enriched else iso(now))
    outputs = {EVIDENCE_PATH: evidence, STATE_PATH: state, QUEUE_PATH: queue_doc,
               ENRICHMENT_PATH: {"schema_version": 2, "updated_at": enrichment_updated, "profiles": enriched}, PROGRESS_PATH: progress}
    if persist:
        for path, value in outputs.items():
            write_json(root, path, value)
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["queue", "import", "rebuild", "validate"], nargs="?", default="rebuild")
    parser.add_argument("--limit", type=int, default=BATCH_SIZE)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        if args.command == "queue":
            directory, _ = load_directory(args.root)
            _, state, evidence = evidence_and_state(args.root, directory)
            rows, ineligible = research_queue(directory, state, evidence, now_utc(), args.limit)
            print(json.dumps({"records": rows, "name_review_required_count": len(ineligible)}, ensure_ascii=False, indent=2))
            return
        if args.command == "import" and not args.input:
            parser.error("import requires --input")
        outputs = build_outputs(args.root, import_paths=[args.input] if args.input else None, persist=args.command != "validate")
        p = outputs[PROGRESS_PATH]
        print(json.dumps({"total": p["total_records"], "professional_attempts": p["research_unique_attempted"],
                          "evidence_people": p["professional_evidence_people"], "evidence_records": p["professional_evidence_records"],
                          "this_run": p["professional_research_this_run"], "validated": True}))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print("Professional research publication rejected: " + str(exc), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
