import os

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
WATCHMODE_API_KEY = os.getenv("WATCHMODE_API_KEY")

SAVE_DIRECTORY = "downloaded_posters"


def _fetch_movie_from_watchmode_uncached(movie_title):
  try:
    os.makedirs(SAVE_DIRECTORY, exist_ok=True)

    search_response = requests.get(
        "https://api.watchmode.com/v1/search/",
        params={
            "search_field": "name",
            "search_value": movie_title,
            "types": "movie",
        },
        headers={"X-API-Key": WATCHMODE_API_KEY},
        timeout=5,
    )
    if search_response.status_code != 200:
      return {"error": "Failed to connect to search server."}

    search_data = search_response.json()
    if not isinstance(search_data, dict):
      return {"error": "Invalid data format from search API."}

    results = search_data.get("title_results", [])
    if not isinstance(results, list) or not results:
      return {"error": f"No movie found matching '{movie_title}'."}
    if not isinstance(results[0], dict):
      return {"error": "Invalid movie result from search API."}

    movie_id = results[0].get("id")
    if not movie_id:
      return {"error": "Movie ID not found."}

    detail_response = requests.get(
        f"https://api.watchmode.com/v1/title/{movie_id}/details/",
        params={"append_to_response": "sources,cast-crew"},
        headers={"X-API-Key": WATCHMODE_API_KEY},
        timeout=5,
    )
    if detail_response.status_code != 200:
      return {"error": "Failed to fetch movie details."}

    details = detail_response.json()
    if not isinstance(details, dict):
      return {"error": "Invalid data format from movie details API."}

    title = details.get("title") or details.get("name") or movie_title or "unknown_movie"
    safe_title = "".join(c for c in str(title) if c.isalnum() or c in (" ", "_", "-"))
    sources = details.get("sources")
    if not isinstance(sources, list):
      sources = []
    cast_crew = details.get("cast")
    if not isinstance(cast_crew, list):
      cast_crew = []

    subscription_platforms = sorted(
        {
            source["name"]
            for source in sources
            if isinstance(source, dict)
            and source.get("type") == "sub"
            and isinstance(source.get("name"), str)
        }
    )

    poster_url = (
        details.get("posterLarge")
        or details.get("posterMedium")
        or details.get("poster")
    )
    poster_path = None
    if poster_url:
      try:
        image_response = requests.get(poster_url, timeout=5)
        if image_response.status_code == 200:
          file_path = os.path.join(SAVE_DIRECTORY, f"{safe_title}.jpg")
          with open(file_path, "wb") as poster_file:
            poster_file.write(image_response.content)
          poster_path = file_path
      except requests.RequestException:
        poster_path = None

    return {
        "title": title,
        "year": details.get("year", "N/A"),
        "plot_overview": details.get("plot_overview"),
        "runtime_minutes": details.get("runtime_minutes"),
        "release_date": details.get("release_date"),
        "genres": details.get("genre_names") or [],
        "genre_ids": details.get("genres") or [],
        "user_rating": details.get("user_rating"),
        "rating": details.get("user_rating", "N/A"),
        "critic_score": details.get("critic_score"),
        "us_rating": details.get("us_rating"),
        "content_ratings": details.get("content_ratings") or {},
        "poster_url": details.get("poster"),
        "poster_medium_url": details.get("posterMedium"),
        "poster_large_url": details.get("posterLarge"),
        "backdrop_url": details.get("backdrop"),
        "trailer_url": details.get("trailer"),
        "trailer_thumbnail_url": details.get("trailer_thumbnail"),
        "similar_titles": details.get("similar_titles") or [],
        "cast_crew": cast_crew,
        "sources": sources,
        "platforms": subscription_platforms,
        "poster_path": poster_path,
        "watchmode_metadata": details,
    }

  except requests.RequestException as error:
    return {"error": f"Watchmode request failed: {error}"}
  except (OSError, ValueError, TypeError) as error:
    return {"error": f"Could not process movie data: {error}"}


class _MovieLookupError(Exception):
  pass


@st.cache_data(ttl=3600, max_entries=256)
def _cached_fetch_movie_from_watchmode(movie_title):
  result = _fetch_movie_from_watchmode_uncached(movie_title)
  if "error" in result:
    raise _MovieLookupError(result["error"])
  return result


def fetch_movie_from_watchmode(movie_title):
  try:
    return _cached_fetch_movie_from_watchmode(movie_title)
  except _MovieLookupError as error:
    return {"error": str(error)}
