"""The investigator's own records: one row per run and one per tool request (RFC-0002 Phase 4, ADR-0026).

This package is outside `app/investigator/` on purpose. The investigator has no database driver; the caller that
ran it hands the finished `Investigation` to a `RunRecorder`, which logs in as `investigator_recorder`. That role
may only INSERT: a stored run can't be read back, changed or deleted by the process that wrote it.
"""
