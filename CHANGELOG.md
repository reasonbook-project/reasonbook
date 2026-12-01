# Changelog

All notable changes to Reasonbook are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Removed

- Manual CSV upload and the in-process APScheduler ingestion job.
  `REASONBOOK_RUN_SCHEDULER` and `REASONBOOK_INGESTION_INTERVAL_MINUTES` are no
  longer read.
- Unused tenant fields (`org_type`, `regulator`, `asset_size_band`) and
  unused decision columns (`decision_class`, `governance`, `slip_notes`).
  Migration `0002` drops them along with the `pipe_regulatory_compliance` table.
- The category filter on the dashboard and the decision queue (`?category=`,
  `filtered_count`, `at_risk_breakdown`).

### Changed

- Dashboard response key for the oversight section is now `oversight`.
- Committee actions are recorded with `*_by_committee` codes.
- The Settings "Semantic engine" section is now "Rules & catalog".

### Fixed

- Recording a committee action from the UI posted to a non-existent endpoint;
  it now uses `/committee-action`.
- Oversight open-by-domain counts on the dashboard.
- Claim, finalize and stage-edit endpoints raising `DetachedInstanceError`.
- Dashboard totals now include decisions filed under federal programs, and the
  dashboard works on SQLite.
- Re-running the demo seed no longer duplicates decisions.

## [1.0.0] - 2026-11-01

### Added

- Initial open-source release of Reasonbook.
- Decision lifecycle management.
- Matters and awards tracking.
- Alerts and signals.
- Oversight and findings.
- Hash-chained integrity with `verify_integrity`.
- USAspending CSV import.
- Connector framework (USAspending only).
- Single-admin local authentication.
- Local-storage attachments.
- SQLite by default with optional PostgreSQL support.
- In-process APScheduler ingestion.
- React/TypeScript single-page application.
