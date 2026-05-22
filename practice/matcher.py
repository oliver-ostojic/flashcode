def normalize(text: str) -> str:
    text = text.replace("\t", "    ")
    lines = [line.rstrip() for line in text.split("\n")]

    collapsed: list[str] = []
    prev_blank = False
    for line in lines:
        is_blank = line == ""
        if is_blank and prev_blank:
            continue
        collapsed.append(line)
        prev_blank = is_blank

    while collapsed and collapsed[0] == "":
        collapsed.pop(0)
    while collapsed and collapsed[-1] == "":
        collapsed.pop()

    return "\n".join(collapsed)


def is_correct(user_answer: str, stored_answer: str) -> bool:
    return normalize(user_answer).lower() == normalize(stored_answer).lower()
