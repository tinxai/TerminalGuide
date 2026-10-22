"""A tiny SQLite repository, kept in memory for this demo."""
import sqlite3


connection = sqlite3.connect(":memory:")
connection.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT)")


def insert_task(title):
    with connection:
        cursor = connection.execute("INSERT INTO tasks (title) VALUES (?)", (title,))
    return {"id": cursor.lastrowid, "title": title}
