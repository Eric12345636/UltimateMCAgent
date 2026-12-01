"""Closed ``structure.label`` vocabulary shared with the Perceiver.

Planner may only emit ``target.kind == "structure"`` labels that Perceiver can
resolve into POI anchors. Prefer importing the live set from ``perceiver.rules``;
fall back to a frozen snapshot so Planner unit tests still run without Perceiver.
"""
from __future__ import annotations

# Patterns documented by Perceiver (see perceiver.rules.POI_LABELS).
POI_LABEL_PATTERNS = (
    '<block>_cluster',
    '<block>_patch',
    '<block>',
    'ore_vein',
    'water_source',
)

# Concrete labels commonly emitted by the rule Perceiver / used in deps graphs.
KNOWN_STRUCTURE_LABELS = frozenset({
    'ore_vein',
    'water_source',
    'oak_log_cluster',
    'birch_log_cluster',
    'spruce_log_cluster',
    'jungle_log_cluster',
    'acacia_log_cluster',
    'dark_oak_log_cluster',
    'cherry_log_cluster',
    'mangrove_log_cluster',
    'stone_cluster',
    'cobblestone_cluster',
    'deepslate_cluster',
    'crafting_table',
    'furnace',
    'chest',
    'barrel',
    'blast_furnace',
    'smoker',
    'smithing_table',
    'enchanting_table',
    'brewing_stand',
    'wheat_patch',
    'carrots_patch',
    'potatoes_patch',
    'beetroots_patch',
    'ladder',
    'campfire',
    'bee_nest',
    'lava',
})


def structure_labels_from_perceiver():
    """Best-effort live vocabulary from ``perceiver.rules`` (+ common expansions)."""
    labels = set(KNOWN_STRUCTURE_LABELS)
    try:
        from perceiver import rules as pr
    except ImportError:
        return frozenset(labels)
    labels.add('ore_vein')
    labels.add('water_source')
    for name in getattr(pr, 'STATIONS', ()):
        labels.add(name)
    for name in getattr(pr, 'UTILITY', ()):
        labels.add(name)
    for name in getattr(pr, 'HAZARDS', ()):
        labels.add(name)
    for name in getattr(pr, 'CROPS', ()):
        labels.add(f'{name}_patch')
    for name in getattr(pr, 'STONE_LIKE', ()):
        labels.add(f'{name}_cluster')
    # Log clusters: anything ending with _log in allowlist / recipes side effects.
    for item, needs in getattr(pr, 'RECIPES', ()):
        del item, needs  # recipes are items, not labels
    for name in (
        'oak_log', 'birch_log', 'spruce_log', 'jungle_log',
        'acacia_log', 'dark_oak_log', 'cherry_log', 'mangrove_log',
    ):
        labels.add(f'{name}_cluster')
    return frozenset(labels)


STRUCTURE_LABELS = structure_labels_from_perceiver()


def is_valid_structure_label(label: str) -> bool:
    if not isinstance(label, str) or not label:
        return False
    if label in STRUCTURE_LABELS:
        return True
    # Pattern fallback for novel but well-formed Perceiver labels.
    if label.endswith('_cluster') or label.endswith('_patch'):
        return True
    return False
