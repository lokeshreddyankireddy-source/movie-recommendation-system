import sqlite3

def get_connection():
    """Helper function to connect to the database"""
    return sqlite3.connect("movies.db")

def init_db():
    """CREATE TABLE if it doesn't exist"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            genre TEXT,
            rating REAL
        )
    """)
    conn.commit()
    conn.close()

def add_movie(title, genre, rating):
    """CREATE: Insert a new movie into the database"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO movies (title, genre, rating) VALUES (?, ?, ?)", (title, genre, rating))
    conn.commit()
    conn.close()

def get_all_movies():
    """READ: Fetch all movies"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, genre, rating FROM movies")
    movies = cursor.fetchall()
    conn.close()
    return movies

def get_top_movies(limit=3):
    """READ: Cold start trending fallback (ORDER BY rating DESC LIMIT)"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT title, genre, rating FROM movies ORDER BY rating DESC LIMIT ?", (limit,))
    movies = cursor.fetchall()
    conn.close()
    return movies

def update_movie_rating(movie_id, new_rating):
    """UPDATE: Change a movie's rating by ID"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE movies SET rating = ? WHERE id = ?", (new_rating, movie_id))
    conn.commit()
    conn.close()

def delete_movie(movie_id):
    """DELETE: Remove a movie by ID"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM movies WHERE id = ?", (movie_id,))
    conn.commit()
    conn.close()