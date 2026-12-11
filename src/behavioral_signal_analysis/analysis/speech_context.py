"""Link timestamped observable events to preceding speech without inferring causation."""


def preceding_speech(words: list[dict], onset_ms: int) -> dict | None:
    """Return the nearest preceding utterance or the audible portion of ongoing speech."""
    earlier = [word for word in words if word['end_ms'] <= onset_ms]
    if not earlier or onset_ms - earlier[-1]['end_ms'] > 15000:
        return None
    # Segment by punctuation or a substantial speech gap; retain only words before onset.
    start = len(earlier) - 1
    while start > 0:
        previous, current = earlier[start - 1], earlier[start]
        if (previous['text'].rstrip().endswith(('.', '?', '!')) or
                previous.get('speaker') != current.get('speaker') or
                current['start_ms'] - previous['end_ms'] > 800 or
                earlier[-1]['end_ms'] - previous['start_ms'] > 20000):
            break
        start -= 1
    selected = earlier[start:]
    text = ''.join(word['text'] for word in selected).strip()
    end = selected[-1]['end_ms']
    speaker = selected[-1].get('speaker')
    label = 'Preceding question' if text.endswith('?') else 'Preceding speech'
    return {'label': f'{label} ({speaker})' if speaker else label,
            'start_ms': selected[0]['start_ms'], 'end_ms': end, 'text': text,
            'gap_seconds': (onset_ms - end) / 1000}
