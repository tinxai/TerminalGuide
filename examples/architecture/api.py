"""A small request handler; run with python3 examples/architecture/api.py."""
from service import create_task


def handle_request(payload):
    return {"status": 201, "task": create_task(payload["title"])}


if __name__ == "__main__":
    print(handle_request({"title": "Try the interactive diagram"}))
