from tasks import add_task, complete_task, display_tasks


def main():
    tasks = []

    add_task(tasks, "Install PageGuide")
    add_task(tasks, "Understand this code")

    complete_task(tasks, 0)
    display_tasks(tasks)


if __name__ == "__main__":
    main()
