import os

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
WATCHMODE_API_KEY = os.getenv("WATCHMODE_API_KEY")

SAVE_DIRECTORY = "downloaded_posters"


def _fetch_movie_from_watchmode_uncached(movie_title):
  if not os.path.exists(SAVE_DIRECTORY):
    os.makedirs(SAVE_DIRECTORY)

  search_url = "https://api.watchmode.com/v1/search/"
  search_params = {
      "search_field": "name",
      "search_value": movie_title,
      "types": "movie",
  }

  try:
    response = requests.get(
        search_url,
        params=search_params,
        headers={"X-API-Key": WATCHMODE_API_KEY},
        timeout=5,
    )
    if response.status_code != 200:
      return {"error": "Failed to connect to search server."}

    data = response.json()
    if not isinstance(data, dict):
      return {"error": "Invalid data format from search API."}

    results = data.get("title_results", [])
    if not results or not isinstance(results, list):
      return {"error": f"No movie found matching '{movie_title}'."}

    movie_id = results[0].get("id")
    if not movie_id:
      return {"error": "Movie ID not found."}

    detail_url = (
        f"https://api.watchmode.com/v1/title/{movie_id}/details/"
        f"?apiKey={WATCHMODE_API_KEY}&append_to_response=sources"
    )
    detail_res = requests.get(detail_url, timeout=5)
    if detail_res.status_code != 200:
      return {"error": "Failed to fetch movie details."}

    details = detail_res.json()
    if not isinstance(details, dict):
      details = {}

    raw_title = details.get("name")
    if raw_title:
      title = str(raw_title)
    else:
      title = str(movie_title) if movie_title else "unknown_movie"

    safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-"))
    year = details.get("year", "N/A")
    rating = details.get("user_rating", "N/A")

    raw_sources = details.get("sources", [])
    platforms = []
    if isinstance(raw_sources, list):
      platforms = sorted(
          list(
              set(
                  src.get("name")
                  for src in raw_sources
                  if isinstance(src, dict) and src.get("type") == "sub"
              )
          )
      )

    poster_path = None
    poster_url = details.get("poster")
    if poster_url:
      try:
        img_response = requests.get(poster_url, timeout=5)
        if img_response.status_code == 200:
          file_path = os.path.join(SAVE_DIRECTORY, f"{safe_title}.jpg")
          with open(file_path, "wb") as f:
            f.write(img_response.content)
          poster_path = file_path
      except Exception:
        poster_path = None

    return {
        "title": title,
        "year": year,
        "rating": rating,
        "platforms": platforms,
        "poster_path": poster_path,
    }

  except Exception as e:
    return {"error": f"An unexpected error occurred: {str(e)}"}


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
