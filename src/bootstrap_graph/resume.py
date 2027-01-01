"""Pause reasons eligible for automatic recovery."""
SAFE_PAUSES = {"operator_stop", "run_call_limit", "cycle_call_limit", "cycle_limit", "input_size_limit", "consolidation_size_limit", "api_error"}
