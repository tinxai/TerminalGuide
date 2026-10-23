"""Validate the request before storing a task."""
from db import insert_task


def create_task(title):
    title = title.strip()
    if not title:
        raise ValueError("A task needs a title")
    return insert_task(title)
