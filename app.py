import sqlite3
from datetime import datetime, timezone

import streamlit as st

import database
import movie_service
import recommendations
from engines.semantic_search import semantic_search


st.set_page_config(page_title="CineVerse Hub", page_icon="🎬", layout="wide")
database.init_db()


def _relative_time(value):
  if not value:
    return "Not checked yet"
  try:
    checked_at = datetime.fromisoformat(value)
  except (TypeError, ValueError):
    return "Unknown"
  if checked_at.tzinfo is None:
    checked_at = checked_at.replace(tzinfo=timezone.utc)
  minutes = max(0, int((datetime.now(timezone.utc) - checked_at).total_seconds() // 60))
  if minutes < 60:
    return f"{minutes}m ago"
  hours = minutes // 60
  if hours < 24:
    return f"{hours}h ago"
  return f"{hours // 24}d ago"


def _render_movie(result):
  poster_path = result.get("poster_path")
  poster_url = (
      result.get("poster_url")
      or result.get("poster_large_url")
      or result.get("poster_medium_url")
  )
  col1, col2 = st.columns([1, 2])
  with col1:
    if poster_path:
      st.image(poster_path, width=250, caption="Downloaded poster")
    elif poster_url:
      st.image(poster_url, width=250, caption="Movie poster")
    else:
      st.info("No poster available.")

  with col2:
    st.markdown(f"### {result.get('title', 'Unknown title')}")
    st.write(f"**Release year:** {result.get('year') or 'N/A'}")
    st.write(f"**User rating:** {result.get('user_rating') or 'N/A'} / 10")
    st.write(f"**Critic score:** {result.get('critic_score') or 'N/A'} / 100")
    st.write(f"**Runtime:** {result.get('runtime_minutes') or 'N/A'} minutes")
    st.write(f"**Release date:** {result.get('release_date') or 'N/A'}")
    st.write(f"**Genres:** {', '.join(result.get('genres') or []) or 'N/A'}")
    st.caption(
        "Availability last checked: "
        + _relative_time(result.get("last_sources_refresh_at"))
    )
    movie_id = result.get("id")
    if movie_id and st.button("Refresh availability", key=f"refresh-{movie_id}"):
      try:
        refreshed = movie_service.refresh_movie_sources(movie_id)
      except sqlite3.Error as error:
        st.error(f"Could not save refreshed availability: {error}")
      else:
        if "error" in refreshed:
          st.error(refreshed["error"])
        else:
          result["sources"] = refreshed["movie"]["sources"]
          result["platforms"] = refreshed["movie"]["platforms"]
          result["last_sources_refresh_at"] = refreshed["refreshed_at"]
          st.success(
              f"Availability refreshed ({refreshed['source_count']} source(s))."
          )
          st.rerun()

  with st.expander("More Watchmode metadata"):
    if result.get("plot_overview"):
      st.write(result["plot_overview"])
    st.subheader("Content ratings")
    st.json(result.get("content_ratings") or {})
    st.subheader("Cast and crew")
    if result.get("cast_crew"):
      st.json(result["cast_crew"])
    else:
      st.info("No cast or crew data available.")
    st.subheader("Streaming availability")
    if result.get("sources"):
      st.json(result["sources"])
    else:
      st.info("No streaming sources found.")
    st.subheader("Similar titles")
    st.write(result.get("similar_titles") or "No similar titles listed.")
    if result.get("backdrop_url"):
      st.image(result["backdrop_url"], caption="Backdrop")
    if result.get("trailer_url"):
      st.video(result["trailer_url"])
    st.subheader("Mood and story features")
    st.write(f"Moods: {', '.join(result.get('moods') or []) or 'Not inferred'}")
    st.json(result.get("story_dna") or {})
    st.subheader("Watchmode response")
    st.json(result.get("watchmode_metadata") or {})


def _render_search_tab():
  st.subheader("Find Where to Watch")
  movie_query = st.text_input("Enter a movie title:", key="movie-query")
  if st.button("Search Movie", key="search-movie"):
    if not movie_query.strip():
      st.warning("Please type a movie name first.")
      st.session_state.pop("current_movie_result", None)
    else:
      with st.spinner("Checking cache, catalog, and Watchmode..."):
        try:
          result = movie_service.search_movie(movie_query)
        except sqlite3.Error as error:
          st.error(f"Could not save the search: {error}")
          st.session_state.pop("current_movie_result", None)
        else:
          if "error" in result:
            st.error(result["error"])
            st.session_state.pop("current_movie_result", None)
          else:
            st.session_state["current_movie_result"] = result
            st.success(f"Movie details loaded from {result.get('lookup_source', 'catalog')}.")

  result = st.session_state.get("current_movie_result")
  if result:
    _render_movie(result)


def _render_recommendation_tab():
  st.subheader("Recommendations with reasons")
  owned_platforms = st.multiselect(
      "Streaming platforms you own",
      ["Netflix", "Prime Video", "Disney+", "Hulu", "Max", "Apple TV+"],
      key="owned-platforms",
  )
  refresh = st.button("Generate / refresh recommendations", key="generate-recommendations")
  if refresh or "recommendation_results" not in st.session_state:
    try:
      st.session_state["recommendation_results"] = (
          recommendations.generate_recommendations(
              owned_platforms=owned_platforms
          )
      )
    except sqlite3.Error as error:
      st.error(f"Could not create recommendations: {error}")
      st.session_state["recommendation_results"] = []

  results = st.session_state.get("recommendation_results") or []
  if not results:
    st.info("Search and save at least two catalog titles to create recommendations.")
    return

  for index, recommendation in enumerate(results):
    movie = recommendation["movie"]
    logged = database.get_recommendation_log(
        recommendation["recommendation_id"]
    )
    breakdown = logged["breakdown"]
    scores = breakdown["scores"]
    st.markdown(f"### {movie['title']} ({movie.get('year') or 'N/A'})")
    st.write(f"**Explainable score:** {scores['final']:.2f} / 100")
    with st.expander("Why this?"):
      for engine in ("content", "availability", "context"):
        st.markdown(
            f"**{engine.title()} ({scores[engine]:.2f}/100):** "
            f"{breakdown['why'][engine]}"
        )
      st.json(breakdown)
    col1, col2, col3, col4, col5 = st.columns(5)
    movie_id = movie["id"]
    if col1.button("Interested", key=f"clicked-{index}-{movie_id}"):
      database.record_user_signal(movie_id, "clicked")
      st.success("Interest signal recorded.")
    if col2.button("Watchlisted", key=f"watchlisted-{index}-{movie_id}"):
      database.record_user_signal(movie_id, "watchlisted")
      st.success("Watchlist signal recorded.")
    if movie.get("trailer_url") and col3.button(
        "Trailer watched", key=f"trailer-{index}-{movie_id}"
    ):
      database.record_user_signal(movie_id, "trailer_watched")
      st.success("Trailer signal recorded.")
    if col4.button("Finished", key=f"finished-{index}-{movie_id}"):
      database.record_user_signal(movie_id, "finished")
      st.success("Finished signal recorded.")
    if col5.button("Skip", key=f"skip-{index}-{movie_id}"):
      database.record_user_signal(movie_id, "skipped")
      st.success("Skip signal recorded.")


def _render_semantic_tab():
  st.subheader("Search by plot, mood, and story")
  query = st.text_input(
      "Describe what you want to watch",
      placeholder="slow burn movie with a bittersweet ending like Interstellar",
      key="semantic-query",
  )
  if st.button("Search semantically", key="semantic-search"):
    if not query.strip():
      st.warning("Describe the mood, plot, or story features you want.")
      st.session_state["semantic_results"] = []
    else:
      results = semantic_search(query, database.get_all_movies())
      st.session_state["semantic_results"] = results

  results = st.session_state.get("semantic_results") or []
  if query and not results:
    st.info("No matching indexed story or mood features found.")
  for result in results:
    movie = result["movie"]
    st.markdown(f"### {movie['title']} — {result['score']:.2f}/100")
    st.write(result["explanation"])


def render_discover():
  st.title("CineVerse: Movie Discovery")
  search_tab, recommendation_tab, semantic_tab = st.tabs(
      ["Search", "Engineered For You", "Semantic Search"]
  )
  with search_tab:
    _render_search_tab()
  with recommendation_tab:
    _render_recommendation_tab()
  with semantic_tab:
    _render_semantic_tab()


page = st.navigation([
    st.Page(render_discover, title="Discover", default=True),
    st.Page("pages/admin.py", title="Admin", url_path="admin"),
])
page.run()
