import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import api


class MovieApiTests(unittest.TestCase):
  def setUp(self):
    api._cached_fetch_movie_from_watchmode.clear()
    api.fetch_movie_news.clear()

  def test_fetch_movie_returns_details_and_saves_poster(self):
    search_response = Mock(
        status_code=200,
        json=Mock(return_value={"title_results": [{"id": 123}]}),
    )
    detail_response = Mock(
        status_code=200,
        json=Mock(
            return_value={
                "name": "Example Movie",
                "year": 2024,
                "user_rating": 8.2,
                "poster": "https://example.test/poster.jpg",
                "sources": [
                    {"type": "sub", "name": "Stream A"},
                    {"type": "sub", "name": "Stream A"},
                    {"type": "buy", "name": "Store B"},
                ],
            }
        ),
    )
    poster_response = Mock(status_code=200, content=b"poster bytes")

    with tempfile.TemporaryDirectory() as directory:
      with patch.object(api, "SAVE_DIRECTORY", directory), patch.object(
          api.requests, "get", side_effect=[search_response, detail_response, poster_response]
      ) as mock_get:
        result = api.fetch_movie_from_watchmode("Example Movie")
        cached_result = api.fetch_movie_from_watchmode("Example Movie")

      self.assertEqual(
          result,
          {
              "title": "Example Movie",
              "year": 2024,
              "rating": 8.2,
              "platforms": ["Stream A"],
              "poster_path": str(Path(directory) / "Example Movie.jpg"),
          },
      )
      self.assertEqual(
          Path(result["poster_path"]).read_bytes(),
          b"poster bytes",
      )
      self.assertEqual(cached_result, result)
      self.assertEqual(mock_get.call_count, 3)

  def test_fetch_movie_reports_no_match(self):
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

  def test_fetch_movie_news_returns_at_most_five_articles(self):
    articles = [
        {
            "title": f"Article {index}",
            "url": f"https://example.test/{index}",
            "source": {"name": "Film Desk"},
        }
        for index in range(7)
    ]
    response = Mock(
        status_code=200,
        json=Mock(return_value={"articles": articles}),
    )
    with patch.object(api.requests, "get", return_value=response) as mock_get:
      result = api.fetch_movie_news()
      cached_result = api.fetch_movie_news()

    self.assertEqual(len(result), 5)
    self.assertEqual(result[0], {
        "title": "Article 0",
        "url": "https://example.test/0",
        "source": "Film Desk",
    })
    self.assertEqual(cached_result, result)
    self.assertEqual(mock_get.call_count, 1)


if __name__ == "__main__":
  unittest.main()
