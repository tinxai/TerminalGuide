from runner import run


def main():
    requests = [{"tool": "uppercase", "input": "hello"}]
    results = run(requests)
    print(results)


if __name__ == "__main__":
    main()
