import math
import re
from collections import Counter


STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "into", "is", "it", "of", "on", "or", "that", "the", "their",
    "this", "to", "with",
}


def _strings(value):
  if isinstance(value, str):
    return [value]
  if isinstance(value, (list, tuple, set)):
    return [item for item in value if isinstance(item, str)]
  return []


def _people(value):
  people = []
  for person in value or []:
    if not isinstance(person, dict):
      continue
    name = person.get("full_name") or person.get("name")
    if name:
      people.append((str(name).casefold(), str(person.get("role") or "").casefold()))
  return people


def _feature_counts(movie):
  features = Counter()
  plot = movie.get("plot") or movie.get("plot_overview") or ""
  for token in re.findall(r"[a-z0-9]+", str(plot).casefold()):
    if len(token) > 2 and token not in STOP_WORDS:
      features[f"plot:{token}"] += 1

  for genre in _strings(movie.get("genres")):
    features[f"genre:{genre.casefold()}"] += 2
  for mood in _strings(movie.get("moods")):
    features[f"mood:{mood.casefold()}"] += 2

  pacing = movie.get("pacing_scores") or {}
  for key in ("action", "dialogue"):
    value = pacing.get(key)
    if isinstance(value, (int, float)):
      bucket = "high" if value >= 7 else "medium" if value >= 4 else "low"
      features[f"pacing:{key}:{bucket}"] += 1

  story = movie.get("story_dna") or {}
  for key in ("protagonist_type", "ending_type"):
    if story.get(key):
      features[f"story:{key}:{str(story[key]).casefold()}"] += 2
  for trope in _strings(story.get("tropes")):
    features[f"trope:{trope.casefold()}"] += 2

  for name, _ in _people(movie.get("cast")):
    features[f"cast:{name}"] += 2
  crew = _people(movie.get("crew"))
  for name, role in crew:
    if "director" in role:
      features[f"director:{name}"] += 3

  if not movie.get("cast") and not movie.get("crew"):
    for name, role in _people(movie.get("cast_crew")):
      features[f"cast:{name}"] += 2
      if "director" in role:
        features[f"director:{name}"] += 3
  return features


def _cosine(left, right, idf):
  left_vector = {key: value * idf[key] for key, value in left.items()}
  right_vector = {key: value * idf[key] for key, value in right.items()}
  shared = set(left_vector).intersection(right_vector)
  numerator = sum(left_vector[key] * right_vector[key] for key in shared)
  left_norm = math.sqrt(sum(value * value for value in left_vector.values()))
  right_norm = math.sqrt(sum(value * value for value in right_vector.values()))
  if not left_norm or not right_norm:
    return 0.0, shared
  return numerator / (left_norm * right_norm), shared


def score_content(source, candidate, catalog=None):
  catalog = catalog or [source, candidate]
  documents = [_feature_counts(movie) for movie in catalog]
  document_frequency = Counter()
  for document in documents:
    document_frequency.update(document.keys())
  count = len(documents)
  idf = {
      token: math.log((count + 1) / (frequency + 1)) + 1
      for token, frequency in document_frequency.items()
  }

  source_features = _feature_counts(source)
  candidate_features = _feature_counts(candidate)
  similarity, overlaps = _cosine(source_features, candidate_features, idf)
  score = round(similarity * 100, 2)

  candidate_id = candidate.get("id")
  similar_ids = {
      str(value)
      for value in (source.get("similar_ids") or source.get("similar_titles") or [])
  }
  similar_match = candidate_id is not None and str(candidate_id) in similar_ids
  if similar_match:
    score = min(100.0, round(score + 10, 2))

  groups = (
      ("genre", "shared genres"),
      ("mood", "shared moods"),
      ("cast", "shared cast"),
      ("director", "shared director"),
      ("story:", "shared story features"),
      ("trope", "shared story tropes"),
      ("plot:", "shared plot terms"),
  )
  evidence = []
  for prefix, label in groups:
    matches = sorted(token.split(":", 1)[-1] for token in overlaps if token.startswith(prefix))
    if matches:
      evidence.append(f"{label}: {', '.join(matches[:4])}")
  if similar_match:
    evidence.append("Watchmode lists this title as similar.")
  if not evidence:
    evidence.append("No strong shared content features were found.")
  return {"score": score, "explanation": "; ".join(evidence), "evidence": evidence}


def rank_by_content(source, candidates, limit=None):
  catalog = [source] + list(candidates)
  scored = [
      {
          "movie": candidate,
          **score_content(source, candidate, catalog),
      }
      for candidate in candidates
  ]
  scored.sort(key=lambda result: result["score"], reverse=True)
  return scored[:limit] if limit is not None else scored
