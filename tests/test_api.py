import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import api
import database


class MovieApiTests(unittest.TestCase):
  def setUp(self):
    api._cached_fetch_movie_from_watchmode.clear()
    self.temp_directory = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp_directory.cleanup)
    self.database_patch = patch.object(
        database,
        "DB_NAME",
        str(Path(self.temp_directory.name) / "api_usage.db"),
    )
    self.database_patch.start()
    self.addCleanup(self.database_patch.stop)
    database.init_db()

  def test_fetch_movie_returns_full_metadata_and_caches_it(self):
    cast = [
        {
            "person_id": 1,
            "type": "Cast",
            "full_name": "Example Actor",
            "role": "Lead",
            "episode_count": None,
            "order": 1,
        },
        {
            "person_id": 2,
            "type": "Crew",
            "full_name": "Example Director",
            "role": "Director",
            "episode_count": None,
            "order": None,
        },
    ]
    sources = [
        {
            "source_id": 1,
            "name": "Stream A",
            "type": "sub",
            "region": "US",
            "web_url": "https://example.test/stream-a",
        },
        {
            "source_id": 2,
            "name": "Store B",
            "type": "buy",
            "region": "US",
            "web_url": "https://example.test/store-b",
        },
    ]
    details = {
        "title": "Example Movie",
        "year": 2024,
        "plot_overview": "An example plot.",
        "runtime_minutes": 121,
        "release_date": "2024-01-02",
        "genres": [4, 7],
        "genre_names": ["Action", "Drama"],
        "user_rating": 8.2,
        "critic_score": 91,
        "us_rating": "PG-13",
        "content_ratings": {"US": "PG-13"},
        "poster": "https://example.test/poster.jpg",
        "posterMedium": "https://example.test/poster-medium.jpg",
        "posterLarge": "https://example.test/poster-large.jpg",
        "backdrop": "https://example.test/backdrop.jpg",
        "trailer": "https://example.test/trailer",
        "trailer_thumbnail": "https://example.test/trailer-thumbnail.jpg",
        "similar_titles": [101, 202],
        "cast": cast,
        "sources": sources,
    }
    search_response = Mock(
        status_code=200,
        json=Mock(return_value={"title_results": [{"id": 123}]}),
    )
    detail_response = Mock(status_code=200, json=Mock(return_value=details))
    poster_response = Mock(status_code=200, content=b"poster bytes")

    with tempfile.TemporaryDirectory() as directory:
      with patch.object(api, "SAVE_DIRECTORY", directory), patch.object(
          api, "WATCHMODE_API_KEY", "test-key"
      ), patch.object(
          api.requests,
          "get",
          side_effect=[search_response, detail_response, poster_response],
      ) as mock_get:
        result = api.fetch_movie_from_watchmode("Example Movie")
        cached_result = api.fetch_movie_from_watchmode("Example Movie")

      self.assertEqual(result["title"], "Example Movie")
      self.assertEqual(result["plot_overview"], "An example plot.")
      self.assertEqual(result["runtime_minutes"], 121)
      self.assertEqual(result["release_date"], "2024-01-02")
      self.assertEqual(result["genres"], ["Action", "Drama"])
      self.assertEqual(result["genre_ids"], [4, 7])
      self.assertEqual(result["user_rating"], 8.2)
      self.assertEqual(result["critic_score"], 91)
      self.assertEqual(result["us_rating"], "PG-13")
      self.assertEqual(result["content_ratings"], {"US": "PG-13"})
      self.assertEqual(result["backdrop_url"], details["backdrop"])
      self.assertEqual(result["trailer_url"], details["trailer"])
      self.assertEqual(result["similar_titles"], [101, 202])
      self.assertEqual(result["cast_crew"], cast)
      self.assertEqual(result["sources"], sources)
      self.assertEqual(result["platforms"], ["Stream A"])
      self.assertEqual(result["watchmode_metadata"], details)
      self.assertEqual(
          Path(result["poster_path"]).read_bytes(),
          b"poster bytes",
      )
      self.assertEqual(cached_result, result)
      self.assertEqual(mock_get.call_count, 3)
      self.assertEqual(api.get_last_lookup_source(), "cache")
      self.assertEqual(database.get_api_usage_summary()["credits"], 4)
      self.assertEqual(
          mock_get.call_args_list[1],
          call(
              "https://api.watchmode.com/v1/title/123/details/",
              params={"append_to_response": "sources,cast-crew"},
              headers={"X-API-Key": "test-key"},
              timeout=5,
          ),
      )

  def test_fetch_movie_reports_no_match_without_caching_error(self):
    response = Mock(
        status_code=200,
        json=Mock(return_value={"title_results": []}),
    )
    with patch.object(api.requests, "get", return_value=response) as mock_get:
      result = api.fetch_movie_from_watchmode("Missing Movie")
      second_result = api.fetch_movie_from_watchmode("Missing Movie")

    self.assertEqual(result, {"error": "No movie found matching 'Missing Movie'."})
    self.assertEqual(second_result, result)
    self.assertEqual(mock_get.call_count, 2)

  def test_sources_refresh_uses_one_credit_and_logs_its_endpoint(self):
    sources = [{"name": "Stream A", "type": "sub", "region": "US"}]
    with patch.object(
        api.requests,
        "get",
        return_value=Mock(status_code=200, json=Mock(return_value=sources)),
    ) as mock_get:
      result = api.fetch_movie_sources(123)

    self.assertEqual(result, sources)
    self.assertIn("/title/123/sources/", mock_get.call_args.args[0])
    summary = database.get_api_usage_summary()
    self.assertEqual(summary["call_count"], 1)
    self.assertEqual(summary["credits"], 1)


if __name__ == "__main__":
  unittest.main()
