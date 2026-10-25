"""Retrieval components used by the serving path."""


class VectorIndex:
    def __init__(self):
        self.chunks = []

    def index(self, documents):
        self.chunks = [item["text"] for item in documents]
        return len(self.chunks)

    def search(self, question, limit=3):
        return self.chunks[:limit]


def retrieve_context(index, question):
    """Ask the vector index for a small context window."""
    return index.search(question, limit=3)
