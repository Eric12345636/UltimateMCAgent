"""Rule-based Perceiver: observations in, ``scene/v1`` out.

Public surface::

    from perceiver import perceive_live, perceive_offline, Session, Settings
"""
from __future__ import annotations

from .assembly import assemble_scene, scene_digest
from .builder import PerceiveResult, build_scene_update
from .config import Settings, default_settings
from .scan import ObsBundle, bundle_from_snapshot, full_scan

__version__ = '0.1.0'

__all__ = [
    'Settings', 'default_settings',
    'ObsBundle', 'PerceiveResult',
    'build_scene_update', 'assemble_scene', 'scene_digest',
    'full_scan', 'bundle_from_snapshot',
]
