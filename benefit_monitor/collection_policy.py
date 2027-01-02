"""Independent transport diagnostics, retry scheduling and timeout alerts."""
import re
from dataclasses import dataclass


@dataclass
class Source:
    name: str
    diagnostics: bool = False
    retry_delay: int | None = None
    retry_at: float = 0
    requests: int = 0
    api_budget: object = None
    public_budget: object = None

    @classmethod
    def from_config(cls, source, settings):
        flags = source.get('network', {})
        delay = settings['retry_delay_seconds'] if flags.get('deferred_retry') is True else None
        return cls(source['id'], flags.get('diagnostics') is True, delay)

    def can_defer(self, stage):
        return self.retry_delay is not None and self.requests == 1 and stage in ('robots', 'api_first')


def validate_network(settings, active):
    if not isinstance(settings, dict) or settings.keys() - {'retry_delay_seconds', 'timeout_groups'}:
        raise ValueError('invalid collection_network settings')
    delay = settings.get('retry_delay_seconds')
    if type(delay) is not int or delay < 5:
        raise ValueError('retry_delay_seconds must be an integer of at least 5 seconds')
    groups = settings.get('timeout_groups', {})
    if not isinstance(groups, dict):
        raise ValueError('timeout_groups must be an object')
    for name, members in groups.items():
        if (not re.fullmatch(r'[a-z][a-z0-9_]*', name) or not isinstance(members, list)
                or len(members) < 2 or any(key not in active for key in members)
                or len(set(members)) != len(members)):
            raise ValueError(f'invalid timeout_groups.{name}: expected distinct active sources')


def timeout_incidents(rows, groups):
    failed = {r['source'] for r in rows if r['status'] == 'failed'
              and (r['category'] or '').split('/')[0] == 'timeout'}
    for name, members in groups.items():
        if members and failed.issuperset(members):
            yield name, len(members)
