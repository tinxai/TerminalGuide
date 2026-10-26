"""Dataset and model preparation for the architecture demonstration."""


def build_instruction_dataset(documents):
    return [{"prompt": "Summarize", "answer": item["text"]}
            for item in documents]


def train_model(dataset):
    """Represent a deterministic training result without doing expensive work."""
    return {"model_id": "summary-v1", "examples": len(dataset)}


class ModelRegistry:
    def __init__(self):
        self.models = {}

    def register(self, model):
        self.models[model["model_id"]] = model
        return model["model_id"]

    def load(self, model_id):
        return self.models[model_id]
