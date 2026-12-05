import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

DB_NAME = "movies.db"
SOURCE_TTL = timedelta(hours=24)
SIGNAL_WEIGHTS = {
    "searched": 1.0,
    "clicked": 2.0,
    "trailer_watched": 3.0,
    "watchlisted": 4.0,
    "finished": 5.0,
    "skipped": -2.0,
}

def _now():
  return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _decode_json(value, default):
  if value is None:
    return default
  if isinstance(value, (dict, list)):
    return value
  try:
    return json.loads(value)
  except (TypeError, ValueError):
    return default


def _json(value, default):
  return json.dumps(default if value is None else value, ensure_ascii=False)


@contextmanager
def _connection():
  conn = sqlite3.connect(DB_NAME, timeout=10)
  conn.row_factory = sqlite3.Row
  conn.execute("PRAGMA foreign_keys = ON")
  try:
    yield conn
    conn.commit()
  except Exception:
    conn.rollback()
    raise
  finally:
    conn.close()


def _table_names(conn):
  return {
      row["name"]
      for row in conn.execute(
          "SELECT name FROM sqlite_master WHERE type = 'table'"
      ).fetchall()
  }


def _columns(conn, table_name):
  return {
      row["name"]
      for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
  }


def _create_schema(conn):
  conn.execute("""
      CREATE TABLE IF NOT EXISTS schema_migrations (
          version TEXT PRIMARY KEY,
          applied_at TEXT NOT NULL
      )
  """)
  conn.execute("""
      CREATE TABLE IF NOT EXISTS movies (
          id INTEGER PRIMARY KEY,
          title TEXT NOT NULL,
          original_title TEXT,
          year INTEGER,
          release_date TEXT,
          runtime INTEGER,
          plot TEXT,
          genres TEXT NOT NULL DEFAULT '[]',
          content_ratings TEXT NOT NULL DEFAULT '{}',
          ratings TEXT NOT NULL DEFAULT '{}',
          artwork_urls TEXT NOT NULL DEFAULT '{}',
          trailer_url TEXT,
          cast TEXT NOT NULL DEFAULT '[]',
          crew TEXT NOT NULL DEFAULT '[]',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          last_sources_refresh_at TEXT
      )
  """)
  conn.execute("""
      CREATE TABLE IF NOT EXISTS search_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          movie_id INTEGER REFERENCES movies(id) ON DELETE SET NULL,
          search_query TEXT,
          searched_at TEXT NOT NULL,
          source TEXT NOT NULL,
          legacy_snapshot_json TEXT NOT NULL DEFAULT '{}'
      )
  """)
  conn.execute("""
      CREATE TABLE IF NOT EXISTS streaming_availability (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
          platform_name TEXT NOT NULL,
          region TEXT,
          type TEXT,
          price REAL,
          quality TEXT,
          web_url TEXT,
          last_verified_at TEXT NOT NULL,
          expires_at TEXT,
          UNIQUE (movie_id, platform_name, region, type, web_url)
      )
  """)
  conn.execute("""
      CREATE TABLE IF NOT EXISTS movies_features (
          movie_id INTEGER PRIMARY KEY REFERENCES movies(id) ON DELETE CASCADE,
          moods TEXT NOT NULL DEFAULT '[]',
          pacing_scores TEXT NOT NULL DEFAULT '{"action": null, "dialogue": null}',
          story_dna TEXT NOT NULL DEFAULT
              '{"protagonist_type": null, "ending_type": null, "tropes": []}',
          similar_ids TEXT NOT NULL DEFAULT '[]',
          evidence_json TEXT NOT NULL DEFAULT '{}',
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
      )
  """)
  conn.execute("""
      CREATE TABLE IF NOT EXISTS user_signals (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
          signal_type TEXT NOT NULL CHECK (
              signal_type IN (
                  'searched', 'clicked', 'trailer_watched',
                  'watchlisted', 'finished', 'skipped'
              )
          ),
          weight REAL NOT NULL,
          created_at TEXT NOT NULL
      )
  """)
  conn.execute("""
      CREATE TABLE IF NOT EXISTS recommendations_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          recommended_movie_id INTEGER NOT NULL REFERENCES movies(id),
          source_movie_id INTEGER REFERENCES movies(id),
          score_content REAL NOT NULL,
          score_availability REAL NOT NULL,
          score_context REAL NOT NULL,
          final_score REAL NOT NULL,
          breakdown_json TEXT NOT NULL,
          served_at TEXT NOT NULL,
          outcome TEXT
      )
  """)
  conn.execute("""
      CREATE TABLE IF NOT EXISTS api_usage_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          endpoint TEXT NOT NULL,
          movie_id INTEGER,
          credit_cost REAL NOT NULL,
          status_code INTEGER,
          succeeded INTEGER NOT NULL,
          called_at TEXT NOT NULL
      )
  """)
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_search_logs_movie_time "
      "ON search_logs(movie_id, searched_at)"
  )
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_search_logs_query "
      "ON search_logs(search_query COLLATE NOCASE)"
  )
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_streaming_movie_expiry "
      "ON streaming_availability(movie_id, expires_at)"
  )
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_user_signals_movie_time "
      "ON user_signals(movie_id, created_at)"
  )
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_recommendations_served "
      "ON recommendations_log(served_at)"
  )
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_api_usage_called "
      "ON api_usage_log(called_at)"
  )


def _source_values(sources, verified_at):
  for source in sources or []:
    if not isinstance(source, dict) or not source.get("name"):
      continue
    yield (
        source["name"],
        source.get("region"),
        source.get("type"),
        source.get("price"),
        source.get("format") or source.get("quality"),
        source.get("web_url"),
        source.get("last_verified_at") or verified_at,
        source.get("expires_at"),
    )


def _features_from_metadata(metadata):
  raw = metadata.get("watchmode_metadata") or {}
  return {
      "moods": metadata.get("moods") or [],
      "pacing_scores": metadata.get("pacing_scores")
      or {"action": None, "dialogue": None},
      "story_dna": metadata.get("story_dna")
      or {"protagonist_type": None, "ending_type": None, "tropes": []},
      "similar_ids": metadata.get("similar_titles")
      or raw.get("similar_titles")
      or [],
      "evidence_json": metadata.get("feature_evidence") or {},
  }


def _upsert_movie(conn, metadata, sources_verified_at=None):
  raw = metadata.get("watchmode_metadata") or {}
  movie_id = metadata.get("id") or metadata.get("movie_id") or raw.get("id")
  try:
    movie_id = int(movie_id)
  except (TypeError, ValueError):
    return None

  title = metadata.get("title") or raw.get("title") or raw.get("name")
  if not title:
    return None

  cast_crew = metadata.get("cast_crew") or raw.get("cast") or []
  cast = metadata.get("cast") or [
      person for person in cast_crew
      if isinstance(person, dict) and str(person.get("type", "")).casefold() == "cast"
  ]
  crew = metadata.get("crew") or [
      person for person in cast_crew
      if isinstance(person, dict) and str(person.get("type", "")).casefold() == "crew"
  ]
  genres = metadata.get("genres") or raw.get("genre_names") or []
  content_ratings = metadata.get("content_ratings") or raw.get("content_ratings") or {}
  ratings = metadata.get("ratings") or {
      "user": metadata.get("user_rating", raw.get("user_rating")),
      "critic": metadata.get("critic_score", raw.get("critic_score")),
      "us_content": metadata.get("us_rating", raw.get("us_rating")),
  }
  artwork_urls = metadata.get("artwork_urls") or {
      "poster": metadata.get("poster_url", raw.get("poster")),
      "poster_medium": metadata.get("poster_medium_url", raw.get("posterMedium")),
      "poster_large": metadata.get("poster_large_url", raw.get("posterLarge")),
      "backdrop": metadata.get("backdrop_url", raw.get("backdrop")),
      "local_poster_path": metadata.get("poster_path"),
  }
  runtime = metadata.get("runtime_minutes", raw.get("runtime_minutes"))
  movie_values = (
      movie_id,
      str(title),
      metadata.get("original_title") or raw.get("original_title"),
      metadata.get("year", raw.get("year")),
      metadata.get("release_date", raw.get("release_date")),
      runtime,
      metadata.get("plot_overview") or raw.get("plot_overview"),
      _json(genres, []),
      _json(content_ratings, {}),
      _json(ratings, {}),
      _json(artwork_urls, {}),
      metadata.get("trailer_url", raw.get("trailer")),
      _json(cast, []),
      _json(crew, []),
      sources_verified_at,
  )
  conn.execute("""
      INSERT INTO movies (
          id, title, original_title, year, release_date, runtime, plot,
          genres, content_ratings, ratings, artwork_urls, trailer_url,
          cast, crew, last_sources_refresh_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(id) DO UPDATE SET
          title = excluded.title,
          original_title = COALESCE(excluded.original_title, movies.original_title),
          year = COALESCE(excluded.year, movies.year),
          release_date = COALESCE(excluded.release_date, movies.release_date),
          runtime = COALESCE(excluded.runtime, movies.runtime),
          plot = COALESCE(excluded.plot, movies.plot),
          genres = CASE WHEN excluded.genres = '[]' THEN movies.genres
                        ELSE excluded.genres END,
          content_ratings = CASE WHEN excluded.content_ratings = '{}'
                                 THEN movies.content_ratings
                                 ELSE excluded.content_ratings END,
          ratings = CASE WHEN excluded.ratings = '{}' THEN movies.ratings
                         ELSE excluded.ratings END,
          artwork_urls = CASE WHEN excluded.artwork_urls = '{}'
                              THEN movies.artwork_urls
                              ELSE excluded.artwork_urls END,
          trailer_url = COALESCE(excluded.trailer_url, movies.trailer_url),
          cast = CASE WHEN excluded.cast = '[]' THEN movies.cast
                      ELSE excluded.cast END,
          crew = CASE WHEN excluded.crew = '[]' THEN movies.crew
                      ELSE excluded.crew END,
          last_sources_refresh_at = COALESCE(
              excluded.last_sources_refresh_at,
              movies.last_sources_refresh_at
          ),
          updated_at = CURRENT_TIMESTAMP
  """, movie_values)

  features = _features_from_metadata(metadata)
  conn.execute("""
      INSERT INTO movies_features (
          movie_id, moods, pacing_scores, story_dna, similar_ids, evidence_json,
          updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
      ON CONFLICT(movie_id) DO UPDATE SET
          moods = CASE WHEN excluded.moods = '[]'
                       THEN movies_features.moods ELSE excluded.moods END,
          pacing_scores = CASE
              WHEN excluded.pacing_scores = '{"action": null, "dialogue": null}'
              THEN movies_features.pacing_scores
              ELSE excluded.pacing_scores END,
          story_dna = CASE
              WHEN excluded.story_dna =
                  '{"protagonist_type": null, "ending_type": null, "tropes": []}'
              THEN movies_features.story_dna
              ELSE excluded.story_dna END,
          similar_ids = CASE WHEN excluded.similar_ids = '[]'
                             THEN movies_features.similar_ids
                             ELSE excluded.similar_ids END,
          evidence_json = CASE WHEN excluded.evidence_json = '{}'
                               THEN movies_features.evidence_json
                               ELSE excluded.evidence_json END,
          updated_at = CURRENT_TIMESTAMP
  """, (
      movie_id,
      _json(features["moods"], []),
      _json(features["pacing_scores"], {"action": None, "dialogue": None}),
      _json(
          features["story_dna"],
          {"protagonist_type": None, "ending_type": None, "tropes": []},
      ),
      _json(features["similar_ids"], []),
      _json(features["evidence_json"], {}),
  ))

  sources = metadata.get("sources")
  if sources is not None:
    verified_at = sources_verified_at or _now()
    _replace_sources(conn, movie_id, sources, verified_at)
    if sources_verified_at is None:
      conn.execute(
          "UPDATE movies SET last_sources_refresh_at = ? WHERE id = ?",
          (verified_at, movie_id),
      )
  return movie_id


def _replace_sources(conn, movie_id, sources, verified_at):
  conn.execute("DELETE FROM streaming_availability WHERE movie_id = ?", (movie_id,))
  conn.executemany("""
      INSERT OR IGNORE INTO streaming_availability (
          movie_id, platform_name, region, type, price, quality, web_url,
          last_verified_at, expires_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
  """, (
      (movie_id, *values)
      for values in _source_values(sources, verified_at)
  ))


def _migrate_legacy_table(conn, table_name):
  rows = conn.execute(f"SELECT * FROM {table_name} ORDER BY id").fetchall()
  for sqlite_row in rows:
    row = dict(sqlite_row)
    raw_metadata = _decode_json(
        row.get("watchmode_metadata")
        or row.get("metadata_json")
        or row.get("metadata"),
        {},
    )
    if not isinstance(raw_metadata, dict):
      raw_metadata = {}

    source_snapshot_present = (
        row.get("sources") is not None or "sources" in raw_metadata
    )
    sources = _decode_json(row.get("sources"), raw_metadata.get("sources") or [])
    if not isinstance(sources, list):
      sources = []
    title = row.get("title") or raw_metadata.get("title") or raw_metadata.get("name")
    searched_at = row.get("timestamp") or _now()
    query = row.get("query") or row.get("search_query")
    movie_data = dict(raw_metadata)
    movie_data.update({
        "id": raw_metadata.get("id") or row.get("watchmode_id"),
        "title": title,
        "year": row.get("year") or raw_metadata.get("year"),
        "rating": row.get("rating") or raw_metadata.get("user_rating"),
        "poster_path": row.get("poster_path"),
        "genres": _decode_json(
            row.get("genres"),
            raw_metadata.get("genre_names")
            or ([row.get("genre")] if row.get("genre") else []),
        ),
        "content_ratings": _decode_json(
            row.get("content_ratings"), raw_metadata.get("content_ratings") or {}
        ),
        "cast_crew": _decode_json(
            row.get("cast_crew"), raw_metadata.get("cast") or []
        ),
        "similar_titles": _decode_json(
            row.get("similar_titles"), raw_metadata.get("similar_titles") or []
        ),
        "watchmode_metadata": raw_metadata,
    })
    if source_snapshot_present:
      movie_data["sources"] = sources
    if movie_data.get("id"):
      from engines.feature_extraction import infer_features

      movie_data.update(infer_features(movie_data))
    movie_id = _upsert_movie(
        conn,
        movie_data,
        sources_verified_at=searched_at if source_snapshot_present else None,
    )
    snapshot = {
        "title": title,
        "year": movie_data.get("year"),
        "rating": movie_data.get("rating"),
        "poster_path": row.get("poster_path"),
        "metadata": movie_data,
    }
    conn.execute("""
        INSERT INTO search_logs (
            movie_id, search_query, searched_at, source, legacy_snapshot_json
        ) VALUES (?, ?, ?, 'migration', ?)
    """, (movie_id, query, str(searched_at), _json(snapshot, {})))


def init_db():
  """Creates the canonical catalog and imports legacy search data once."""
  with _connection() as conn:
    tables = _table_names(conn)
    if "movies" in tables:
      movie_columns = _columns(conn, "movies")
      if "original_title" not in movie_columns and "legacy_movies_v1" not in tables:
        conn.execute("ALTER TABLE movies RENAME TO legacy_movies_v1")

    _create_schema(conn)
    migrated = conn.execute(
        "SELECT 1 FROM schema_migrations WHERE version = 'canonical_catalog_v2'"
    ).fetchone()
    if not migrated:
      existing_tables = _table_names(conn)
      for table_name in ("searches", "legacy_movies_v1"):
        if table_name in existing_tables:
          _migrate_legacy_table(conn, table_name)
      conn.execute(
          "INSERT INTO schema_migrations (version, applied_at) "
          "VALUES ('canonical_catalog_v2', ?)",
          (_now(),),
      )


def _decode_movie(row, sources=None, features=None):
  if row is None:
    return None
  movie = dict(row)
  if features is not None:
    features = dict(features)
  for field in ("genres", "content_ratings", "ratings", "artwork_urls", "cast", "crew"):
    default = {} if field in ("content_ratings", "ratings", "artwork_urls") else []
    movie[field] = _decode_json(movie.get(field), default)
  movie["sources"] = sources or []
  movie["platforms"] = sorted({
      source["name"]
      for source in movie["sources"]
      if source.get("type") == "sub" and source.get("name")
  })
  if features is None:
    features = {}
  movie["moods"] = _decode_json(features.get("moods"), [])
  movie["pacing_scores"] = _decode_json(
      features.get("pacing_scores"), {"action": None, "dialogue": None}
  )
  movie["story_dna"] = _decode_json(
      features.get("story_dna"),
      {"protagonist_type": None, "ending_type": None, "tropes": []},
  )
  movie["similar_ids"] = _decode_json(
      features.get("similar_ids"), _decode_json(movie.get("watchmode_metadata"), {}).get(
          "similar_titles", []
      )
  )
  movie["feature_evidence"] = _decode_json(features.get("evidence_json"), {})
  return movie


def get_movie(movie_id):
  with _connection() as conn:
    row = conn.execute("SELECT * FROM movies WHERE id = ?", (movie_id,)).fetchone()
    if row is None:
      return None
    sources = [
        {
            "name": item["platform_name"],
            "region": item["region"],
            "type": item["type"],
            "price": item["price"],
            "format": item["quality"],
            "quality": item["quality"],
            "web_url": item["web_url"],
            "last_verified_at": item["last_verified_at"],
            "expires_at": item["expires_at"],
        }
        for item in conn.execute(
            "SELECT * FROM streaming_availability WHERE movie_id = ?",
            (movie_id,),
        ).fetchall()
    ]
    features = conn.execute(
        "SELECT * FROM movies_features WHERE movie_id = ?", (movie_id,)
    ).fetchone()
  return _decode_movie(row, sources, features)


def get_movie_for_query(query):
  with _connection() as conn:
    row = conn.execute("""
        SELECT m.*
        FROM movies AS m
        WHERE lower(trim(m.title)) = lower(trim(?))
           OR EXISTS (
               SELECT 1 FROM search_logs AS s
               WHERE s.movie_id = m.id
                 AND lower(trim(s.search_query)) = lower(trim(?))
           )
        ORDER BY m.updated_at DESC
        LIMIT 1
    """, (query, query)).fetchone()
  return get_movie(row["id"]) if row else None


def get_all_movies():
  with _connection() as conn:
    ids = conn.execute("SELECT id FROM movies ORDER BY title").fetchall()
  return [get_movie(row["id"]) for row in ids]


def sources_are_fresh(movie):
  value = movie.get("last_sources_refresh_at") if movie else None
  if not value:
    return False
  try:
    refreshed_at = datetime.fromisoformat(value)
  except (TypeError, ValueError):
    return False
  if refreshed_at.tzinfo is None:
    refreshed_at = refreshed_at.replace(tzinfo=timezone.utc)
  now = datetime.now(timezone.utc)
  if now - refreshed_at >= SOURCE_TTL:
    return False
  for source in movie.get("sources") or []:
    value = source.get("expires_at") if isinstance(source, dict) else None
    if not value:
      continue
    try:
      expires_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
      return False
    if expires_at.tzinfo is None:
      expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
      return False
  return True


def record_search(movie_id, search_query, source, snapshot=None):
  with _connection() as conn:
    conn.execute("""
        INSERT INTO search_logs (
            movie_id, search_query, searched_at, source, legacy_snapshot_json
        ) VALUES (?, ?, ?, ?, ?)
    """, (movie_id, search_query, _now(), source, _json(snapshot or {}, {})))
    if movie_id is not None:
      conn.execute("""
          INSERT INTO user_signals (movie_id, signal_type, weight, created_at)
          VALUES (?, 'searched', ?, ?)
      """, (movie_id, SIGNAL_WEIGHTS["searched"], _now()))


def update_streaming_availability(movie_id, sources):
  verified_at = _now()
  with _connection() as conn:
    _replace_sources(conn, movie_id, sources, verified_at)
    conn.execute(
        "UPDATE movies SET last_sources_refresh_at = ?, "
        "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (verified_at, movie_id),
    )
  return verified_at


def upsert_movie(metadata, features=None):
  movie_data = dict(metadata)
  if features:
    movie_data.update(features)
  with _connection() as conn:
    return _upsert_movie(conn, movie_data)


def get_top_searched_movies(limit=50):
  with _connection() as conn:
    rows = conn.execute("""
        SELECT m.id, COUNT(s.id) AS search_count
        FROM movies AS m
        JOIN search_logs AS s ON s.movie_id = m.id
        GROUP BY m.id
        ORDER BY search_count DESC, MAX(s.searched_at) DESC
        LIMIT ?
    """, (limit,)).fetchall()
  return [
      dict(get_movie(row["id"]), search_count=row["search_count"])
      for row in rows
  ]


def get_all_searches():
  """Compatibility view over search_logs for the previous app and its tests."""
  with _connection() as conn:
    rows = conn.execute("""
        SELECT s.*, m.*
        FROM search_logs AS s
        LEFT JOIN movies AS m ON m.id = s.movie_id
        ORDER BY s.id DESC
    """).fetchall()
  searches = []
  for row in rows:
    snapshot = _decode_json(row["legacy_snapshot_json"], {})
    metadata = snapshot.get("metadata") or snapshot
    search = dict(metadata)
    ratings = _decode_json(row["ratings"], {})
    search.update({
        "query": row["search_query"],
        "title": row["title"] or snapshot.get("title") or metadata.get("title"),
        "year": row["year"] or snapshot.get("year") or metadata.get("year"),
        "rating": (
            metadata.get("rating")
            or snapshot.get("rating")
            or ratings.get("user")
        ),
        "poster_path": (
            snapshot.get("poster_path")
            or metadata.get("poster_path")
            or _decode_json(row["artwork_urls"], {}).get("local_poster_path")
        ),
        "timestamp": row["searched_at"],
        "genres": _decode_json(row["genres"], metadata.get("genres") or []),
        "genre_ids": _decode_json(metadata.get("genre_ids"), []),
        "platforms": _decode_json(metadata.get("platforms"), []),
        "content_ratings": _decode_json(
            row["content_ratings"], metadata.get("content_ratings") or {}
        ),
        "sources": _decode_json(metadata.get("sources"), []),
        "cast_crew": _decode_json(metadata.get("cast_crew"), []),
        "watchmode_metadata": _decode_json(
            metadata.get("watchmode_metadata"), metadata
        ),
        "source": row["source"],
    })
    searches.append(search)
  return searches


def save_movie_to_db(
    title,
    year,
    rating,
    poster_path,
    platforms=None,
    query=None,
    metadata=None,
):
  """Backward-compatible helper; new code uses upsert_movie and record_search."""
  movie = dict(metadata or {})
  movie.update({
      "title": title,
      "year": year,
      "rating": rating,
      "poster_path": poster_path,
      "platforms": platforms or movie.get("platforms") or [],
  })
  movie_id = upsert_movie(movie)
  record_search(
      movie_id,
      query or title,
      "api",
      movie if movie_id is None else None,
  )


def record_api_call(endpoint, credit_cost, status_code, movie_id=None):
  with _connection() as conn:
    conn.execute("""
        INSERT INTO api_usage_log (
            endpoint, movie_id, credit_cost, status_code, succeeded, called_at
        ) VALUES (?, ?, ?, ?, ?, ?)
    """, (
        endpoint,
        movie_id,
        credit_cost,
        status_code,
        int(status_code is not None and 200 <= status_code < 300),
        _now(),
    ))


def get_api_usage_summary():
  with _connection() as conn:
    row = conn.execute("""
        SELECT COUNT(*) AS call_count,
               COALESCE(SUM(credit_cost), 0) AS credits,
               SUM(CASE WHEN succeeded = 0 THEN 1 ELSE 0 END) AS failures
        FROM api_usage_log
    """).fetchone()
    sources = conn.execute("""
        SELECT source, COUNT(*) AS count
        FROM search_logs
        GROUP BY source
    """).fetchall()
  return {
      "call_count": row["call_count"],
      "credits": row["credits"],
      "failures": row["failures"] or 0,
      "search_sources": {item["source"]: item["count"] for item in sources},
  }


def get_search_analytics(limit=20):
  with _connection() as conn:
    return [
        dict(row)
        for row in conn.execute("""
            SELECT COALESCE(m.title, s.search_query) AS title,
                   s.movie_id,
                   COUNT(*) AS search_count,
                   MAX(s.searched_at) AS last_searched_at
            FROM search_logs AS s
            LEFT JOIN movies AS m ON m.id = s.movie_id
            GROUP BY s.movie_id, lower(s.search_query)
            ORDER BY search_count DESC, last_searched_at DESC
            LIMIT ?
        """, (limit,)).fetchall()
    ]


def record_user_signal(movie_id, signal_type, weight=None):
  if signal_type not in SIGNAL_WEIGHTS:
    raise ValueError(f"Unsupported signal type: {signal_type}")
  with _connection() as conn:
    conn.execute("""
        INSERT INTO user_signals (movie_id, signal_type, weight, created_at)
        VALUES (?, ?, ?, ?)
    """, (movie_id, signal_type, weight if weight is not None else SIGNAL_WEIGHTS[signal_type], _now()))
    if signal_type in ("finished", "skipped"):
      conn.execute("""
          UPDATE recommendations_log
          SET outcome = ?
          WHERE id = (
              SELECT id FROM recommendations_log
              WHERE recommended_movie_id = ? AND outcome IS NULL
              ORDER BY served_at DESC LIMIT 1
          )
      """, (signal_type, movie_id))


def get_recommendation_seed():
  with _connection() as conn:
    row = conn.execute("""
        SELECT m.id
        FROM user_signals AS u
        JOIN movies AS m ON m.id = u.movie_id
        WHERE u.signal_type IN ('clicked', 'trailer_watched', 'watchlisted',
                                'finished', 'searched')
        ORDER BY u.weight DESC, u.created_at DESC
        LIMIT 1
    """).fetchone()
    if row is None:
      row = conn.execute("""
          SELECT movie_id FROM search_logs
          WHERE movie_id IS NOT NULL
          GROUP BY movie_id
          ORDER BY COUNT(*) DESC, MAX(searched_at) DESC
          LIMIT 1
      """).fetchone()
  return get_movie(row["id"] if "id" in row.keys() else row["movie_id"]) if row else None


def get_recent_finished_runtime():
  with _connection() as conn:
    row = conn.execute("""
        SELECT m.runtime
        FROM user_signals AS u
        JOIN movies AS m ON m.id = u.movie_id
        WHERE u.signal_type = 'finished'
        ORDER BY u.created_at DESC
        LIMIT 1
    """).fetchone()
  return row["runtime"] if row else None


def log_recommendation(
    recommended_movie_id,
    source_movie_id,
    score_content,
    score_availability,
    score_context,
    final_score,
    breakdown,
):
  with _connection() as conn:
    cursor = conn.execute("""
        INSERT INTO recommendations_log (
            recommended_movie_id, source_movie_id, score_content,
            score_availability, score_context, final_score, breakdown_json,
            served_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        recommended_movie_id,
        source_movie_id,
        score_content,
        score_availability,
        score_context,
        final_score,
        _json(breakdown, {}),
        _now(),
    ))
    return cursor.lastrowid


def get_recommendation_log(recommendation_id):
  with _connection() as conn:
    row = conn.execute(
        "SELECT * FROM recommendations_log WHERE id = ?",
        (recommendation_id,),
    ).fetchone()
  if row is None:
    raise LookupError(f"Recommendation log entry {recommendation_id} was not found.")
  recommendation = dict(row)
  recommendation["breakdown"] = _decode_json(
      recommendation.pop("breakdown_json"), {}
  )
  return recommendation


def get_signal_conversion_stats():
  with _connection() as conn:
    rows = conn.execute("""
        SELECT signal.signal_type,
               COUNT(*) AS signal_count,
               SUM(CASE WHEN EXISTS (
                   SELECT 1 FROM user_signals AS finished
                   WHERE finished.movie_id = signal.movie_id
                     AND finished.signal_type = 'finished'
                     AND finished.created_at >= signal.created_at
                     AND finished.created_at <= datetime(signal.created_at, '+30 days')
               ) THEN 1 ELSE 0 END) AS finished_count
        FROM user_signals AS signal
        WHERE signal.signal_type != 'finished'
        GROUP BY signal.signal_type
        ORDER BY signal_count DESC
    """).fetchall()
  return [dict(row) for row in rows]


def count_freshness_stale_movies():
  with _connection() as conn:
    return conn.execute("""
        SELECT COUNT(*) AS count FROM movies AS m
        WHERE last_sources_refresh_at IS NULL
           OR datetime(last_sources_refresh_at) < datetime('now', '-24 hours')
           OR EXISTS (
               SELECT 1 FROM streaming_availability AS a
               WHERE a.movie_id = m.id
                 AND a.expires_at IS NOT NULL
                 AND datetime(a.expires_at) <= datetime('now')
           )
    """).fetchone()["count"]
