import sqlite3

import streamlit as st

from api import fetch_movie_from_watchmode
import database

st.set_page_config(page_title="CineVerse Hub", page_icon="🎬", layout="centered")
database.init_db()

st.title("🎬 CineVerse: Movie Finder")

st.subheader("Find Where to Watch")
movie_query = st.text_input("Enter a movie title:")

if st.button("Search Movie"):
  if movie_query:
    with st.spinner("Searching Watchmode for movie details..."):
      result = fetch_movie_from_watchmode(movie_query)

    if "error" in result:
      st.error(result["error"])
    else:
      try:
        database.save_movie_to_db(
            title=result["title"],
            year=result["year"],
            rating=result["rating"],
            poster_path=result["poster_path"],
            platforms=result["platforms"],
            query=movie_query,
            metadata=result,
        )
      except sqlite3.Error as error:
        st.error(f"Movie details loaded, but saving the search failed: {error}")
      else:
        st.success("Movie details and metadata saved.")

      col1, col2 = st.columns([1, 1])

      with col1:
        if result["poster_path"]:
          st.image(result["poster_path"], width=250, caption="Downloaded poster")
        elif result["poster_url"]:
          st.image(result["poster_url"], width=250, caption="Movie poster")
        else:
          st.info("No poster available.")

      with col2:
        st.markdown(f"### {result['title']}")
        st.write(f"**Release year:** {result['year']}")
        st.write(f"**User rating:** {result['user_rating'] or 'N/A'} / 10")
        st.write(f"**Critic score:** {result['critic_score'] or 'N/A'} / 100")
        st.write(f"**Runtime:** {result['runtime_minutes'] or 'N/A'} minutes")
        st.write(f"**Release date:** {result['release_date'] or 'N/A'}")
        st.write(f"**Genres:** {', '.join(result['genres']) or 'N/A'}")

      with st.expander("More Watchmode metadata"):
        if result["plot_overview"]:
          st.write(result["plot_overview"])

        st.subheader("Content ratings")
        st.json(result["content_ratings"])

        st.subheader("Cast and crew")
        if result["cast_crew"]:
          st.json(result["cast_crew"])
        else:
          st.info("No cast or crew data available.")

        st.subheader("Streaming availability")
        if result["sources"]:
          st.json(result["sources"])
        else:
          st.info("No streaming sources found.")

        st.subheader("Similar titles")
        st.write(result["similar_titles"] or "No similar titles listed.")

        if result["backdrop_url"]:
          st.image(result["backdrop_url"], caption="Backdrop")
        if result["trailer_url"]:
          st.video(result["trailer_url"])

        st.subheader("Complete Watchmode response")
        st.json(result["watchmode_metadata"])
  else:
    st.warning("Please type a movie name first.")
