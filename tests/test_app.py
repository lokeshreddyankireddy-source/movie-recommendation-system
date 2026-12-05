import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api
import database
import movie_service
from streamlit.testing.v1 import AppTest


class MovieSearchAppTests(unittest.TestCase):
  def test_admin_page_renders_on_its_registered_route(self):
    with tempfile.TemporaryDirectory() as directory:
      db_path = str(Path(directory) / "admin_movies.db")
      app_path = Path(__file__).resolve().parents[1] / "app.py"
      with patch.object(database, "DB_NAME", db_path):
        app = AppTest.from_file(str(app_path)).run(timeout=15)
        app.switch_page("pages/admin.py").run(timeout=15)

    self.assertFalse(app.exception)
    self.assertEqual(app.title[0].value, "Discovery Admin")

  def test_each_successful_search_saves_all_movie_metadata(self):
    movie_service.clear_memory_cache()
    api._cached_fetch_movie_from_watchmode.clear()
    movie_result = {
        "title": "Dune",
        "year": 2021,
        "rating": 8.0,
        "user_rating": 8.0,
        "critic_score": 91,
        "runtime_minutes": 155,
        "release_date": "2021-10-22",
        "genres": ["Adventure", "Science Fiction"],
        "genre_ids": [12, 878],
        "plot_overview": "An example plot.",
        "us_rating": "PG-13",
        "content_ratings": {"US": "PG-13"},
        "poster_url": None,
        "poster_medium_url": None,
        "poster_large_url": None,
        "backdrop_url": None,
        "trailer_url": None,
        "trailer_thumbnail_url": None,
        "similar_titles": [101],
        "cast_crew": [{"full_name": "Example Actor", "role": "Lead"}],
        "sources": [
            {"name": "Stream A", "type": "sub", "region": "US"}
        ],
        "platforms": ["Stream A", "Stream B"],
        "poster_path": None,
        "watchmode_metadata": {"title": "Dune", "user_rating": 8.0},
    }

    with tempfile.TemporaryDirectory() as directory:
      db_path = str(Path(directory) / "test_movies.db")
      app_path = Path(__file__).resolve().parents[1] / "app.py"
      with patch.object(database, "DB_NAME", db_path), patch.object(
          api, "fetch_movie_from_watchmode", return_value=movie_result
      ):
        app = AppTest.from_file(str(app_path)).run(timeout=15)

        for _ in range(2):
          app.text_input[0].set_value("Dune")
          app.button[0].click().run(timeout=15)
          self.assertFalse(app.exception)
          self.assertEqual(len(app.json), 0)

        searches = database.get_all_searches()

    self.assertEqual(len(searches), 2)
    self.assertTrue(
        all(
            row["query"] == "Dune"
            and row["title"] == "Dune"
            and row["genres"] == ["Adventure", "Science Fiction"]
            and row["cast_crew"] == movie_result["cast_crew"]
            and row["sources"] == movie_result["sources"]
            and row["watchmode_metadata"] == movie_result["watchmode_metadata"]
            for row in searches
        )
    )


if __name__ == "__main__":
  unittest.main()
