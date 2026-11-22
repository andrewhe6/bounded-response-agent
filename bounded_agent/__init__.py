"""The `bounded-agent` program (plan section Q, decision D26): install Bounded Response, then attach it to a system.

This package is Bounded Response's front end: the command, first-run setup, the setup checker, the system
check and the manifest draft. It may import connectors (the contract connector, for a system that
serves the agent contract); the generic core in `product/` and `webapp/` never imports this package.
"""
