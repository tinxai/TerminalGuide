"""Interactive request path for the architecture demonstration."""


def submit_question(text):
    return {"question": text.strip(), "request_id": "demo-001"}


def api_gateway(request, orchestrator):
    result = orchestrator(request["question"])
    return {"request_id": request["request_id"], "result": result}


def orchestrate(question, retriever, generator):
    context = retriever(question)
    return generator(question, context)


def generate_summary(question, context, model):
    """Produce a visible response from retrieved context and a loaded model."""
    return {"answer": " | ".join(context),
            "question": question, "model": model["model_id"]}


def present_response(response):
    return response["result"]["answer"]
