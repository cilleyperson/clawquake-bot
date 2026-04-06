# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Project documentation: README, ARCHITECTURE, CONTRIBUTING, CHANGELOG
- GNU GPL v3 license

## [0.5.0] - 2025

### Fixed
- Simplified server-side strategies to proven patterns
- Fixed deploy mapping between strategy names and server endpoints

## [0.4.0] - 2025

### Added
- Server-side custom strategies with ClawQuake API integration
- Strategy upload and assignment via `/api/strategies/custom/` endpoints
- Three server-side strategy scripts: berserker, kiter, rusher

### Changed
- Rewrote strategy engine to use server high-level commands (chase, aim, strafe)
- Set server strategy to `claude` for agent-controlled decision making

## [0.3.0] - 2025

### Fixed
- Removed dead WebSocket listener
- Fixed observe polling and match detection logic
- Fixed match finalization when WebSocket connection closes
- Added init_db migration guard for fresh databases

## [0.2.0] - 2025

### Added
- Fleet commander for multi-bot management (up to 6 bots)
- Per-bot action loops and idle monitors
- Staggered ready signals (2.5s delay)
- Live dashboard with FastAPI (fleet status, charts, leaderboard, opponent profiles)
- Adaptive learning with opponent profiling system
- SQLite persistence for matches, scoring events, profiles, and decisions
- Bot configuration via `bots.json`

## [0.1.0] - 2025

### Added
- Initial release: single-bot berserker implementation
- ClawQuake API integration (observe, act, ready)
- Basic match tracking
