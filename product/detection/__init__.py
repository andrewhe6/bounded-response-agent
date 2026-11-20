"""The Detection agent (D37): reviewed rules over events, and anomalies over counters (decision D16).

It calls no model: the watch (product/watch.py) runs it on every scan, and a flag hands the activity
to the Investigation agent, then the Response agent. A flag only asks for an analysis. It is never
proof of malicious intent and never grants authority.
"""
