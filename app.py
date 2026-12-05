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


def _format_rating(value, suffix=""):
  if value is None or value == "":
    return "Not available"
  return f"{value}{suffix}"


def _content_rating_rows(content_ratings):
  if isinstance(content_ratings, dict):
    return [
        {"Region": str(region).upper(), "Rating": str(rating)}
        for region, rating in content_ratings.items()
        if rating is not None
    ]
  if isinstance(content_ratings, list):
    rows = []
    for item in content_ratings:
      if not isinstance(item, dict):
        continue
      region = item.get("region") or item.get("country") or item.get("country_code")
      rating = item.get("rating") or item.get("value")
      if region or rating:
        rows.append({
            "Region": str(region or "Unknown").upper(),
            "Rating": str(rating or "Not available"),
        })
    return rows
  return []


def _cast_crew_rows(cast_crew):
  people = []
  for person in cast_crew or []:
    if not isinstance(person, dict):
      continue
    name = person.get("full_name") or person.get("name")
    if not name:
      continue
    people.append({
        "Name": name,
        "Department": person.get("type") or "Cast / crew",
        "Role": person.get("role") or "Not listed",
    })
  return people


def _availability_rows(sources):
  offer_types = {
      "sub": "Subscription",
      "free": "Free",
      "rent": "Rent",
      "buy": "Buy",
  }
  rows = []
  for source in sources or []:
    if not isinstance(source, dict):
      continue
    offer_type = str(source.get("type") or "").casefold()
    rows.append({
        "Platform": source.get("name") or "Unknown",
        "Region": source.get("region") or "—",
        "Offer": offer_types.get(offer_type, offer_type.title() or "Not listed"),
        "Price": source.get("price") if source.get("price") is not None else "—",
        "Quality": source.get("quality") or source.get("format") or "—",
        "Expires": source.get("expires_at") or "—",
        "Watch": source.get("web_url"),
    })
  return rows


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
    details = [
        str(result.get("year")) if result.get("year") else "Year unknown",
        f"{result['runtime_minutes']} min"
        if result.get("runtime_minutes") else "Runtime unknown",
        result.get("release_date") or "Release date unknown",
    ]
    st.caption(" · ".join(details))
    rating_col1, rating_col2 = st.columns(2)
    rating_col1.metric(
        "User rating",
        _format_rating(result.get("user_rating"), " / 10"),
    )
    rating_col2.metric(
        "Critic score",
        _format_rating(result.get("critic_score"), " / 100"),
    )
    genres = result.get("genres") or []
    st.write(f"**Genres:** {', '.join(map(str, genres)) or 'Not listed'}")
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

  with st.expander("Movie details"):
    if result.get("plot_overview"):
      st.subheader("Overview")
      st.write(result["plot_overview"])

    st.subheader("Streaming options")
    availability = _availability_rows(result.get("sources"))
    if availability:
      st.dataframe(
          availability,
          column_config={
              "Watch": st.column_config.LinkColumn(
                  "Watch",
                  display_text="Open provider",
              ),
          },
          hide_index=True,
          width="stretch",
      )
    else:
      st.info("No streaming options are currently listed.")

    st.subheader("Content ratings")
    content_ratings = _content_rating_rows(result.get("content_ratings"))
    if content_ratings:
      st.dataframe(content_ratings, hide_index=True, width="stretch")
    else:
      st.caption("No content ratings are available.")

    st.subheader("Cast and crew")
    people = _cast_crew_rows(result.get("cast_crew"))
    if people:
      st.dataframe(people, hide_index=True, width="stretch")
    else:
      st.caption("No cast or crew details are available.")

    st.subheader("Story profile")
    moods = result.get("moods") or []
    st.write(f"**Moods:** {', '.join(map(str, moods)) or 'Not inferred'}")
    story = result.get("story_dna") or {}
    st.write(
        f"**Protagonist:** {story.get('protagonist_type') or 'Not inferred'}"
    )
    st.write(f"**Ending:** {story.get('ending_type') or 'Not inferred'}")
    tropes = story.get("tropes") or []
    st.write(f"**Story tropes:** {', '.join(map(str, tropes)) or 'Not inferred'}")

    similar_titles = result.get("similar_titles") or []
    st.subheader("Similar titles")
    if similar_titles:
      st.write(", ".join(map(str, similar_titles)))
      st.caption("Watchmode title IDs")
    else:
      st.caption("No similar titles are listed.")

    if result.get("backdrop_url"):
      st.subheader("Artwork")
      st.image(result["backdrop_url"], caption="Backdrop")
    if result.get("trailer_url"):
      st.subheader("Trailer")
      st.video(result["trailer_url"])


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
      source_movie = breakdown["source_movie"]
      st.caption(
          f"Compared with {source_movie['title']} · "
          f"{breakdown['formula']}"
      )
      for engine in ("content", "availability", "context"):
        weight = breakdown["weights"][engine]
        st.markdown(f"**{engine.title()} · {scores[engine]:.2f}/100**")
        st.write(breakdown["why"][engine])
        st.caption(
            f"Weight: {weight:.0%} · Evidence: "
            + "; ".join(breakdown["evidence"][engine])
        )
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
