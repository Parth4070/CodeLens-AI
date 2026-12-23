import hashlib
import uuid


def generate_chunk_id(
    repo_id: str,
    file_path: str,
    chunk_type: str,
    class_name: str = "",
    function_name: str = "",
    start_line: int | None = None,
    part: int = 0,
) -> str:
    """
    Deterministic UUID for a chunk, used as the Qdrant point id.

    repo_id keeps identical file paths in different repos apart; start_line
    and part keep same-named symbols (property getter/setter, redefinitions)
    and split pieces of one symbol from overwriting each other.
    """
    raw_id = "|".join([
        repo_id,
        file_path,
        chunk_type,
        class_name or "",
        function_name or "",
        str(start_line or ""),
        str(part),
    ])

    hash_value = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()

    return str(uuid.UUID(hash_value[:32]))
