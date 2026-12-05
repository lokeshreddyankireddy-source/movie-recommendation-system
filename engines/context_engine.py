from datetime import datetime


def score_context(movie, now=None, last_finished_runtime=None):
  now = now or datetime.now()
  hour = now.hour
  genres = {
      str(genre).casefold()
      for genre in movie.get("genres", [])
      if isinstance(genre, str)
  }
  moods = {
      str(mood).casefold()
      for mood in movie.get("moods", [])
      if isinstance(mood, str)
  }
  title = movie.get("title") or "This title"
  runtime = movie.get("runtime") or movie.get("runtime_minutes")
  reasons = []
  score = 50

  if (hour >= 22 or hour < 5) and (
      "thriller" in genres or "horror" in genres or "dark" in moods
  ):
    score = max(score, 90)
    reasons.append("late-night context favors thriller, horror, or dark stories")

  is_feel_good = "feel-good" in moods or "family" in genres or "animation" in genres
  is_short = isinstance(runtime, (int, float)) and runtime < 150
  if now.weekday() == 6 and 12 <= hour < 18 and is_feel_good and is_short:
    score = max(score, 90)
    reasons.append("Sunday afternoon favors shorter feel-good titles")

  is_light = (
      "comedy" in genres
      or "feel-good" in moods
      or "light" in moods
  )
  if (
      isinstance(last_finished_runtime, (int, float))
      and last_finished_runtime >= 150
      and is_light
  ):
    score = max(score, 90)
    reasons.append("light content is favored after a long finished movie")

  if not reasons:
    reasons.append(f"{title} receives a neutral context score; no rule matched")
  return {
      "score": float(score),
      "explanation": "; ".join(reasons),
      "evidence": reasons,
  }
