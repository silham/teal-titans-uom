"""The five PharmaLens agents.

Each agent is a plain Python module of typed tool functions. Only Prescription
Understanding calls a model (for vision extraction); the rest are deterministic,
which is what lets the rules, not a language model, decide which risks fire.
"""
