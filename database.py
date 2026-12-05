import json
import sqlite3
from contextlib import closing

DB_NAME = "movies.db"


def init_db():
  """Initializes the SQLite database and creates the searches table if it doesn't exist."""
  with closing(sqlite3.connect(DB_NAME)) as conn:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            query TEXT,
            title TEXT,
            year INTEGER,
            rating REAL,
            platforms TEXT NOT NULL DEFAULT '[]',
            poster_path TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(searches)").fetchall()
    }
    if "query" not in columns:
      conn.execute("ALTER TABLE searches ADD COLUMN query TEXT")
    if "platforms" not in columns:
      conn.execute(
          "ALTER TABLE searches ADD COLUMN platforms TEXT NOT NULL DEFAULT '[]'"
      )
    conn.commit()


def save_movie_to_db(
    title,
    year,
    rating,
    poster_path,
    platforms=None,
    query=None,
):
  """Saves a searched movie and its metadata into the SQLite database."""
  platforms_json = json.dumps(platforms or [])
  with closing(sqlite3.connect(DB_NAME)) as conn:
    conn.execute(
        """
        INSERT INTO searches (query, title, year, rating, platforms, poster_path)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (query, title, year, rating, platforms_json, poster_path),
    )
    conn.commit()


def get_all_searches():
  """Retrieves all past movie searches from the database."""
  with closing(sqlite3.connect(DB_NAME)) as conn:
    rows = conn.execute(
        """
        SELECT query, title, year, rating, platforms, poster_path, timestamp
        FROM searches
        ORDER BY id DESC
        """
    ).fetchall()
  return [
      (*row[:4], json.loads(row[4] or "[]"), *row[5:])
      for row in rows
  ]
