import os

# テストはモデル不要の埋め込みで回す（ruri-v3 のダウンロードを待たない）
os.environ.setdefault("MUMEI_EMBEDDER", "char")
