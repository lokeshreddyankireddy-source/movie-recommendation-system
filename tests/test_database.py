import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import database


class MovieDatabaseTests(unittest.TestCase):
  def test_saves_and_decodes_all_movie_metadata(self):
    metadata = {
        "plot_overview": "An example plot.",
        "runtime_minutes": 121,
        "release_date": "2024-01-02",
        "genres": ["Action", "Drama"],
        "genre_ids": [4, 7],
        "critic_score": 91,
        "us_rating": "PG-13",
        "content_ratings": {"US": "PG-13"},
        "poster_url": "https://example.test/poster.jpg",
        "poster_medium_url": "https://example.test/poster-medium.jpg",
        "poster_large_url": "https://example.test/poster-large.jpg",
        "backdrop_url": "https://example.test/backdrop.jpg",
        "trailer_url": "https://example.test/trailer",
        "trailer_thumbnail_url": "https://example.test/trailer-thumbnail.jpg",
        "similar_titles": [101, 202],
        "cast_crew": [{"full_name": "Example Actor", "role": "Lead"}],
        "sources": [{"name": "Stream A", "type": "sub", "region": "US"}],
        "platforms": ["Stream A"],
        "watchmode_metadata": {"title": "Example Movie", "user_rating": 8.2},
    }

    with tempfile.TemporaryDirectory() as directory:
      db_path = str(Path(directory) / "test_movies.db")
      with patch.object(database, "DB_NAME", db_path):
        database.init_db()
        database.save_movie_to_db(
            "Example Movie",
            2024,
            8.2,
            "downloaded_posters\\Example Movie.jpg",
            ["Stream A"],
            "Example query",
            metadata,
        )
        search = database.get_all_searches()[0]

    self.assertEqual(search["query"], "Example query")
    self.assertEqual(search["title"], "Example Movie")
    self.assertEqual(search["rating"], 8.2)
    for field, value in metadata.items():
      self.assertEqual(search[field], value)
    self.assertTrue(search["timestamp"])

  def test_init_db_migrates_existing_searches_table(self):
    with tempfile.TemporaryDirectory() as directory:
      db_path = str(Path(directory) / "legacy_movies.db")
      with closing(sqlite3.connect(db_path)) as conn:
        with conn:
          conn.execute("""
              CREATE TABLE searches (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  title TEXT,
                  year INTEGER,
                  rating REAL,
                  poster_path TEXT,
                  timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
              )
          """)
          conn.execute(
              "INSERT INTO searches (title, year, rating, poster_path) "
              "VALUES (?, ?, ?, ?)",
              ("Legacy Movie", 2019, 7.5, "legacy.jpg"),
          )

      with patch.object(database, "DB_NAME", db_path):
        database.init_db()
        search = database.get_all_searches()[0]

    self.assertIsNone(search["query"])
    self.assertEqual(search["title"], "Legacy Movie")
    self.assertEqual(search["genres"], [])
    self.assertEqual(search["sources"], [])


if __name__ == "__main__":
  unittest.main()
