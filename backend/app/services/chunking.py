from dataclasses import dataclass
from hashlib import sha256


@dataclass(frozen=True)
class ChunkPart:
    chunk_index: int
    content: str
    start_offset: int
    end_offset: int
    content_sha256: str


def chunk_text(content: str, chunk_size: int = 1000, overlap: int = 200) -> list[ChunkPart]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0:
        raise ValueError("overlap cannot be negative")
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    if not content:
        return []

    chunks: list[ChunkPart] = []
    start = 0
    index = 0
    step = chunk_size - overlap

    while start < len(content):
        end = min(start + chunk_size, len(content))
        chunk_content = content[start:end]
        chunks.append(
            ChunkPart(
                chunk_index=index,
                content=chunk_content,
                start_offset=start,
                end_offset=end,
                content_sha256=sha256(chunk_content.encode("utf-8")).hexdigest(),
            )
        )
        if end == len(content):
            break
        start += step
        index += 1

    return chunks
