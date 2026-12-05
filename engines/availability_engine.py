from datetime import datetime, timedelta, timezone


def _parse_datetime(value):
  if not value:
    return None
  try:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
  except (AttributeError, TypeError, ValueError):
    return None
  return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def score_availability(movie, owned_platforms=None, now=None):
  now = now or datetime.now(timezone.utc)
  if now.tzinfo is None:
    now = now.replace(tzinfo=timezone.utc)
  owned = {platform.casefold() for platform in (owned_platforms or [])}
  sources = movie.get("sources") or []
  reasons = []
  score = 0

  if not sources:
    return {
        "score": 0.0,
        "explanation": "No current streaming availability is recorded.",
        "evidence": [],
    }

  names = {
      str(source.get("name", "")).casefold()
      for source in sources
      if isinstance(source, dict)
  }
  if names.intersection(owned):
    score += 35
    reasons.append("available on a platform you own (+35)")

  if any(
      str(source.get("type", "")).casefold() == "free"
      for source in sources if isinstance(source, dict)
  ):
    score += 30
    reasons.append("free to watch (+30)")

  if any(
      "4k" in str(source.get("format") or source.get("quality") or "").casefold()
      for source in sources if isinstance(source, dict)
  ):
    score += 20
    reasons.append("available in 4K (+20)")

  expiring_soon = False
  for source in sources:
    if not isinstance(source, dict):
      continue
    expires_at = _parse_datetime(source.get("expires_at"))
    if expires_at and now <= expires_at < now + timedelta(days=7):
      expiring_soon = True
      break
  if expiring_soon:
    score += 15
    reasons.append("availability expires within 7 days (+15)")

  if not reasons:
    reasons.append("streaming availability is listed, with no selected-platform or deal boost")
  return {
      "score": float(min(score, 100)),
      "explanation": "; ".join(reasons),
      "evidence": reasons,
  }
