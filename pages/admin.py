import sqlite3

import streamlit as st

import database
import movie_service


database.init_db()
st.title("Discovery Admin")

summary = database.get_api_usage_summary()
search_sources = summary["search_sources"]
cache_db_hits = search_sources.get("cache", 0) + search_sources.get("db", 0)
estimated_saved = cache_db_hits * 4
col1, col2, col3, col4 = st.columns(4)
col1.metric("Watchmode calls", summary["call_count"])
col2.metric("Credits recorded", f"{summary['credits']:g}")
col3.metric("Cache / DB search hits", cache_db_hits)
col4.metric("Estimated credits avoided", estimated_saved)
st.caption(
    "Avoided credits estimate four credits saved for each cache/DB search "
    "instead of a full uncached lookup; actual Watchmode usage is listed above."
)

st.subheader("Top searches")
top_searches = database.get_search_analytics()
if top_searches:
  st.dataframe(top_searches, use_container_width=True, hide_index=True)
else:
  st.info("No searches have been recorded.")

st.subheader("Popular-title streaming refresh")
if st.button("Refresh stale sources for top 50"):
  try:
    refresh_result = movie_service.refresh_streaming_sources(50)
  except sqlite3.Error as error:
    st.error(f"Could not refresh streaming sources: {error}")
  else:
    st.write(
        f"Refreshed {len(refresh_result['refreshed'])}; "
        f"skipped {len(refresh_result['skipped'])} fresh titles; "
        f"failed {len(refresh_result['failed'])}."
    )
    if refresh_result["failed"]:
      st.dataframe(refresh_result["failed"], hide_index=True)

st.subheader("Signals associated with finished watches")
conversions = database.get_signal_conversion_stats()
if conversions:
  st.dataframe(conversions, use_container_width=True, hide_index=True)
else:
  st.info("No user signals have been recorded.")
