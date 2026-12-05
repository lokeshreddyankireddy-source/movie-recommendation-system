import math
import re
from collections import Counter

from engines.content_engine import STOP_WORDS


def _query_terms(query):
  tokens = {
      token
      for token in re.findall(r"[a-z0-9]+", query.casefold())
      if len(token) > 2 and token not in STOP_WORDS
  }
  normalized = query.casefold()
  if "slow burn" in normalized or "slow-burn" in normalized:
    tokens.add("mood:slow-burn")
  if "bittersweet" in normalized:
    tokens.add("ending:bittersweet")
  if "feel good" in normalized or "feel-good" in normalized:
    tokens.add("mood:feel-good")
  if "twist" in normalized:
    tokens.add("mood:twist-heavy")
  return Counter(tokens)


def _movie_terms(movie):
  terms = Counter()
  for field in ("title", "plot", "plot_overview"):
    value = movie.get(field)
    if isinstance(value, str):
      terms.update(
          token for token in re.findall(r"[a-z0-9]+", value.casefold())
          if len(token) > 2 and token not in STOP_WORDS
      )
  for genre in movie.get("genres") or []:
    if isinstance(genre, str):
      terms[f"genre:{genre.casefold()}"] += 2
  for mood in movie.get("moods") or []:
    if isinstance(mood, str):
      terms[f"mood:{mood.casefold()}"] += 2
  story = movie.get("story_dna") or {}
  if story.get("ending_type"):
    terms[f"ending:{str(story['ending_type']).casefold()}"] += 2
  for trope in story.get("tropes") or []:
    if isinstance(trope, str):
      terms[f"trope:{trope.casefold()}"] += 2
  return terms


def semantic_search(query, movies, limit=10):
  query_terms = _query_terms(query)
  docs = [_movie_terms(movie) for movie in movies]
  document_frequency = Counter()
  for document in docs:
    document_frequency.update(document.keys())
  total = len(docs) + 1
  idf = {
      token: math.log((total + 1) / (frequency + 1)) + 1
      for token, frequency in document_frequency.items()
  }
  for token in query_terms:
    idf.setdefault(token, math.log(total + 1) + 1)

  query_vector = {token: count * idf[token] for token, count in query_terms.items()}
  query_norm = math.sqrt(sum(value * value for value in query_vector.values()))
  results = []
  for movie, document in zip(movies, docs):
    vector = {token: count * idf[token] for token, count in document.items()}
    shared = set(query_vector).intersection(vector)
    dot = sum(query_vector[token] * vector[token] for token in shared)
    norm = math.sqrt(sum(value * value for value in vector.values()))
    similarity = dot / (query_norm * norm) if query_norm and norm else 0
    matched = sorted(shared)
    results.append({
        "movie": movie,
        "score": round(similarity * 100, 2),
        "explanation": (
            "Matched query features: " + ", ".join(matched[:8])
            if matched else "No indexed plot, mood, genre, or story-DNA terms matched."
        ),
        "matched_terms": matched,
    })
  results.sort(key=lambda result: result["score"], reverse=True)
  return [result for result in results if result["score"] > 0][:limit]
