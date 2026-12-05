import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import api
import database
import movie_service
import recommendations
from engines.availability_engine import score_availability
from engines.content_engine import score_content
from engines.context_engine import score_context
from engines.feature_extraction import infer_features
from engines.semantic_search import semantic_search


class V2DatabaseAndServiceTests(unittest.TestCase):
  def setUp(self):
    self.temp_directory = tempfile.TemporaryDirectory()
    self.database_patch = patch.object(
        database,
        "DB_NAME",
        str(Path(self.temp_directory.name) / "v2_test.db"),
    )
    self.database_patch.start()
    database.init_db()
    movie_service.clear_memory_cache()
    api._cached_fetch_movie_from_watchmode.clear()

  def tearDown(self):
    movie_service.clear_memory_cache()
    self.database_patch.stop()
    self.temp_directory.cleanup()

  def test_canonical_schema_contains_required_catalog_and_log_fields(self):
    expected_columns = {
        "movies": {
            "id", "title", "original_title", "year", "release_date", "runtime",
            "plot", "genres", "content_ratings", "ratings", "artwork_urls",
            "trailer_url", "cast", "crew", "created_at", "updated_at",
            "last_sources_refresh_at",
        },
        "search_logs": {"id", "movie_id", "search_query", "searched_at", "source"},
        "streaming_availability": {
            "id", "movie_id", "platform_name", "region", "type", "price",
            "quality", "web_url", "last_verified_at", "expires_at",
        },
        "movies_features": {
            "movie_id", "moods", "pacing_scores", "story_dna", "similar_ids",
        },
        "user_signals": {
            "id", "movie_id", "signal_type", "weight", "created_at",
        },
        "recommendations_log": {
            "id", "recommended_movie_id", "source_movie_id", "score_content",
            "score_availability", "score_context", "final_score",
            "breakdown_json", "served_at", "outcome",
        },
        "api_usage_log": {
            "id", "endpoint", "movie_id", "credit_cost", "status_code",
            "succeeded", "called_at",
        },
    }
    with closing(sqlite3.connect(database.DB_NAME)) as conn:
      for table, expected in expected_columns.items():
        actual = {
            row[1] for row in conn.execute(f"PRAGMA table_info({table})")
        }
        self.assertTrue(expected.issubset(actual), table)

  def test_migration_deduplicates_catalog_but_keeps_each_search(self):
    legacy_database = str(Path(self.temp_directory.name) / "legacy.db")
    details = {
        "id": 321,
        "title": "Example Feature",
        "year": 2024,
        "release_date": "2024-01-02",
        "runtime_minutes": 121,
        "plot_overview": "A story about a detective.",
        "genre_names": ["Drama"],
        "user_rating": 8.2,
        "sources": [{"name": "Stream A", "type": "sub", "region": "US"}],
    }
    with patch.object(database, "DB_NAME", legacy_database):
      with closing(sqlite3.connect(legacy_database)) as conn:
        with conn:
          conn.execute("""
              CREATE TABLE searches (
                  id INTEGER PRIMARY KEY,
                  title TEXT,
                  year INTEGER,
                  rating REAL,
                  poster_path TEXT,
                  timestamp TEXT,
                  query TEXT,
                  watchmode_metadata TEXT,
                  sources TEXT
              )
          """)
          for query, searched_at in (
              ("Example", "2024-01-02T00:00:00+00:00"),
              ("Example Feature", "2024-01-03T00:00:00+00:00"),
          ):
            conn.execute("""
                INSERT INTO searches (
                    title, year, rating, timestamp, query,
                    watchmode_metadata, sources
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                "Example Feature",
                2024,
                8.2,
                searched_at,
                query,
                json.dumps(details),
                json.dumps(details["sources"]),
            ))

      database.init_db()
      database.init_db()
      with closing(sqlite3.connect(legacy_database)) as conn:
        movie_count = conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
        search_count = conn.execute("SELECT COUNT(*) FROM search_logs").fetchone()[0]
        source_count = conn.execute(
            "SELECT COUNT(*) FROM streaming_availability"
        ).fetchone()[0]
      self.assertEqual(movie_count, 1)
      self.assertEqual(search_count, 2)
      self.assertEqual(source_count, 1)
      self.assertEqual(database.get_movie(321)["title"], "Example Feature")

  def test_cli_movies_without_watchmode_ids_are_preserved_unmapped(self):
    legacy_database = str(Path(self.temp_directory.name) / "legacy_cli.db")
    with patch.object(database, "DB_NAME", legacy_database):
      with closing(sqlite3.connect(legacy_database)) as conn:
        with conn:
          conn.execute("""
              CREATE TABLE movies (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  title TEXT,
                  genre TEXT,
                  rating REAL
              )
          """)
          conn.execute(
              "INSERT INTO movies (title, genre, rating) VALUES (?, ?, ?)",
              ("Legacy CLI Film", "Drama", 7.1),
          )

      database.init_db()
      self.assertEqual(database.get_all_movies(), [])
      legacy_search = database.get_all_searches()[0]
      self.assertEqual(legacy_search["title"], "Legacy CLI Film")
      self.assertEqual(legacy_search["source"], "migration")
      with closing(sqlite3.connect(legacy_database)) as conn:
        old_count = conn.execute(
            "SELECT COUNT(*) FROM legacy_movies_v1"
        ).fetchone()[0]
      self.assertEqual(old_count, 1)

  def test_fresh_catalog_hit_avoids_watchmode_and_logs_db_source(self):
    database.upsert_movie({
        "id": 100,
        "title": "Catalog Movie",
        "year": 2020,
        "genres": ["Drama"],
        "sources": [],
    })
    with patch.object(api, "fetch_movie_from_watchmode") as full_lookup, patch.object(
        api, "fetch_movie_sources"
    ) as sources_lookup:
      result = movie_service.search_movie("Catalog Movie")

    full_lookup.assert_not_called()
    sources_lookup.assert_not_called()
    self.assertEqual(result["lookup_source"], "db")
    self.assertEqual(database.get_all_searches()[0]["source"], "db")

  def test_stale_catalog_hit_refreshes_only_sources(self):
    database.upsert_movie({
        "id": 101,
        "title": "Stale Movie",
        "year": 2021,
        "genres": ["Thriller"],
        "sources": [],
    })
    with closing(sqlite3.connect(database.DB_NAME)) as conn:
      with conn:
        conn.execute(
            "UPDATE movies SET last_sources_refresh_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", 101),
        )
    new_sources = [{
        "name": "Stream B",
        "type": "sub",
        "region": "US",
        "web_url": "https://example.test/watch",
    }]
    with patch.object(api, "fetch_movie_from_watchmode") as full_lookup, patch.object(
        api, "fetch_movie_sources", return_value=new_sources
    ) as sources_lookup:
      result = movie_service.search_movie("Stale Movie")

    full_lookup.assert_not_called()
    sources_lookup.assert_called_once_with(101)
    self.assertEqual(result["lookup_source"], "api")
    self.assertEqual(result["sources"][0]["name"], "Stream B")
    self.assertTrue(database.sources_are_fresh(database.get_movie(101)))

  def test_popular_refresh_job_only_calls_sources_for_stale_titles(self):
    database.upsert_movie({
        "id": 105,
        "title": "Popular Film",
        "genres": ["Drama"],
        "sources": [],
    })
    database.record_search(105, "Popular Film", "api")
    with closing(sqlite3.connect(database.DB_NAME)) as conn:
      with conn:
        conn.execute(
            "UPDATE movies SET last_sources_refresh_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", 105),
        )
    with patch.object(
        api, "fetch_movie_sources", return_value=[]
    ) as sources_lookup, patch.object(api, "fetch_movie_from_watchmode") as full_lookup:
      result = movie_service.refresh_streaming_sources(50)

    self.assertEqual(result["refreshed"], [105])
    self.assertEqual(result["failed"], [])
    sources_lookup.assert_called_once_with(105)
    full_lookup.assert_not_called()

  def test_memory_cache_precedes_catalog_and_logs_cache_source(self):
    result = {
        "id": 102,
        "title": "Cached Movie",
        "year": 2022,
        "runtime_minutes": 110,
        "genres": ["Drama"],
        "sources": [],
        "watchmode_metadata": {"id": 102, "title": "Cached Movie"},
    }
    with patch.object(api, "fetch_movie_from_watchmode", return_value=result) as lookup:
      first = movie_service.search_movie("Cached Movie")
      second = movie_service.search_movie("Cached Movie")

    lookup.assert_called_once_with("Cached Movie")
    self.assertEqual(first["lookup_source"], "api")
    self.assertEqual(second["lookup_source"], "cache")
    self.assertEqual(
        [row["source"] for row in database.get_all_searches()],
        ["cache", "api"],
    )

  def test_failed_title_search_is_retained_for_analytics(self):
    with patch.object(
        api,
        "fetch_movie_from_watchmode",
        return_value={"error": "No movie found."},
    ):
      result = movie_service.search_movie("Missing Film")

    self.assertEqual(result["error"], "No movie found.")
    search = database.get_all_searches()[0]
    self.assertEqual(search["query"], "Missing Film")
    self.assertEqual(search["source"], "api")

  def test_recommendations_store_weighted_explanation_and_outcome(self):
    database.upsert_movie({
        "id": 103,
        "title": "Seed Film",
        "genres": ["Drama"],
        "plot_overview": "A detective investigates a mystery.",
        "sources": [],
    })
    database.upsert_movie({
        "id": 104,
        "title": "Candidate Film",
        "genres": ["Drama"],
        "plot_overview": "A detective uncovers a mystery.",
        "sources": [{"name": "Free Stream", "type": "free"}],
    })
    database.upsert_movie({
        "id": 105,
        "title": "Other Film",
        "genres": ["Action"],
        "plot_overview": "A space battle erupts.",
        "sources": [],
    })
    database.record_user_signal(103, "searched")

    results = recommendations.generate_recommendations(limit=1)
    recommended_movie_id = results[0]["movie"]["id"]
    with closing(sqlite3.connect(database.DB_NAME)) as conn:
      row = conn.execute("""
          SELECT final_score, breakdown_json, outcome
          FROM recommendations_log
          WHERE recommended_movie_id = ?
      """, (recommended_movie_id,)).fetchone()
      log_count = conn.execute(
          "SELECT COUNT(*) FROM recommendations_log"
      ).fetchone()[0]

    self.assertIn(recommended_movie_id, (104, 105))
    self.assertEqual(log_count, 1)
    expected_score = round(
        0.5 * results[0]["scores"]["content"]
        + 0.3 * results[0]["scores"]["availability"]
        + 0.2 * results[0]["scores"]["context"],
        2,
    )
    self.assertEqual(row[0], expected_score)
    self.assertIn("content", json.loads(row[1])["why"])
    database.record_user_signal(recommended_movie_id, "finished")
    with closing(sqlite3.connect(database.DB_NAME)) as conn:
      outcome = conn.execute(
          "SELECT outcome FROM recommendations_log WHERE recommended_movie_id = ?",
          (recommended_movie_id,),
      ).fetchone()[0]
    self.assertEqual(outcome, "finished")


class V2EngineTests(unittest.TestCase):
  def test_feature_inference_keeps_evidence_for_story_labels(self):
    features = infer_features({
        "plot_overview": (
            "A slow-burn, heartwarming journey reaches a bittersweet ending."
        ),
        "genres": ["Drama"],
    })

    self.assertEqual(set(features["moods"]), {"slow-burn", "feel-good"})
    self.assertEqual(features["story_dna"]["ending_type"], "bittersweet")
    self.assertIn("bittersweet", features["feature_evidence"]["ending_type"])

  def test_content_score_explains_genre_mood_and_director_overlap(self):
    source = {
        "id": 1,
        "genres": ["Drama"],
        "moods": ["dark"],
        "plot": "A detective seeks redemption after a murder.",
        "crew": [{"full_name": "A. Director", "role": "Director"}],
    }
    candidate = {
        "id": 2,
        "genres": ["Drama"],
        "moods": ["dark"],
        "plot": "A detective investigates a difficult case.",
        "crew": [{"full_name": "A. Director", "role": "Director"}],
    }
    result = score_content(source, candidate, [source, candidate])

    self.assertGreater(result["score"], 0)
    self.assertIn("shared genres", result["explanation"])
    self.assertIn("shared moods", result["explanation"])
    self.assertIn("shared director", result["explanation"])

  def test_availability_and_context_scores_apply_visible_rules(self):
    now = datetime(2026, 1, 4, 15, tzinfo=timezone.utc)
    availability = score_availability({
        "sources": [{
            "name": "Stream A",
            "type": "free",
            "format": "4K",
            "expires_at": "2026-01-08T00:00:00+00:00",
        }],
    }, owned_platforms=["Stream A"], now=now)
    context = score_context({
        "title": "Comfort Film",
        "genres": ["Comedy"],
        "moods": ["feel-good"],
        "runtime": 120,
    }, now=now, last_finished_runtime=180)

    self.assertEqual(availability["score"], 100)
    self.assertIn("expires within 7 days", availability["explanation"])
    self.assertEqual(context["score"], 90)
    self.assertIn("Sunday afternoon", context["explanation"])
    self.assertIn("after a long finished movie", context["explanation"])

  def test_semantic_search_matches_mood_and_story_dna_with_reason(self):
    movies = [
        {
            "id": 5,
            "title": "Interstellar",
            "plot": "A team travels through space to find a future for humanity.",
            "moods": ["slow-burn"],
            "story_dna": {"ending_type": "bittersweet", "tropes": ["sacrifice"]},
        },
        {
            "id": 6,
            "title": "Fast Action",
            "plot": "A fast chase with a race against time.",
            "moods": ["energetic"],
            "story_dna": {"ending_type": "happy", "tropes": []},
        },
    ]
    results = semantic_search(
        "slow burn movie with a bittersweet ending like Interstellar",
        movies,
    )

    self.assertEqual(results[0]["movie"]["title"], "Interstellar")
    self.assertIn("mood:slow-burn", results[0]["matched_terms"])
    self.assertIn("ending:bittersweet", results[0]["matched_terms"])
    self.assertIn("Matched query features", results[0]["explanation"])


if __name__ == "__main__":
  unittest.main()
