import database
from engines.availability_engine import score_availability
from engines.content_engine import score_content
from engines.context_engine import score_context


WEIGHTS = {
    "content": 0.5,
    "availability": 0.3,
    "context": 0.2,
}


def generate_recommendations(limit=10, owned_platforms=None, now=None):
  movies = database.get_all_movies()
  source = database.get_recommendation_seed()
  if source is None or not movies:
    return []

  last_finished_runtime = database.get_recent_finished_runtime()
  ranked = []
  for candidate in movies:
    if candidate["id"] == source["id"]:
      continue
    content = score_content(source, candidate, movies)
    availability = score_availability(candidate, owned_platforms, now)
    context = score_context(candidate, now, last_finished_runtime)
    final_score = round(
        WEIGHTS["content"] * content["score"]
        + WEIGHTS["availability"] * availability["score"]
        + WEIGHTS["context"] * context["score"],
        2,
    )
    breakdown = {
        "formula": "0.5 * content + 0.3 * availability + 0.2 * context",
        "weights": WEIGHTS,
        "source_movie": {"id": source["id"], "title": source["title"]},
        "scores": {
            "content": content["score"],
            "availability": availability["score"],
            "context": context["score"],
            "final": final_score,
        },
        "why": {
            "content": content["explanation"],
            "availability": availability["explanation"],
            "context": context["explanation"],
        },
        "evidence": {
            "content": content["evidence"],
            "availability": availability["evidence"],
            "context": context["evidence"],
        },
    }
    ranked.append({
        "movie": candidate,
        "scores": breakdown["scores"],
        "breakdown": breakdown,
    })

  ranked.sort(
      key=lambda item: item["scores"]["final"],
      reverse=True,
  )
  selected = ranked[:limit]
  for recommendation in selected:
    breakdown = recommendation["breakdown"]
    recommendation["recommendation_id"] = database.log_recommendation(
        recommendation["movie"]["id"],
        source["id"],
        breakdown["scores"]["content"],
        breakdown["scores"]["availability"],
        breakdown["scores"]["context"],
        breakdown["scores"]["final"],
        breakdown,
    )
  return selected
