import sqlite3

DB_NAME = "movies.db"


def init_db():
  """Initializes the SQLite database and creates the searches table if it doesn't exist."""
  conn = sqlite3.connect(DB_NAME)
  cursor = conn.cursor()
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            year INTEGER,
            rating REAL,
            poster_path TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
  conn.commit()
  conn.close()


def save_movie_to_db(title, year, rating, poster_path):
  """Saves a searched movie record into the SQL database."""
  conn = sqlite3.connect(DB_NAME)
  cursor = conn.cursor()
  cursor.execute(
      """
        INSERT INTO searches (title, year, rating, poster_path)
        VALUES (?, ?, ?, ?)
    """,
      (title, year, rating, poster_path),
  )
  conn.commit()
  conn.close()


def get_all_searches():
  """Retrieves all past movie searches from the database."""
  conn = sqlite3.connect(DB_NAME)
  cursor = conn.cursor()
  cursor.execute(
      "SELECT title, year, rating, poster_path, timestamp FROM searches ORDER BY"
      " id DESC"
  )
  rows = cursor.fetchall()
  conn.close()
  return rows
