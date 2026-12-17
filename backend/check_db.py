"""Run the same safe, data-preserving SQLite migration used at API startup."""

from database import init_db


if __name__ == "__main__":
    init_db()
    print("Base de dados verificada e atualizada.")
