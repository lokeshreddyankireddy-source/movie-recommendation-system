import json
import sqlite3
from contextlib import closing

DB_NAME = "movies.db"

JSON_FIELDS = (
    "platforms",
    "genres",
    "genre_ids",
    "content_ratings",
    "similar_titles",
    "cast_crew",
    "sources",
    "watchmode_metadata",
)

SEARCH_COLUMNS = (
    "query",
    "title",
    "year",
    "rating",
    "poster_path",
    "timestamp",
    *JSON_FIELDS[:1],
    "plot_overview",
    "runtime_minutes",
    "release_date",
    *JSON_FIELDS[1:3],
    "critic_score",
    "us_rating",
    *JSON_FIELDS[3:],
    "poster_url",
    "poster_medium_url",
    "poster_large_url",
    "backdrop_url",
    "trailer_url",
    "trailer_thumbnail_url",
)

SCHEMA_ADDITIONS = {
    "query": "TEXT",
    "platforms": "TEXT NOT NULL DEFAULT '[]'",
    "plot_overview": "TEXT",
    "runtime_minutes": "INTEGER",
    "release_date": "TEXT",
    "genres": "TEXT NOT NULL DEFAULT '[]'",
    "genre_ids": "TEXT NOT NULL DEFAULT '[]'",
    "critic_score": "REAL",
    "us_rating": "TEXT",
    "content_ratings": "TEXT NOT NULL DEFAULT '{}'",
    "poster_url": "TEXT",
    "poster_medium_url": "TEXT",
    "poster_large_url": "TEXT",
    "backdrop_url": "TEXT",
    "trailer_url": "TEXT",
    "trailer_thumbnail_url": "TEXT",
    "similar_titles": "TEXT NOT NULL DEFAULT '[]'",
    "cast_crew": "TEXT NOT NULL DEFAULT '[]'",
    "sources": "TEXT NOT NULL DEFAULT '[]'",
    "watchmode_metadata": "TEXT NOT NULL DEFAULT '{}'",
}


def init_db():
  """Creates or upgrades the searches table for the stored Watchmode metadata."""
  with closing(sqlite3.connect(DB_NAME)) as conn:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            query TEXT,
            title TEXT,
            year INTEGER,
            rating REAL,
            poster_path TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(searches)").fetchall()
    }
    for column, definition in SCHEMA_ADDITIONS.items():
      if column not in columns:
        conn.execute(
            f"ALTER TABLE searches ADD COLUMN {column} {definition}"
        )
    conn.commit()


def save_movie_to_db(
    title,
    year,
    rating,
    poster_path,
    platforms=None,
    query=None,
    metadata=None,
):
  """Saves a movie search and its Watchmode metadata."""
  metadata = metadata or {}
  json_values = {
      "platforms": platforms or metadata.get("platforms") or [],
      "genres": metadata.get("genres") or [],
      "genre_ids": metadata.get("genre_ids") or [],
      "content_ratings": metadata.get("content_ratings") or {},
      "similar_titles": metadata.get("similar_titles") or [],
      "cast_crew": metadata.get("cast_crew") or [],
      "sources": metadata.get("sources") or [],
      "watchmode_metadata": metadata.get("watchmode_metadata") or {},
  }
  values = {
      "query": query,
      "title": title,
      "year": year,
      "rating": rating,
      "poster_path": poster_path,
      "platforms": json.dumps(json_values["platforms"]),
      "plot_overview": metadata.get("plot_overview"),
      "runtime_minutes": metadata.get("runtime_minutes"),
      "release_date": metadata.get("release_date"),
      "genres": json.dumps(json_values["genres"]),
      "genre_ids": json.dumps(json_values["genre_ids"]),
      "critic_score": metadata.get("critic_score"),
      "us_rating": metadata.get("us_rating"),
      "content_ratings": json.dumps(json_values["content_ratings"]),
      "poster_url": metadata.get("poster_url"),
      "poster_medium_url": metadata.get("poster_medium_url"),
      "poster_large_url": metadata.get("poster_large_url"),
      "backdrop_url": metadata.get("backdrop_url"),
      "trailer_url": metadata.get("trailer_url"),
      "trailer_thumbnail_url": metadata.get("trailer_thumbnail_url"),
      "similar_titles": json.dumps(json_values["similar_titles"]),
      "cast_crew": json.dumps(json_values["cast_crew"]),
      "sources": json.dumps(json_values["sources"]),
      "watchmode_metadata": json.dumps(json_values["watchmode_metadata"]),
  }
  columns = tuple(values)
  placeholders = ", ".join("?" for _ in columns)
  with closing(sqlite3.connect(DB_NAME)) as conn:
    conn.execute(
        f"INSERT INTO searches ({', '.join(columns)}) "
        f"VALUES ({placeholders})",
        tuple(values[column] for column in columns),
    )
    conn.commit()


def get_all_searches():
  """Retrieves past movie searches with JSON metadata decoded."""
  with closing(sqlite3.connect(DB_NAME)) as conn:
    cursor = conn.execute(
        f"SELECT {', '.join(SEARCH_COLUMNS)} FROM searches ORDER BY id DESC"
    )
    column_names = [column[0] for column in cursor.description]
    rows = cursor.fetchall()

  searches = []
  for row in rows:
    search = dict(zip(column_names, row))
    for field in JSON_FIELDS:
      default = {} if field == "content_ratings" or field == "watchmode_metadata" else []
      search[field] = json.loads(search[field] or json.dumps(default))
    searches.append(search)
  return searches
