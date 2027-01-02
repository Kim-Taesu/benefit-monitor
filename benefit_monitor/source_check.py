"""Compare a published briefing's per-source status with sources/<id>.json expectations.

Run by the Source health workflow after each daily collection. A source expected to work
that failed, a missing or stale report, or a failed district list exits 1 so CI turns red.
Known failures pass but stay listed; a known failure that recovers is a warning.
Only identifiers and error categories are printed, never raw errors or URLs.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .collection_policy import timeout_incidents
from .source_registry import ROOT, load
from .operations import TIMEOUT_STAGES

OK = ("checked", "cached")


def evaluate(definitions, briefing, now, started_at=None, max_age_hours=30, *,
             run_id=None, finished_at=None, timeout_groups=None):
    errors, warnings, rows = [], [], []
    if run_id and briefing.get("run_id") != run_id:
        return ["report_mismatch: published report belongs to a different run"], [], []
    if briefing.get("status") == "collection_failed":
        return ["collection: published status collection_failed"], [], []
    stamp = briefing.get("source_report_at")
    try:
        observed = datetime.fromisoformat(stamp)
        if observed.tzinfo is None:
            raise ValueError
    except (TypeError, ValueError):
        return ["report_mismatch: source_report_at missing or invalid"], [], []
    if started_at and observed < started_at:
        return ["report_mismatch: published report predates this collection run"], [], []
    # GitHub job timestamps have second precision.
    if finished_at and observed >= finished_at + timedelta(seconds=1):
        return ["report_mismatch: published report postdates this collection step"], [], []
    if observed > now:
        return ["report_mismatch: published report is in the future"], [], []
    if now - observed > timedelta(hours=max_age_hours):
        return [f"report_mismatch: published report is older than {max_age_hours}h"], [], []
    coverage = briefing.get("coverage") or {}
    reported = {row["source"]: row for row in coverage.get("sources", [])}
    health = briefing.get("source_health") or {}
    if not reported:
        return ["collection: published report without source coverage"], [], []
    active = [d for d in definitions if d["status"] == "active"]
    robots_groups = {}
    for d in active:
        expect = d["monitoring"]["expect"]
        row = reported.get(d["id"])
        status = row["status"] if row else "not_reported"
        record = health.get(d["id"], {})
        detail = record.get("error_category", "")
        if detail == "timeout" and record.get("timeout_stage") in TIMEOUT_STAGES:
            stage = record["timeout_stage"]
            detail += "/" + stage
            if status == "failed" and stage in ("robots", "robots_cached"):
                route = d.get("collect", {}).get("html_url")
                if route:
                    robots_groups.setdefault(urlsplit(route).netloc, []).append((d["id"], stage))
        if d["id"] == "groceries" and expect == "working":
            bundle = briefing.get("groceries") or {}
            missing = [key for key in ("produce", "meat") if not (bundle.get(key) or {}).get("items")]
            if missing:
                detail = " ".join(filter(None, [detail, "missing=" + ",".join(missing)]))
                if status in OK:
                    status = "incomplete"
            missing_cuts = (bundle.get("meat") or {}).get("missing")
            if missing_cuts:
                warnings.append(f"groceries: meat missing cuts={len(missing_cuts)}")
        failures = record.get("consecutive_failures")
        rows.append(dict(source=d["id"], expect=expect, status=status, category=detail, consecutive_failures=failures))
        ok = status in OK
        if expect == "working" and not ok:
            streak = f", {failures} in a row" if failures else ""
            errors.append(f"{d['id']}: expected working, got {status}" + (f" ({detail}{streak})" if detail else ""))
        elif expect == "known_failing" and ok:
            warnings.append(f"{d['id']}: known failure recovered; set monitoring.expect to working")
        elif expect == "manual" and status != "not_connected":
            warnings.append(f"{d['id']}: manual source reported {status}; review monitoring.expect")
    for name, size in timeout_incidents(rows, timeout_groups or {}):
        warnings.append(f"{name} · {size}개 출처 동시 시간 초과 · 수집 로그 collection_http의 dns, tcp, proxy_tunnel, tls, headers, body 단계와 실행 지역 확인")
    for group in robots_groups.values():
        if any(stage == "robots_cached" for _, stage in group) and sum(stage == "robots" for _, stage in group) == 1:
            warnings.append(f"공유 robots 시간 초과 1건 · 영향 {len(group)}곳 · " + ", ".join(k for k, _ in group))
    unknown = sorted(set(reported) - {d["id"] for d in active})
    if unknown:
        warnings.append(f"sources without an active definition: {', '.join(unknown)}")
    seoul = next((d for d in active if d["id"] == "seoul"), None)
    districts = coverage.get("districts", [])
    bad = [row["name"] for row in districts if row.get("status") not in OK]
    if seoul and seoul["monitoring"]["expect"] == "working" and bad:
        errors.append(f"seoul districts not collected: {', '.join(bad)}")
    return errors, warnings, rows


def summary(errors, warnings, rows, districts):
    lines = ["## Source health", "", f"결과: **{'실패' if errors else '정상'}** · 출처 {len(rows)}개 · 구 목록 {districts}개", "",
             "| 출처 | 기대 | 이번 상태 | 오류 분류 | 연속 실패 |", "|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['source']} | {row['expect']} | {row['status']} | {row['category'] or '-'} | {row['consecutive_failures'] if row['consecutive_failures'] is not None else '-'} |")
    for title, items in (("실패", errors), ("경고", warnings)):
        if items:
            lines += ["", f"### {title}"] + [f"- {item}" for item in items]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--briefing", type=Path, required=True)
    parser.add_argument("--started-at", help="ISO time the collection run started; older reports fail")
    parser.add_argument("--run-id")
    parser.add_argument("--finished-at")
    parser.add_argument("--max-age-hours", type=int, default=30)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    settings, definitions = load(args.root)
    briefing = json.loads(args.briefing.read_text(encoding="utf-8"))
    now = datetime.now().astimezone()
    started = datetime.fromisoformat(args.started_at.replace("Z", "+00:00")) if args.started_at else None
    finished = datetime.fromisoformat(args.finished_at) if args.finished_at else None
    errors, warnings, rows = evaluate(definitions, briefing, now, started, args.max_age_hours,
                                      run_id=args.run_id, finished_at=finished,
                                      timeout_groups=settings.get("collection_network", {}).get("timeout_groups"))
    if not rows and errors:
        text = "## Source health\n\n출처 판정 보류 · " + errors[0] + "\n"
    else:
        text = summary(errors, warnings, rows, len((briefing.get("coverage") or {}).get("districts", [])))
    if args.run_id and rows:
        text += f"\n수집 실행 {args.run_id} · 공개본 수집 시각 {briefing.get('source_report_at') or '미확인'}\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(text)
    for item in warnings:
        print(f"::warning::{item}")
    for item in errors:
        print(f"::error::{item}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
