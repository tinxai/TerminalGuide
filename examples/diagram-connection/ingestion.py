"""Document ingestion side of the proof-of-concept architecture."""


def collect_documents(source):
    """Collect raw documents from an explicitly configured source."""
    return [{"source": source, "body": "example document"}]


class RawDocumentStore:
    def __init__(self):
        self.documents = []

    def save(self, documents):
        self.documents.extend(documents)
        return len(documents)


def transform_documents(documents):
    """Normalize raw documents into the pipeline's shared record shape."""
    return [{"text": item["body"].strip(), "source": item["source"]}
            for item in documents]


class ProcessedDocumentStore:
    def __init__(self):
        self.documents = []

    def replace(self, documents):
        self.documents = list(documents)
        return self.documents


def quality_filter(documents):
    """Keep records with enough non-whitespace content for training."""
    return [item for item in documents if len(item["text"].strip()) >= 8]
