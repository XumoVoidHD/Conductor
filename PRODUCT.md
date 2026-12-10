# Conductor

<!-- impeccable:product-schema 1 -->

## Platform

web

## Product Purpose

Conductor is a multi-tenant control plane for deploying, monitoring, and backtesting Nautilus Trader strategies. Nautilus owns trading execution and simulation; Conductor owns tenancy, orchestration, broker connections, quotas, and observability.

## Users and Workflows

Users build and validate strategies, save private presets, connect brokers, deploy workers, explicitly run or halt strategies, inspect trades and logs, and review backtest performance. The UI provides account settings and emergency fleet controls.

## Capabilities and Constraints

Preserve all existing functionality, route destinations, tenant boundaries, and API behavior in the frontend redesign. Preserve clear Paper versus Live labels and destructive-action confirmations. Stop keeps a deployment slot; delete frees it. Deployments begin ready, requiring an explicit run action.

## Brand Commitments

The product name is Conductor. The user requested a professional redesign of the entire frontend and chose a dark workspace with restrained colors. Other visual decisions are delegated to the implementation.

## Evidence on Hand

Product facts come from AGENTS.md, docs/, and the existing frontend implementation. Screenshots used during development may use labeled test fixtures; do not add fabricated account figures to production UI.
