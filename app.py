import sqlite3

import streamlit as st

from api import fetch_movie_from_watchmode, fetch_movie_news
import database

st.set_page_config(page_title="CineVerse Hub", page_icon="🎬", layout="centered")
database.init_db()

st.title("🎬 CineVerse: Movie Finder & News Hub")

tab1, tab2 = st.tabs(["🔍 Search & Streaming", "📰 Latest Movie News"])

with tab1:
  st.subheader("Find Where to Watch")
  movie_query = st.text_input("Enter a movie title:")

  if st.button("Search Movie"):
    if movie_query:
      with st.spinner("Searching database and fetching poster..."):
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
          )
        except sqlite3.Error as error:
          st.error(f"Movie details loaded, but saving the search failed: {error}")
        else:
          st.success("Movie details and metadata saved.")

        col1, col2 = st.columns([1, 1])

        with col1:
          if result["poster_path"]:
            st.image(
                result["poster_path"],
                width=250,
                caption="Downloaded Locally",
            )
          else:
            st.info("No poster available.")

        with col2:
          st.markdown(f"### {result['title']}")
          st.write(f"**Release Year:** {result['year']}")
          st.write(f"**User Rating:** {result['rating']} / 10")

          st.write("**Available Subscription Streaming:**")
          if result["platforms"]:
            for platform in result["platforms"]:
              st.write(f"- {platform}")
          else:
            st.info("No streaming subscription info found.")
    else:
      st.warning("Please type a movie name first.")

with tab2:
  st.subheader("Fresh Film & Cinema Updates")

  with st.spinner("Fetching latest news..."):
    news_items = fetch_movie_news()

  if not news_items:
    st.info("Could not load news feeds right now. Check back shortly!")
  else:
    for item in news_items:
      st.markdown(f"- [{item['title']}]({item['url']}) *({item['source']})*")
      st.divider()
