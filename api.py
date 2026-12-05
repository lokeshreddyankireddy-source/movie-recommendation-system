import copy
import os
import threading
import time

import requests
from dotenv import load_dotenv

import database

load_dotenv()
WATCHMODE_API_KEY = os.getenv("WATCHMODE_API_KEY")

SAVE_DIRECTORY = "downloaded_posters"
FETCH_CACHE_TTL_SECONDS = 3600
DETAILS_CREDIT_COST = 3

_fetch_cache = {}
_fetch_cache_lock = threading.RLock()
_last_lookup = threading.local()


class WatchmodeApiError(Exception):
  pass


class _MovieLookupError(Exception):
  pass


def _record_api_call(endpoint, credit_cost, status_code, movie_id=None):
  successful = status_code is not None and 200 <= status_code < 300
  database.record_api_call(
      endpoint,
      credit_cost if successful else 0,
      status_code,
      movie_id,
  )


def _request_json(url, params, endpoint, credit_cost, movie_id=None):
  try:
    response = requests.get(
        url,
        params=params,
        headers={"X-API-Key": WATCHMODE_API_KEY},
        timeout=5,
    )
  except requests.RequestException as error:
    _record_api_call(endpoint, 0, None, movie_id)
    raise WatchmodeApiError(f"Watchmode request failed: {error}") from error
  _record_api_call(endpoint, credit_cost, response.status_code, movie_id)
  return response


def _response_json(response, message):
  try:
    return response.json()
  except (TypeError, ValueError) as error:
    raise WatchmodeApiError(message) from error


def search_title(movie_title):
  response = _request_json(
      "https://api.watchmode.com/v1/search/",
      {
          "search_field": "name",
          "search_value": movie_title,
          "types": "movie",
      },
      "search",
      1,
  )
  if response.status_code != 200:
    raise WatchmodeApiError("Failed to connect to search server.")
  search_data = _response_json(response, "Invalid data format from search API.")
  if not isinstance(search_data, dict):
    raise WatchmodeApiError("Invalid data format from search API.")
  results = search_data.get("title_results")
  if not isinstance(results, list):
    raise WatchmodeApiError("Invalid movie result list from search API.")
  if not results:
    raise WatchmodeApiError(f"No movie found matching '{movie_title}'.")
  if not isinstance(results[0], dict):
    raise WatchmodeApiError("Invalid movie result from search API.")
  movie_id = results[0].get("id")
  if not movie_id:
    raise WatchmodeApiError("Movie ID not found.")
  return movie_id


def fetch_title_details(movie_id):
  response = _request_json(
      f"https://api.watchmode.com/v1/title/{movie_id}/details/",
      {"append_to_response": "sources,cast-crew"},
      "details",
      DETAILS_CREDIT_COST,
      movie_id,
  )
  if response.status_code != 200:
    raise WatchmodeApiError("Failed to fetch movie details.")
  details = _response_json(response, "Invalid data format from movie details API.")
  if not isinstance(details, dict):
    raise WatchmodeApiError("Invalid data format from movie details API.")
  return details


def fetch_movie_sources(movie_id):
  response = _request_json(
      f"https://api.watchmode.com/v1/title/{movie_id}/sources/",
      {},
      "sources",
      1,
      movie_id,
  )
  if response.status_code != 200:
    raise WatchmodeApiError("Failed to fetch streaming sources.")
  data = _response_json(response, "Invalid data format from streaming sources API.")
  if isinstance(data, dict):
    data = data.get("sources", data.get("title_sources"))
  if not isinstance(data, list):
    raise WatchmodeApiError("Invalid data format from streaming sources API.")
  return data


def _fetch_movie_from_watchmode_uncached(movie_title):
  try:
    os.makedirs(SAVE_DIRECTORY, exist_ok=True)
    movie_id = search_title(movie_title)
    details = fetch_title_details(movie_id)

    title = details.get("title") or details.get("name") or movie_title or "unknown_movie"
    safe_title = "".join(
        character
        for character in str(title)
        if character.isalnum() or character in (" ", "_", "-")
    )
    sources = details.get("sources")
    if not isinstance(sources, list):
      sources = []
    cast_crew = details.get("cast")
    if not isinstance(cast_crew, list):
      cast_crew = []

    subscription_platforms = sorted({
        source["name"]
        for source in sources
        if isinstance(source, dict)
        and source.get("type") == "sub"
        and isinstance(source.get("name"), str)
    })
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
        "id": movie_id,
        "title": title,
        "original_title": details.get("original_title"),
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
        "ratings": {
            "user": details.get("user_rating"),
            "critic": details.get("critic_score"),
            "content": details.get("us_rating"),
        },
        "poster_url": details.get("poster"),
        "poster_medium_url": details.get("posterMedium"),
        "poster_large_url": details.get("posterLarge"),
        "backdrop_url": details.get("backdrop"),
        "artwork_urls": {
            "poster": details.get("poster"),
            "poster_medium": details.get("posterMedium"),
            "poster_large": details.get("posterLarge"),
            "backdrop": details.get("backdrop"),
        },
        "trailer_url": details.get("trailer"),
        "trailer_thumbnail_url": details.get("trailer_thumbnail"),
        "similar_titles": details.get("similar_titles") or [],
        "cast_crew": cast_crew,
        "sources": sources,
        "platforms": subscription_platforms,
        "poster_path": poster_path,
        "watchmode_metadata": details,
    }
  except WatchmodeApiError as error:
    return {"error": str(error)}
  except requests.RequestException as error:
    return {"error": f"Watchmode request failed: {error}"}
  except (OSError, ValueError, TypeError) as error:
    return {"error": f"Could not process movie data: {error}"}


def _clear_fetch_cache():
  with _fetch_cache_lock:
    _fetch_cache.clear()
  _last_lookup.source = "api"


def _cached_fetch_movie_from_watchmode(movie_title):
  key = str(movie_title).strip().casefold()
  now = time.monotonic()
  with _fetch_cache_lock:
    cached = _fetch_cache.get(key)
    if cached and cached[0] > now:
      _last_lookup.source = "cache"
      return copy.deepcopy(cached[1])
    _fetch_cache.pop(key, None)

  _last_lookup.source = "api"
  result = _fetch_movie_from_watchmode_uncached(movie_title)
  if "error" in result:
    raise _MovieLookupError(result["error"])
  with _fetch_cache_lock:
    _fetch_cache[key] = (time.monotonic() + FETCH_CACHE_TTL_SECONDS, result)
    if len(_fetch_cache) > 256:
      oldest_key = min(_fetch_cache, key=lambda item: _fetch_cache[item][0])
      _fetch_cache.pop(oldest_key, None)
  _last_lookup.source = "api"
  return copy.deepcopy(result)


_cached_fetch_movie_from_watchmode.clear = _clear_fetch_cache


def get_last_lookup_source():
  return getattr(_last_lookup, "source", "api")


def fetch_movie_from_watchmode(movie_title):
  try:
    return _cached_fetch_movie_from_watchmode(movie_title)
  except _MovieLookupError as error:
    return {"error": str(error)}
