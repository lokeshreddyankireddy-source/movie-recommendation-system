import tempfile
import unittest
from pathlib import Path
import sqlite3
from contextlib import closing
from unittest.mock import patch

import database


class MovieDatabaseTests(unittest.TestCase):
  def test_initializes_saves_and_returns_searches_newest_first(self):
    with tempfile.TemporaryDirectory() as directory:
      db_path = str(Path(directory) / "test_movies.db")
      with patch.object(database, "DB_NAME", db_path):
        database.init_db()
        database.save_movie_to_db(
            "First Movie", 2020, 7.1, "first.jpg", ["Stream A"], "First query"
        )
        database.save_movie_to_db(
            "Second Movie", 2024, 8.4, "second.jpg", ["Stream B"], "Second query"
        )
        searches = database.get_all_searches()

    self.assertEqual(
        [row[:6] for row in searches],
        [
            ("Second query", "Second Movie", 2024, 8.4, ["Stream B"], "second.jpg"),
            ("First query", "First Movie", 2020, 7.1, ["Stream A"], "first.jpg"),
        ],
    )
    self.assertTrue(all(row[6] for row in searches))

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
        searches = database.get_all_searches()

    self.assertEqual(searches[0][:6], (
        None, "Legacy Movie", 2019, 7.5, [], "legacy.jpg"
    ))


if __name__ == "__main__":
  unittest.main()
