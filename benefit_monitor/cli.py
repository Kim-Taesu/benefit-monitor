import argparse
from pathlib import Path
from datetime import datetime
from dataclasses import replace
from zoneinfo import ZoneInfo
from .store import load, save, lock
from .validation import validate
from .diff import classify
from .collectors.rss import collect
from .collectors.html import collect as collect_html
from .collectors.districts import collect as collect_districts
from .collectors.public import collect as collect_public
from . import cost_policy, collection_network as network
from urllib.parse import urlsplit
from . import festivals
from . import groceries
from . import operations
from . import collection_snapshot
from .models import Benefit
from . import observability as obs
from .briefing import build as build_briefing, write as write_briefing

def listing_rows(source, now, robots, request):
    with network.collecting(request):
        if source.get("collector"):
            return collect_public(source, now)
        if source.get("feed_url"):
            return collect(source)
        return collect_html(source, robots)


@obs.entry
def run(root, imports=None, online=False, now=None, ai_review=False, ai_execute=False, ai_max_candidates=2, snapshot=None, ai_max_verify=0, ai_investigate=False, ai_discover=False):
    if ai_review and (type(ai_max_candidates) is not int or not 1<=ai_max_candidates<=40):raise ValueError("AI candidate limit 1..40")
    if ai_execute and not ai_review:raise ValueError("AI spend requires explicit review stage")
    if ai_review and not online:raise ValueError("AI body review requires explicit online collection")
    root = Path(root)
    now = now or datetime.now(ZoneInfo("Asia/Seoul"))
    if now.tzinfo is None:
        raise ValueError("Timezone required")
    now = now.astimezone(ZoneInfo("Asia/Seoul"))
    config = load(root/"sources.yaml", None)
    cost_policy.require_free(config)
    cost_policy.reset(config.get("max_http_requests", 60))
    # One shared counter, including the published-item reread. Only today's reused collection
    # qualifies for the additional AI requests. A fresh listing run keeps its configured limit.
    if ai_review and collection_snapshot.current_snapshot(snapshot, now) is not None:
        cost_policy.budget.limit = cost_policy.AI_SNAPSHOT_HTTP_LIMIT
    sources = {s["id"]: s for s in config["sources"]}
    if len(sources) != len(config["sources"]):
        raise ValueError("Duplicate source")
    with lock(root/"cache/.lock"):
        cached_items = load(root/"cache/verified_items.json", [])
        if any(d.get("source") not in sources for d in cached_items) and (root/"sources/_config.json").exists():
            from . import source_registry
            _, definitions = source_registry.load(root)
            inactive = {d["id"] for d in definitions if d["status"] != "active"}
            cached_items = [d for d in cached_items if d.get("source") not in inactive]
        old = {i.id: i for i in (validate(d, sources, now) for d in cached_items)}
        current = dict(old)
        explicit = load(imports, []) if imports else []
        incoming = []
        handoffs, failures = [], []
        district_coverage = []
        district_extra_pages = []
        html_extra_pages = []
        html_robots = {}  # robots text of page-1 HTML listings read this run (collect_more reuses it)
        successful_sources = []
        eshare_request = None
        subscription_time = None
        deferred = []
        waiting_hosts = set()

        def collect_listing(s, request):
            """Return True when handled (including a queued retry), False for a manual handoff."""
            host = urlsplit(s.get("html_url") or "").netloc
            try:
                incoming.extend(listing_rows(s, now, html_robots, request))
                successful_sources.append(s["id"])
                return True
            except network.Deferred:
                if host:
                    waiting_hosts.add(host)
                deferred.append((s, request))
                return True
            except Exception as e:
                info = operations.error_info(e)
                if isinstance(getattr(e, "reason", None), ConnectionResetError):
                    info["connection_reset"] = True
                failures.append(dict(source=s["id"], reason=type(e).__name__, **info))
                return False

        # AI auto-published records are rechecked every day, even when the AI run fails. The AI run reuses the
        # collection snapshot, so there the recheck goes first, before the AI stages take the shared HTTP
        # budget (2026-11-22: rechecked last, they ran out of budget and expired after 30 hours). The
        # collection run needs its whole budget (going first cut the last 5 meat cuts), so it rechecks last.
        def recheck_auto():
            from . import auto_release
            approved, takedowns = auto_release.load(root)
            if not approved:
                return []
            from .official_reader import OfficialReader
            errors = operations.check_auto(approved, takedowns, sources, now, OfficialReader(root, now))
            auto_release.save_approved(root, approved)
            return errors
        auto_failures = recheck_auto() if online and snapshot is not None else []
        with obs.span('collection','source_collection') as observation:
            if snapshot is not None:
                # Today's free collection (collection_snapshot): no listing request is repeated.
                incoming, district_coverage, successful_sources, failures, handoffs = collection_snapshot.unpack(root, snapshot)
            else:
                try:
                    if config.get("seoul_district_coverage"):
                        if online:
                            district_items, district_coverage = collect_districts(root, sources["seoul"], now)
                            incoming.extend(district_items)
                        else:
                            cached = load(root/"cache/district_candidates.json", {})
                            district_coverage = [{k:v for k,v in c.items() if k != "items"} | {"mode":"cached"} for c in cached.values()]
                        for d in district_coverage:
                            if d["status"] != "checked":
                                failures.append(dict(source="seoul", district=d["district"], reason=d.get("error_type"), category=d.get("category", "other")))

                    for s in sources.values():
                        if online and s.get("district_feed"):
                            record = next((d for d in district_coverage if d["district"] == s["district_feed"]), {})
                            if record.get("status") == "checked":
                                successful_sources.append(s["id"])
                                continue
                            failures.append(dict(source=s["id"], reason="DistrictFeedUnavailable", detail="Official district feed unavailable"))
                        if online and s.get("collector") == "grocery_prices":
                            # Separate display channel like festivals: official averages only, no review or AI.
                            events, bundle = [], None
                            try:
                                bundle = groceries.collect(s, now, diagnostics=events)
                                save(root/"cache/groceries.json", bundle)
                            except Exception as e:
                                issue = groceries.collection_issue(s, None, events) if events and bundle is None else None
                                failures.append(issue or dict(source=s["id"], reason=type(e).__name__, **operations.error_info(e)))
                            else:
                                issue = groceries.collection_issue(s, bundle, events)
                                if issue:
                                    failures.append(dict(issue, partial_bundle=True))
                                else:
                                    successful_sources.append(s["id"])
                            continue
                        if online and s.get("collector") == "health_notices":
                            # Collected by its own daily workflow (health-notices.yml) and restored before
                            # this run; here only health-looking titles become ordinary review candidates.
                            from . import health_notices
                            bundle = load(root/health_notices.FILE, None)
                            if health_notices.sanitize(bundle, now) is not None:
                                incoming.extend(health_notices.candidates(bundle, now))
                                successful_sources.append(s["id"])
                            else:
                                failures.append(dict(source=s["id"], reason="HealthNoticesUnavailable", detail="No fresh health notice bundle"))
                            continue
                        if online and s.get("collector") == "subscriptions":
                            # Collected by its own daily workflow (subscriptions.yml) and restored before this
                            # run; a display-only section of the benefits tab, never review candidates or AI.
                            from . import subscriptions
                            bundle = subscriptions.sanitize(load(root/subscriptions.FILE, None), now)
                            if bundle is None:
                                failures.append(dict(source=s["id"], reason="SubscriptionsUnavailable", detail="No fresh 청약 schedule bundle"))
                            elif datetime.fromisoformat(bundle["fetched_at"]).astimezone(now.tzinfo).date() != now.date():
                                failures.append(dict(source=s["id"], reason="SubscriptionsPreviousDay", detail="이전 날짜 청약 자료 사용"))
                            else:
                                subscription_time = datetime.fromisoformat(bundle["fetched_at"])
                                successful_sources.append(s["id"])
                            continue
                        if online and s.get("collector") == "kfes_festivals":
                            # Separate display channel: never review candidates, AI research or topic cards.
                            try:
                                save(root/"cache/festivals.json", festivals.collect(s, now))
                                successful_sources.append(s["id"])
                            except Exception as e:
                                failures.append(dict(source=s["id"], reason=type(e).__name__, **operations.error_info(e)))
                            continue
                        if online and (s.get("feed_url") or s.get("html_url") or s.get("collector")):
                            request = network.Source.from_config(s, config.get("collection_network", {}))
                            if s.get("collector") == "eshare":
                                eshare_request = request
                            if urlsplit(s.get("html_url") or "").netloc in waiting_hosts:
                                deferred.append((s, request))
                                continue
                            if collect_listing(s, request):
                                continue
                        handoffs.append(dict(source=s["id"], routes=s["routes"], reason="official_detail_review_required"))
                    # Resume failed first requests before optional page 2. Shared robots readers
                    # follow their owner and reuse its result. No successful listing is replayed.
                    for s, request in deferred:
                        if not collect_listing(s, request):
                            handoffs.append(dict(source=s["id"], routes=s["routes"], reason="official_detail_review_required"))
                    # Approved 2026-11-25: a second listing page for district_feed sources that ask for it, after
                    # every other source so it only uses budget the collection order left over.
                    if online and config.get("seoul_district_coverage"):
                        more = [s["district_feed"] for s in sources.values() if s.get("district_feed") and s.get("district_pages", 1) >= 2]
                        if more:
                            from .collectors.districts import collect_more
                            more_items, district_extra_pages = collect_more(root, sources["seoul"], now, more)
                            incoming.extend(more_items)
                    # Approved 2026-11-30: page 2 of HTML listings with html_pages 2 (정책브리핑 posts 10~13 a
                    # weekday, page 1 holds 10), last of all so earlier steps keep their share of the budget.
                    if online:
                        from .collectors.html import collect_more as collect_more_html
                        more_items, html_extra_pages = collect_more_html(
                            [s for s in sources.values() if s["id"] in successful_sources], html_robots,
                            [c["url"] for c in incoming])
                        incoming.extend(more_items)
                finally:
                    pass
                if online:
                    collection_snapshot.capture(root, now, incoming, district_coverage, successful_sources, failures, handoffs)
            if snapshot is not None:
                observation.set_status('skipped','snapshot_reused')
            elif not online:
                observation.set_status('skipped','offline')
            elif failures:
                observation.set_status('failed','partial_collection' if successful_sources else 'collection_failed')
        # Explicit validated inputs take precedence over discovered candidates.
        explicit_items = [validate(d, sources, now) for d in explicit]
        operational_state = operations.sanitize(load(root/"cache/operational_state.json", {}), set(sources), now)
        verify_result = None
        if ai_review:
            # Quality check of collected data first (public items, then review candidates), so a
            # code-confirmed contradiction already withholds the item in this run's observe().
            from .ai_verify import run as verify
            cost_policy.budget.limit = max(cost_policy.budget.limit, cost_policy.GENERAL_HTTP_LIMIT)
            before_verify = cost_policy.budget.used
            verify_result = verify(root, [i for i in explicit_items if i.verified_at], incoming, operational_state, sources, now,
                                   max_items=ai_max_verify, execute=ai_execute)
            after_verify = cost_policy.budget.used
            for cid in verify_result['changed_ids']:
                operational_state.setdefault('items',{}).setdefault(cid,{}).update(
                    hold_at=now.isoformat(),hold_reason='body_changed')
        explicit_items = operations.observe(operational_state, incoming, explicit_items, now)
        ai_result = None
        if ai_review:
            from .ai_review import research_pool, review_candidates, stored_candidates
            discovery = None
            if ai_discover and online:
                # Approved 2026-11-25: once a day, web search leads for events no listing showed. They join
                # today's candidates and pass the same research, verification and publication gates.
                from . import discovery_search
                try:
                    found, discovery = discovery_search.run(root, sources, now, known_urls={c['url'] for c in incoming},
                                                            execute=ai_execute)
                    incoming = incoming + found
                except Exception as error:  # Optional step: never blocks the listed candidates.
                    discovery = {'status':'failed','error_type':type(error).__name__}
            ai_candidates, listed, researchable = research_pool(incoming, explicit_items, sources, operational_state.get('items', {}),
                                                                today=now.date().isoformat())
            # Approved 2026-11-14: held drafts the gate would now publish and withdrawn auto-published
            # records are settled even after the listing dropped them (same filters as above).
            ai_candidates += [c for c in stored_candidates(root, now, listed) if c['source'] in sources and researchable(c)]
            before_research = cost_policy.budget.used
            ai_result = review_candidates(root, ai_candidates, now,
                                          max_candidates=ai_max_candidates, execute=ai_execute,**({'investigate':True} if ai_investigate else {}))
            after_research = cost_policy.budget.used
            for cid in ai_result['changed_ids']:
                operational_state.setdefault('items',{}).setdefault(cid,{}).update(
                    hold_at=now.isoformat(),hold_reason='body_changed')
        if online and snapshot is None:
            auto_failures = recheck_auto()
        body_failures = auto_failures + (operations.check_bodies(operational_state, explicit_items, sources, now,
                                                                 config.get("body_checks_per_run", 0)) if online else [])
        explicit_items = operations.observe(operational_state, [], explicit_items, now)
        if len({i.id for i in explicit_items}) != len(explicit_items):
            raise ValueError("Duplicate imported URL")
        merged = {}
        for data in incoming:
            item = validate(data, sources, now)
            if item.id in merged:
                merged[item.id]["districts"] = sorted(set(merged[item.id].get("districts", []) + item.districts))
            else:
                merged[item.id] = item.data()
        merged.update({i.id: i.data() for i in explicit_items})
        seen = set()
        for data in merged.values():
            item = validate(data, sources, now)
            if item.id in seen:
                raise ValueError("Duplicate imported URL")
            seen.add(item.id)
            prev = current.get(item.id)
            if prev and item.districts:
                item = replace(item, districts=sorted(set(item.districts + prev.districts)))
            if prev and item.needs_recheck and not item.verified_at:
                if item.title != prev.title:
                    current[item.id] = replace(prev, title=item.title, needs_recheck=True, excluded_reason="", valid_until=None, valid_from=None, deadline_at=None, validity_kind="fixed", districts=sorted(set(prev.districts + item.districts)))
                elif item.districts:
                    current[item.id] = replace(prev, districts=sorted(set(prev.districts + item.districts)))
                continue
            current[item.id] = item
        report = classify(old, current, now, config.get("expiring_days", 7), config.get("max_age_days", 7))
        # Replaying the same collection for AI is not another network attempt.
        if snapshot is None:
            operations.health(operational_state, successful_sources, failures, now)
            if subscription_time is not None:
                operational_state["sources"]["subscriptions"]["last_success_at"] = min(subscription_time, now).isoformat()
        elif isinstance(snapshot, dict) and snapshot.get("recovered_at"):
            # Replaying a merge must not move the observation time or erase a newer failure.
            for key, stamp in snapshot["recovered_at"].items():
                observed = datetime.fromisoformat(stamp)
                latest = operational_state["sources"].get(key, {}).get("last_attempt_at")
                if (key in successful_sources and key in sources and observed <= now
                        and (not latest or observed > datetime.fromisoformat(latest))):
                    operations.health(operational_state, [key], [], observed)
        operations.classify_history(report, operational_state)
        if ai_result is not None:report["ai_review"] = ai_result
        if ai_review and discovery is not None:report["ai_discovery"] = discovery
        if verify_result is not None:report["ai_verify"] = verify_result
        report["body_check_failures"] = body_failures
        report["review_queue"] = operations.queue(report, operational_state, now, config.get("max_age_days", 7), successful_sources)
        save(root/"cache/operational_state.json", operational_state)
        report["district_coverage"] = district_coverage
        report["district_extra_pages"] = district_extra_pages
        report["html_extra_pages"] = html_extra_pages
        report["collection"] = dict(online=online, successful_sources=successful_sources,
                                  successful_districts=sum(d["status"] == "checked" and d.get("mode") == "live" for d in district_coverage))
        report["cost_policy"] = cost_policy.telemetry()
        if eshare_request and eshare_request.api_budget is not None:
            report["cost_policy"]["eshare_listing_requests"] = eshare_request.api_budget.used
        if ai_review:
            report["cost_policy"].update(before_verify=before_verify, verify=after_verify-before_verify,
                                         discovery=before_research-after_verify,
                                         research=after_research-before_research,
                                         after_research=cost_policy.budget.used-after_research)
        report["by_district"] = {}
        for key, entries in report.items():
            if key in ("new", "changed", "upcoming", "expiring", "still_valid", "needs_recheck", "expired", "excluded"):
                for entry in entries:
                    for district in entry["districts"]:
                        report["by_district"].setdefault(district, {}).setdefault(key, []).append(entry)
        report.update(verified_at=now.isoformat(), browser_handoffs=handoffs,
                      verification_limits=failures[:3], failures_count=len(failures),
                      complete=not handoffs and not failures and not report["needs_recheck"])
        briefing = build_briefing(report, config, now)
        save(root/"report.json", report)
        save(root/"cache/verified_items.json", [i.data() for i in current.values()])
        save(root/"cache/collection_log.json", failures)
        write_briefing(root, briefing)
        return report

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--import-items", type=Path)
    p.add_argument("--online", action="store_true")
    p.add_argument("--ai-review", action="store_true", help="Stage official bodies for private AI review")
    p.add_argument("--ai-allow-spend", action="store_true", help="Explicit one-run Claude trial authorization")
    p.add_argument("--ai-max-candidates", type=int, default=2)
    a = p.parse_args()
    r = run(a.root, a.import_items, a.online, ai_review=a.ai_review, ai_execute=a.ai_allow_spend, ai_max_candidates=a.ai_max_candidates)
    print(f"Report: {a.root / 'report.json'}; complete={r['complete']}")

if __name__ == "__main__":
    main()

