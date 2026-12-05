import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api
import database
from streamlit.testing.v1 import AppTest


class MovieSearchAppTests(unittest.TestCase):
  def test_each_successful_search_saves_all_movie_metadata(self):
    movie_result = {
        "title": "Dune",
        "year": 2021,
        "rating": 8.0,
        "platforms": ["Stream A", "Stream B"],
        "poster_path": None,
    }

    with tempfile.TemporaryDirectory() as directory:
      db_path = str(Path(directory) / "test_movies.db")
      app_path = Path(__file__).resolve().parents[1] / "app.py"
      with patch.object(database, "DB_NAME", db_path), patch.object(
          api, "fetch_movie_from_watchmode", return_value=movie_result
      ), patch.object(api, "fetch_movie_news", return_value=[]):
        app = AppTest.from_file(str(app_path)).run()

        for _ in range(2):
          app.text_input[0].set_value("Dune")
          app.button[0].click().run()
          self.assertFalse(app.exception)

        searches = database.get_all_searches()

    self.assertEqual(len(searches), 2)
    self.assertTrue(
        all(
            row[:6]
            == (
                "Dune",
                "Dune",
                2021,
                8.0,
                ["Stream A", "Stream B"],
                None,
            )
            for row in searches
        )
    )


if __name__ == "__main__":
  unittest.main()
