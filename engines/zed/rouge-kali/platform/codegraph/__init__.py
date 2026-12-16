"""codegraph — the CODE-GRAPH (source-code) layer of the Agentic Whiteboard Platform.

Reads SOURCE CODE (Python via the stdlib ``ast`` module, or ingested Rust scanner
JSON) and emits nodes/edges in the SAME engagement-graph format the rest of the
platform uses (see ../CONTRACT.md Section 1), so code and target live on one graph.

Standard library only.
"""
