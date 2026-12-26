"""Generate a small, deterministic, entirely synthetic ChatGPT ZIP in memory."""

from datetime import datetime
from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile

from .coverage import LOCAL_TIME


def demo_export() -> BytesIO:
    # Designed to exercise empty months, recurring chats and non-text turns.
    counts = (
        2, 0, 3, 7, 6, 9, 4, 3, 8, 10, 7, 13,
        8, 5, 11, 9, 14, 17, 8, 6, 0, 15, 13, 19,
        12, 9, 17, 18, 21, 15, 7, 11, 16, 22, 24, 14,
    )
    chats = {}
    for index, count in enumerate(counts):
        for i in range(count):
            when = datetime(2024 + index // 12, index % 12 + 1, i + 1, 11, tzinfo=LOCAL_TIME)
            key = "recurring" if i == 0 else f"demo-{index}-{i // 4}"
            mapping = chats.setdefault(key, {})
            parts = [{"content_type": "image_asset_pointer"}] if i % 7 == 4 else ["模拟提问"]
            mapping[str(len(mapping))] = {"message": {
                "author": {"role": "user"}, "create_time": when.timestamp(),
                "content": {"content_type": "multimodal_text", "parts": parts},
            }}
    chats["recurring"]["undated"] = {"message": {"author": {"role": "user"}}}
    data = [{"id": key, "mapping": nodes} for key, nodes in chats.items()]
    archive = BytesIO()
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as output:
        output.writestr("conversations.json", json.dumps(data))
    archive.seek(0)
    return archive
