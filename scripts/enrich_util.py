def e(kana, meaning, explain, ja, zh, word=None):
    item = {
        "kana": kana,
        "meaning": meaning,
        "explain": explain,
        "sourceJa": ja,
        "sourceZh": zh,
    }
    if word:
        item["word"] = word
    return item
