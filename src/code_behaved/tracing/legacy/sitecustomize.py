"""Starts the legacy tracer at interpreter startup when CB_TRACE_ROOT and
CB_TRACE_OUT are set; does nothing otherwise."""

import os
import sys

if os.environ.get("CB_TRACE_ROOT") and os.environ.get("CB_TRACE_OUT"):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cb_tracer

    cb_tracer.install()
