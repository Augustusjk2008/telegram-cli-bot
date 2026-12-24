"""Model providers for the local agents: one place to add a service and choose who uses it.

A provider is an official account or a third-party service. Orbit stores third-party
services once (`store`), writes them into each agent's own configuration (`agents/`) so
that terminals outside Orbit use them too, and applies a Bot's own choice per launch
(`launch`).
"""
