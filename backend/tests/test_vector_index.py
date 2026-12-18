import hashlib

import numpy as np
import pytest

from backend.app.database.store import Database
from backend.app.rag.vector_index import VerifiedVectorIndex


class TinyEmbedder:
    def __init__(self):
        self.encoded_batches = []

    def get_sentence_embedding_dimension(self):
        return 32

    def encode(self, texts, **kwargs):
        self.encoded_batches.append(len(texts))
        output = np.zeros((len(texts), 32), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in text.lower().split():
                index = int.from_bytes(hashlib.sha256(word.encode()).digest()[:2], "big") % 32
                output[row, index] += 1
            norm = np.linalg.norm(output[row])
            if norm:
                output[row] /= norm
        return output


@pytest.fixture
def indexed_db(tmp_path):
    database = Database(tmp_path / "civicfin.sqlite3")
    with database.connect() as db:
        db.execute("INSERT INTO users(id,email,password_hash,created_at) VALUES(1,'one@example.in','x','now')")
        db.execute("INSERT INTO users(id,email,password_hash,created_at) VALUES(2,'two@example.in','x','now')")
        for doc_id, owner, status, expiry in (("doc-one",1,"verified",None),("doc-two",2,"verified",None),("doc-old",1,"verified","2020-01-01T00:00:00+00:00"),("doc-quarantine",1,"quarantined",None)):
            db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?)", (doc_id,owner,f"{doc_id}.pdf", "a"*64, 1, status, "/unused", "now", expiry))
            db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", (f"{doc_id}:0",doc_id,0,f"scheme eligibility evidence for {doc_id}",1,1,"[1]", "verified" if status == "verified" else status))
    return database


def test_faiss_index_is_persistent_verified_and_user_isolated(indexed_db, tmp_path):
    index = VerifiedVectorIndex(indexed_db, tmp_path / "indexes", "test-embedder", model=TinyEmbedder())
    assert index.rebuild(1) == 1
    results = index.search(1, "eligibility", limit=5)
    assert [item["document_id"] for item in results] == ["doc-one"]
    other_user = index.search(2, "eligibility", limit=5)
    assert [item["document_id"] for item in other_user] == ["doc-two"]
    reloaded = VerifiedVectorIndex(indexed_db, tmp_path / "indexes", "test-embedder", model=TinyEmbedder())
    assert reloaded.search(1, "eligibility")[0]["id"] == "doc-one:0"


def test_corrupt_persistent_index_is_rebuilt(indexed_db, tmp_path):
    index = VerifiedVectorIndex(indexed_db, tmp_path / "indexes", "test-embedder", model=TinyEmbedder())
    index.rebuild(1)
    index._path(1).write_bytes(b"corrupt")
    assert index.search(1, "eligibility")[0]["document_id"] == "doc-one"


def test_semantic_search_deduplicates_retrieved_passage_text(indexed_db, tmp_path):
    with indexed_db.connect() as db:
        db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at) VALUES(?,?,?,?,?,?,?,?)", ("duplicate", 1, "duplicate.pdf", "c"*64, 1, "verified", "/unused", "now"))
        db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", ("duplicate:0", "duplicate", 0, "scheme eligibility evidence for doc-one", 1, 1, "[1]", "verified"))

    index = VerifiedVectorIndex(indexed_db, tmp_path / "indexes", "test-embedder", model=TinyEmbedder())
    results = index.search(1, "eligibility", limit=5)
    assert len(results) == 1
    assert results[0]["text"] == "scheme eligibility evidence for doc-one"


def test_incremental_index_only_embeds_new_verified_chunks(indexed_db, tmp_path):
    model = TinyEmbedder()
    index = VerifiedVectorIndex(indexed_db, tmp_path / "indexes", "test-embedder", model=model)
    assert index.index_user(1) == 1
    with indexed_db.connect() as db:
        db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at) VALUES(?,?,?,?,?,?,?,?)", ("doc-new", 1, "new.pdf", "b"*64, 1, "verified", "/unused", "now"))
        db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", ("doc-new:0", "doc-new", 0, "new subsidy policy", 1, 1, "[1]", "verified"))
    assert index.index_user(1) == 2
    assert model.encoded_batches == [1, 1]
    assert len(index.search(1, "subsidy", limit=5)) == 2


def test_embedding_output_is_validated(indexed_db, tmp_path):
    class InvalidEmbedder(TinyEmbedder):
        def encode(self, texts, **kwargs):
            return np.full((len(texts), 32), np.nan, dtype=np.float32)

    index = VerifiedVectorIndex(indexed_db, tmp_path / "indexes", "invalid", model=InvalidEmbedder())
    with pytest.raises(Exception, match="invalid vectors"):
        index.rebuild(1)
