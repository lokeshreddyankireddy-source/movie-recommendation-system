import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class MovieDatabaseTests(unittest.TestCase):
  def test_initializes_saves_and_returns_searches_newest_first(self):
    with tempfile.TemporaryDirectory() as directory:
      db_path = str(Path(directory) / "test_movies.db")
      with patch.object(database, "DB_NAME", db_path):
        database.init_db()
        database.save_movie_to_db("First Movie", 2020, 7.1, "first.jpg")
        database.save_movie_to_db("Second Movie", 2024, 8.4, "second.jpg")
        searches = database.get_all_searches()

    self.assertEqual([row[:4] for row in searches], [
        ("Second Movie", 2024, 8.4, "second.jpg"),
        ("First Movie", 2020, 7.1, "first.jpg"),
    ])
    self.assertTrue(all(row[4] for row in searches))


if __name__ == "__main__":
  unittest.main()
