# WP2 notes (task S1)

- First full smoke after wiring the Timeline aborted after 9 s (exit 134, raw log
  `evidence/s1/raw/wp2-smoke-full-run1.log`). Cause, found with a temporary excepthook (not committed):
  `TimelineView.clear_column` called `item.widget()` twice; after `setParent(None)` the unreferenced widget was
  destroyed and the second call returned None. Fixed by holding the widget reference once; regression test
  `tests/test_timeline.py::test_rerendering_replaces_unreferenced_widgets` fails on the old code and passes now.
- `__main__.py` now prints the traceback of an unhandled event-handler error before aborting (PyQt aborted
  silently before; the abort itself is unchanged).
- Full smoke after the fix: PASS (`smoke-full.events.txt`).
