from tools import execute


def run(requests):
    results = []
    for request in requests:
        result = execute(request["tool"], request["input"])
        results.append(result)
    return results
