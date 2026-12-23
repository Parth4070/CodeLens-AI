from dataclasses import dataclass


@dataclass
class TextPiece:
    text: str
    start_line: int
    end_line: int


def split_by_lines(
    text: str,
    start_line: int = 1,
    max_chars: int = 1500,
    overlap_lines: int = 3,
) -> list[TextPiece]:
    """
    Split text into pieces of at most ~max_chars, cutting only on line
    boundaries and repeating `overlap_lines` lines between pieces so
    context isn't lost at the cut. Line numbers are tracked so every piece
    can still be cited precisely.

    A single line longer than max_chars (minified code) is hard-wrapped.
    """
    lines = text.splitlines()
    if not lines:
        return []

    if len(text) <= max_chars:
        return [TextPiece(text, start_line, start_line + len(lines) - 1)]

    pieces: list[TextPiece] = []
    i = 0
    while i < len(lines):
        size = 0
        j = i
        while j < len(lines):
            line_len = len(lines[j]) + 1
            if size + line_len > max_chars and j > i:
                break
            size += line_len
            j += 1

        chunk_lines = lines[i:j]
        chunk_text = "\n".join(chunk_lines)
        if len(chunk_text) > max_chars:
            # One over-long line: hard-wrap it into several pieces.
            for k in range(0, len(chunk_text), max_chars):
                pieces.append(TextPiece(
                    chunk_text[k:k + max_chars],
                    start_line + i,
                    start_line + j - 1,
                ))
        else:
            pieces.append(TextPiece(chunk_text, start_line + i, start_line + j - 1))

        if j >= len(lines):
            break
        # Step forward, keeping some overlap, but always make progress.
        i = max(j - overlap_lines, i + 1)

    return pieces
