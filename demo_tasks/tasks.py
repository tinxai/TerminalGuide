"""Simple operations on an in-memory task list."""


def add_task(tasks, title):
    if not title.strip():
        raise ValueError("A task needs a title.")

    tasks.append({"title": title.strip(), "done": False})


def complete_task(tasks, index):
    tasks[index]["done"] = True


def display_tasks(tasks):
    for number, task in enumerate(tasks, start=1):
        marker = "x" if task["done"] else " "
        print(f"[{marker}] {number}. {task['title']}")
