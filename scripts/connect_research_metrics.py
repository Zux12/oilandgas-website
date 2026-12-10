"""Derive Connect dashboard figures from accepted research batches and existing roles."""
import datetime as dt
import math

MYT = dt.timezone(dt.timedelta(hours=8))
UTC = dt.timezone.utc
HOUR = dt.timedelta(hours=1)
SCHEDULED = "scheduled_web_research"


def _time(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _pct(part, total):
    return round(part * 100 / total, 2) if total else None


def _slot(stamp):
    # Scheduled jobs can begin a few minutes before the hour.
    return (stamp + HOUR / 2).replace(minute=0, second=0, microsecond=0)


def enrich_progress(progress, directory, state, combined, reports, now, *, person_key, ineligible, legacy):
    """Use the same email identity and person counting rules as the directory.

    The hourly rate is based on unique first checks per elapsed scheduled slot.
    A retry, manual pilot or second batch in the same hour cannot inflate time.
    """
    last = progress.get("last_professional_research_at")
    as_of = _time(last) if last else now
    day = as_of.astimezone(MYT).date()
    current = set(directory)
    attempted = current.intersection(state.get("contacts", {}))
    unattempted = current - attempted
    name_review = unattempted.intersection(ineligible)
    previously_sourced = (unattempted - name_review).intersection(combined)
    pending = len(unattempted - name_review - previously_sourced)

    def identity(email, specialty):
        p = directory[email]
        return person_key(p["name"], p["company"]), specialty

    existing_roles = {identity(email, role.get("classification"))
                      for email, role in legacy.items() if email in current}
    seen_email = set(legacy)
    discovered_today = set()
    checked_today = set()
    scheduled_attempts = scheduled_supported = 0
    scheduled_slots = {}
    imported = set()
    for report in sorted(reports, key=lambda item: _time(item["researched_at"])):
        rid = report["run_id"]
        if rid in imported or rid not in state["processed_batches"]:
            continue
        imported.add(rid)
        stamp = _time(report["researched_at"])
        same_day = stamp.astimezone(MYT).date() == day
        auto = report["researcher"] == SCHEDULED
        slot = _slot(stamp)
        if auto:
            scheduled_slots.setdefault(slot, 0)
        for item in report["records"]:
            email = item["email"].strip().lower()
            if email not in current:
                continue
            if same_day:
                checked_today.add(email)
            supported = item["outcome"] == "supported"
            if auto:
                scheduled_attempts += 1
                scheduled_supported += int(supported)
                if email not in seen_email and email not in ineligible:
                    scheduled_slots[slot] += 1
            seen_email.add(email)
            if supported:
                key = identity(email, item["evidence"]["classification"].strip())
                if same_day and key not in existing_roles:
                    discovered_today.add(key)
                existing_roles.add(key)

    # Include skipped hours between the first and last run. Anchor to the latest
    # research result, never advance the forecast on a no-op rebuild.
    hours = 0
    fresh = 0
    if scheduled_slots:
        end = max(scheduled_slots)
        start = max(min(scheduled_slots), end - 23 * HOUR)
        hours = int((end - start) / HOUR) + 1
        fresh = sum(n for stamp, n in scheduled_slots.items() if start <= stamp <= end)
    per_day = fresh * 24 / hours if hours else 0
    # With fewer than three hourly slots there is too little timing history.
    days = 0 if pending == 0 else None
    finish = day if not pending else None
    if pending and hours >= 3 and per_day > 0:
        duration = pending / per_day
        days = math.ceil(duration)
        finish = (as_of.astimezone(MYT) + dt.timedelta(days=duration)).date()

    counts = progress["research_status_counts"]
    progress["research_dashboard"] = {
        "as_of": last, "myt_date": day.isoformat() if last else None,
        "checked_today": len(checked_today),
        "core_today": sum(c == "Core I&C" for _, c in discovered_today),
        "related_today": sum(c == "I&C-Related" for _, c in discovered_today),
        "first_pass_pct": _pct(len(attempted), len(directory)),
        "overall_match_pct": _pct(counts["supported"], len(attempted)),
        "scheduled_match_pct": _pct(scheduled_supported, scheduled_attempts),
        "scheduled_attempts": scheduled_attempts, "scheduled_supported": scheduled_supported,
        "unresolved": sum(counts[key] for key in ("ambiguous", "source_unavailable", "no_match")),
        "eligible_remaining": pending, "name_review_remaining": len(name_review),
        "legacy_covered": len(previously_sourced),
        "observation_hours": hours, "observed_first_checks": fresh,
        "observed_records_per_day": round(per_day, 1) if hours else None,
        "estimated_days": days,
        "estimated_finish_myt": finish.isoformat() if finish else None,
    }
