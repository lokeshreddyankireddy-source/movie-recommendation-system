import re


MOOD_TERMS = {
    "dark": ("dark", "bleak", "grim", "revenge", "disturbing", "violent"),
    "feel-good": (
        "feel-good", "feel good", "heartwarming", "uplifting", "hopeful",
        "inspiring", "joyful", "friendship",
    ),
    "slow-burn": (
        "slow burn", "slow-burn", "slowly unfolds", "gradual", "atmospheric",
        "patiently builds", "unhurried",
    ),
    "twist-heavy": (
        "plot twist", "twist", "shocking reveal", "unpredictable", "secret",
        "mystery",
    ),
}

ENDING_TERMS = {
    "happy": ("happy ending", "ends happily", "happily ever after"),
    "bittersweet": ("bittersweet", "bittersweet ending"),
    "tragic": ("tragic ending", "ends tragically", "tragedy"),
    "cliffhanger": ("cliffhanger", "ends abruptly", "to be continued"),
}

TROPES = (
    "chosen one",
    "found family",
    "revenge",
    "redemption",
    "time loop",
    "heist",
    "coming of age",
    "enemies to allies",
)

ACTION_TERMS = (
    "action", "battle", "fight", "chase", "explosion", "war", "combat",
    "mission", "attack", "weapon",
)
DIALOGUE_TERMS = (
    "dialogue", "conversation", "talk", "argument", "debate", "relationship",
    "interview", "negotiation",
)


def _contains(text, phrase):
  if " " in phrase or "-" in phrase:
    return phrase in text
  return re.search(r"\b" + re.escape(phrase) + r"\b", text) is not None


def _count_terms(text, terms):
  return sum(1 for term in terms if _contains(text, term))


def infer_features(movie):
  raw = movie.get("watchmode_metadata") or {}
  plot = movie.get("plot_overview") or raw.get("plot_overview") or ""
  genres = movie.get("genres") or raw.get("genre_names") or []
  genre_text = " ".join(genres) if isinstance(genres, list) else str(genres)
  text = f"{plot} {genre_text}".casefold()

  moods = []
  evidence = {"moods": {}, "ending_type": [], "tropes": []}
  for mood, terms in MOOD_TERMS.items():
    matches = [term for term in terms if _contains(text, term)]
    if matches:
      moods.append(mood)
      evidence["moods"][mood] = matches

  ending_type = None
  for ending, terms in ENDING_TERMS.items():
    matches = [term for term in terms if _contains(text, term)]
    if matches:
      ending_type = ending
      evidence["ending_type"] = matches
      break

  trope_matches = [trope for trope in TROPES if _contains(text, trope)]
  evidence["tropes"] = trope_matches

  protagonist_terms = (
      ("antihero", ("antihero", "morally ambiguous", "criminal protagonist")),
      ("detective", ("detective", "investigator", "police officer")),
      ("ensemble", ("ensemble", "group of friends", "team of")),
      ("survivor", ("survivor", "survival", "stranded")),
      ("hero", ("hero", "warrior", "saves the world")),
  )
  protagonist_type = None
  protagonist_evidence = []
  for label, terms in protagonist_terms:
    matches = [term for term in terms if _contains(text, term)]
    if matches:
      protagonist_type = label
      protagonist_evidence = matches
      break

  action_score = min(10, _count_terms(text, ACTION_TERMS))
  dialogue_score = min(10, _count_terms(text, DIALOGUE_TERMS))
  evidence["pacing_scores"] = {
      "action_terms": action_score,
      "dialogue_terms": dialogue_score,
  }
  evidence["protagonist_type"] = protagonist_evidence

  return {
      "moods": moods,
      "pacing_scores": {"action": action_score, "dialogue": dialogue_score},
      "story_dna": {
          "protagonist_type": protagonist_type,
          "ending_type": ending_type,
          "tropes": trope_matches,
      },
      "feature_evidence": evidence,
  }
