def execute(name, value):
    if name == "uppercase":
        return value.upper()
    raise ValueError("Unknown tool: " + name)
