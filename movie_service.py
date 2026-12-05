import copy
import threading
import time

import api
import database
from engines.feature_extraction import infer_features


MEMORY_CACHE_TTL_SECONDS = 3600
MEMORY_CACHE_MAX_ENTRIES = 256
_memory_cache = {}
_memory_cache_lock = threading.RLock()


def _copy_result(result, source):
  value = copy.deepcopy(result)
  value["lookup_source"] = source
  return value


def _get_memory_cache(query):
  key = query.casefold().strip()
  now = time.monotonic()
  with _memory_cache_lock:
    entry = _memory_cache.get(key)
    if not entry:
      return None
    expires_at, result = entry
    if expires_at <= now:
      _memory_cache.pop(key, None)
      return None
    return copy.deepcopy(result)


def _set_memory_cache(query, result):
  key = query.casefold().strip()
  value = copy.deepcopy(result)
  value.pop("lookup_source", None)
  with _memory_cache_lock:
    _memory_cache[key] = (time.monotonic() + MEMORY_CACHE_TTL_SECONDS, value)
    if len(_memory_cache) > MEMORY_CACHE_MAX_ENTRIES:
      oldest_key = min(_memory_cache, key=lambda item: _memory_cache[item][0])
      _memory_cache.pop(oldest_key, None)


def clear_memory_cache():
  with _memory_cache_lock:
    _memory_cache.clear()


def _invalidate_movie_cache(movie_id):
  with _memory_cache_lock:
    keys = [
        key
        for key, (_, result) in _memory_cache.items()
        if result.get("id") == movie_id
    ]
    for key in keys:
      _memory_cache.pop(key, None)


def _movie_to_result(movie):
  ratings = movie.get("ratings") or {}
  artwork = movie.get("artwork_urls") or {}
  cast_crew = []
  for person in movie.get("cast") or []:
    if isinstance(person, dict):
      cast_crew.append(dict(person, type=person.get("type") or "Cast"))
  for person in movie.get("crew") or []:
    if isinstance(person, dict):
      cast_crew.append(dict(person, type=person.get("type") or "Crew"))
  similar_ids = movie.get("similar_ids") or []
  return {
      "id": movie["id"],
      "title": movie["title"],
      "original_title": movie.get("original_title"),
      "year": movie.get("year") or "N/A",
      "plot_overview": movie.get("plot"),
      "runtime_minutes": movie.get("runtime"),
      "release_date": movie.get("release_date"),
      "genres": movie.get("genres") or [],
      "genre_ids": [],
      "user_rating": ratings.get("user"),
      "rating": ratings.get("user") if ratings.get("user") is not None else "N/A",
      "critic_score": ratings.get("critic"),
      "us_rating": ratings.get("content"),
      "content_ratings": movie.get("content_ratings") or {},
      "ratings": ratings,
      "poster_url": artwork.get("poster"),
      "poster_medium_url": artwork.get("poster_medium"),
      "poster_large_url": artwork.get("poster_large"),
      "backdrop_url": artwork.get("backdrop"),
      "artwork_urls": artwork,
      "trailer_url": movie.get("trailer_url"),
      "trailer_thumbnail_url": None,
      "similar_titles": similar_ids,
      "cast_crew": cast_crew,
      "sources": movie.get("sources") or [],
      "platforms": movie.get("platforms") or [],
      "poster_path": artwork.get("local_poster_path"),
      "moods": movie.get("moods") or [],
      "pacing_scores": movie.get("pacing_scores") or {},
      "story_dna": movie.get("story_dna") or {},
      "feature_evidence": movie.get("feature_evidence") or {},
      "last_sources_refresh_at": movie.get("last_sources_refresh_at"),
      "watchmode_metadata": {
          "id": movie["id"],
          "title": movie["title"],
          "plot_overview": movie.get("plot"),
          "similar_titles": similar_ids,
      },
  }


def search_movie(query):
  normalized_query = str(query or "").strip()
  if not normalized_query:
    return {"error": "Please enter a movie title."}

  cached = _get_memory_cache(normalized_query)
  if cached is not None and (
      not cached.get("id") or database.sources_are_fresh(cached)
  ):
    movie_id = cached.get("id")
    database.record_search(
        movie_id,
        normalized_query,
        "cache",
        cached if movie_id is None else None,
    )
    return _copy_result(cached, "cache")

  movie = database.get_movie_for_query(normalized_query)
  if movie is not None:
    if database.sources_are_fresh(movie):
      result = _movie_to_result(movie)
      database.record_search(movie["id"], normalized_query, "db")
      _set_memory_cache(normalized_query, result)
      return _copy_result(result, "db")

    try:
      sources = api.fetch_movie_sources(movie["id"])
    except api.WatchmodeApiError as error:
      database.record_search(
          movie["id"],
          normalized_query,
          "api",
      )
      return {"error": str(error)}
    database.update_streaming_availability(movie["id"], sources)
    refreshed_movie = database.get_movie(movie["id"])
    result = _movie_to_result(refreshed_movie)
    database.record_search(movie["id"], normalized_query, "api")
    _set_memory_cache(normalized_query, result)
    return _copy_result(result, "api")

  result = api.fetch_movie_from_watchmode(normalized_query)
  if "error" in result:
    database.record_search(
        None,
        normalized_query,
        api.get_last_lookup_source(),
    )
    return result
  result.update(infer_features(result))
  movie_id = database.upsert_movie(result)
  source = api.get_last_lookup_source()
  database.record_search(
      movie_id,
      normalized_query,
      source,
      result if movie_id is None else None,
  )
  result["id"] = movie_id
  if movie_id is not None:
    stored_movie = database.get_movie(movie_id)
    result["last_sources_refresh_at"] = stored_movie["last_sources_refresh_at"]
  _set_memory_cache(normalized_query, result)
  return _copy_result(result, source)


def refresh_movie_sources(movie_id):
  try:
    sources = api.fetch_movie_sources(movie_id)
  except api.WatchmodeApiError as error:
    return {"error": str(error)}
  refreshed_at = database.update_streaming_availability(movie_id, sources)
  _invalidate_movie_cache(movie_id)
  return {
      "movie": database.get_movie(movie_id),
      "refreshed_at": refreshed_at,
      "source_count": len(sources),
  }


def refresh_streaming_sources(limit=50):
  popular_movies = database.get_top_searched_movies(limit)
  refreshed = []
  skipped = []
  failed = []
  for movie in popular_movies:
    if database.sources_are_fresh(movie):
      skipped.append(movie["id"])
      continue
    result = refresh_movie_sources(movie["id"])
    if "error" in result:
      failed.append({"movie_id": movie["id"], "error": result["error"]})
    else:
      refreshed.append(movie["id"])
  return {
      "refreshed": refreshed,
      "skipped": skipped,
      "failed": failed,
  }
