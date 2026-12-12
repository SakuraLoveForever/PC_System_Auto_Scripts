"""Pure presentation data: GUID-bound choices and filtered startup rows.

No Tk objects or system calls are needed to exercise these transformations.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
from functools import lru_cache
from typing import TYPE_CHECKING, Mapping, Sequence

from pypinyin import Style, lazy_pinyin

if TYPE_CHECKING:
    from power_manager import PowerPlan
    from startup_manager import StartupItem


@dataclass
class TargetOptions:
    values: list[str]
    guid_by_label: dict[str, str | None]
    label_by_guid: dict[str, str]


def unique_plan_labels(plans: Sequence[PowerPlan], *, prefixes: Mapping[str, str] | None = None,
                       mark_active: bool = False, reserved: Sequence[str] = ()) -> dict[str, str]:
    """Allocate labels against all original names, reserved rows and prior labels."""
    prefixes = prefixes or {}
    counts = Counter(plan.name.strip().casefold() for plan in plans)

    def label_for(plan, token=""):
        suffix = "  ✓" if mark_active and plan.is_active else ""
        identity = f" ({token})" if token else ""
        return f"{prefixes.get(plan.guid, '')}{plan.name}{identity}{suffix}"

    originals = Counter(label_for(plan) for plan in plans)
    occupied = set(reserved)
    result = {}
    # Allocation is stable even if Windows enumerates plans in a different order.
    for plan in sorted(plans, key=lambda entry: entry.guid):
        label = label_for(plan)
        if (counts[plan.name.strip().casefold()] > 1 or originals[label] > 1
                or label in occupied):
            label = label_for(plan, plan.guid[:8].upper())
            if label in occupied or label in originals:
                label = label_for(plan, plan.guid.upper())
            serial = 2
            while label in occupied or label in originals:
                label = label_for(plan, f"{plan.guid.upper()} · {serial}")
                serial += 1
        occupied.add(label)
        result[plan.guid] = label
    return result


def build_target_options(
    plans: Sequence[PowerPlan], auto_guid: str | None, auto_label: str,
    *, reserved: Sequence[str] = (),
) -> TargetOptions:
    """Keep choice labels readable without ever using a plan name as its ID."""
    usable = [plan for plan in plans if plan.is_usable]
    prefixes = {plan.guid: "★ " if plan.guid == auto_guid else "✓ " if plan.is_acceptable else ""
                for plan in usable}
    labels = unique_plan_labels(usable, prefixes=prefixes, reserved=[auto_label, *reserved])
    result = TargetOptions([auto_label], {auto_label: None}, {})
    for plan in usable:
        label = labels[plan.guid]
        result.values.append(label)
        result.guid_by_label[label] = plan.guid
        result.label_by_guid[plan.guid] = label
    return result


@lru_cache(maxsize=2048)
def startup_sort_token(text: str) -> str:
    return "".join(lazy_pinyin(text, style=Style.TONE3)).casefold()


def filter_startup_items(
    items: Sequence[StartupItem], *, query: str = "", source: str = "all",
    sort_key: str = "name", ascending: bool = True,
    source_labels: Mapping[str, str] | None = None,
) -> list[StartupItem]:
    """Search name/path, intersect the source filter, then apply stable sorting."""
    search = query.strip().casefold()
    filtered = [item for item in items
                if (source == "all" or item.source == source)
                and (not search or search in item.name.casefold()
                     or search in item.path.casefold())]
    labels = source_labels or {}

    def sort_value(item: StartupItem) -> str:
        if sort_key == "source":
            return labels.get(item.source, item.source)
        return getattr(item, sort_key, "")

    return sorted(filtered, key=lambda item: startup_sort_token(sort_value(item)),
                  reverse=not ascending)
