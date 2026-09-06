import database

def main():
    # 1. Initialize the database table on startup
    database.init_db()
    
    while True:
        print("\n=== 🎬 MOVIE RECOMMENDATION APP ===")
        print("1. View All Movies")
        print("2. View Trending (Cold Start Top Movies)")
        print("3. Add a New Movie")
        print("4. Update Movie Rating")
        print("5. Delete a Movie")
        print("6. Exit")
        
        choice = input("\nChoose an option (1-6): ")
        
        if choice == '1':
            movies = database.get_all_movies()
            print("\n--- All Movies in Database ---")
            if not movies:
                print("No movies found!")
            for m in movies:
                print(f"ID: {m[0]} | Title: {m[1]} | Genre: {m[2]} | Rating: {m[3]}")
                
        elif choice == '2':
            print("\n--- Trending Movies (Cold Start) ---")
            top = database.get_top_movies(3)
            for m in top:
                print(f"🎬 {m[0]} ({m[1]}) - ⭐ {m[2]}")
                
        elif choice == '3':
            title = input("Enter movie title: ")
            genre = input("Enter genre: ")
            rating = float(input("Enter rating (e.g., 8.5): "))
            database.add_movie(title, genre, rating)
            print(f"✅ Successfully added '{title}'!")
            
        elif choice == '4':
            movies = database.get_all_movies()
            for m in movies:
                print(f"ID: {m[0]} | {m[1]} (Current Rating: {m[3]})")
            movie_id = int(input("Enter the ID of the movie to update: "))
            new_rating = float(input("Enter the new rating: "))
            database.update_movie_rating(movie_id, new_rating)
            print("🔄 Rating updated successfully!")
            
        elif choice == '5':
            movies = database.get_all_movies()
            for m in movies:
                print(f"ID: {m[0]} | {m[1]}")
            movie_id = int(input("Enter the ID of the movie to delete: "))
            database.delete_movie(movie_id)
            print("❌ Movie deleted successfully!")
            
        elif choice == '6':
            print("\nExiting app. Goodbye!")
            break
        else:
            print("⚠️ Invalid choice. Please pick between 1 and 6.")

if __name__ == "__main__":
    main()