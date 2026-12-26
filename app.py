"""ep21: YatraDesk as a web service (FastAPI), with a mock model, so it can be load tested for $0.

    POST /book     the booking path: one model call + the fake flight search
    POST /ask      the policy desk (RAG): a search, then one model call
    POST /ingest   the write path: a new policy document to chunk, embed and index
    GET  /health   liveness, plus every pool's numbers

YATRA_MODE=naive      one shared model pool with an unlimited queue. Ingestion runs inside the request and
                      uses the same pool as the questions
YATRA_MODE=protected  bulkheads (booking, ask), bounded queues that shed load with 429 + Retry-After, a
                      timeout on the RAG search, and CQRS: /ingest only queues the document (202), a worker
                      with its own small pool indexes it, and /ask reads the index the worker writes

    uvicorn app:app --port 8830"""
import asyncio
import os
import signal
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import tools
from bulkhead import Bulkhead, MockEmbedder, MockLLM, MockRetriever, Overloaded, Unbounded

MODEL_SLOTS = 64          # the model provider serves at most 64 calls at once (~320 a second at 0.2 s each)


class Question(BaseModel):
    text: str
    traveller_id: str = "TR-01"


class Document(BaseModel):
    name: str
    text: str


class Desk:
    """Everything one app instance holds: the pools, the mocks, and the read model (the index)."""

    def __init__(self, mode):
        self.mode = mode
        self.llm = MockLLM(latency=float(os.environ.get("YATRA_MOCK_LATENCY", "0.2")))
        self.retriever = MockRetriever()
        self.embedder = MockEmbedder()
        self.search_timeout = 2.0
        self.index = {}                       # the read model: document name -> chunks
        self.indexed = 0
        if mode == "naive":
            shared = Unbounded("model", MODEL_SLOTS)
            self.pools = {"book": shared, "ask": shared, "ingest": shared}
        else:
            self.pools = {"book": Bulkhead("book", 24, queue=24, max_wait=0.5),
                          "ask": Bulkhead("ask", 32, queue=32, max_wait=0.5),
                          "ingest": Bulkhead("ingest", 4, queue=16, max_wait=30.0)}
        self.inbox = asyncio.Queue(maxsize=500)   # CQRS: the write path's own bounded queue
        self.workers = []

    async def index_document(self, document):
        chunks = [document.text[start:start + 400] for start in range(0, len(document.text), 400)]
        for chunk in chunks:
            async with self.pools["ingest"]:
                await self.embedder.embed(chunk)
        self.index[document.name] = chunks
        self.indexed += 1

    async def ingest_worker(self):
        while True:
            document = await self.inbox.get()
            try:
                await self.index_document(document)
            finally:
                self.inbox.task_done()


def chain_sigterm(callbacks):
    """Run our callbacks first, then the handler that was there (uvicorn's, which starts its shutdown).
    Signal handlers can only be set from the main thread, and a test client runs the app in another one."""
    if threading.current_thread() is not threading.main_thread():
        return
    previous = signal.getsignal(signal.SIGTERM)

    def handler(signum, frame):
        for callback in callbacks:
            callback()
        if callable(previous):
            previous(signum, frame)
    signal.signal(signal.SIGTERM, handler)


def shed(error):
    return JSONResponse({"error": "busy", "detail": str(error)}, status_code=429,
                        headers={"Retry-After": str(error.retry_after)})


def create_app(mode=None, on_shutdown=(), on_sigterm=()):
    """ep22: on_shutdown runs when the server has stopped, on_sigterm runs the moment SIGTERM arrives.
    The difference matters: uvicorn sends the lifespan shutdown only AFTER in-flight requests finish (or its
    graceful timeout runs out), so a drain hooked there comes too late to drain anything."""
    desk = Desk(mode or os.environ.get("YATRA_MODE", "protected"))

    @asynccontextmanager
    async def lifespan(app):
        if on_sigterm:
            chain_sigterm(on_sigterm)
        if desk.mode == "protected":
            desk.workers = [asyncio.create_task(desk.ingest_worker()) for _ in range(4)]
        yield
        for worker in desk.workers:
            worker.cancel()
        for callback in on_shutdown:
            callback()

    app = FastAPI(title="YatraDesk", lifespan=lifespan)
    app.state.desk = desk

    @app.get("/health")
    async def health():
        pools = {name: pool.stats() for name, pool in desk.pools.items()}
        return {"ok": True, "mode": desk.mode, "pools": pools, "inbox": desk.inbox.qsize(),
                "indexed": desk.indexed, "model_calls": desk.llm.calls}

    @app.post("/book")
    async def book(question: Question):
        try:
            async with desk.pools["book"]:
                answer = await desk.llm.complete(question.text)
        except Overloaded as error:
            return shed(error)
        found = tools.search_flights("DEL", "BOM", "2027-02-10")
        return {"answer": answer, "flights": found["count"]}

    @app.post("/ask")
    async def ask(question: Question):
        try:
            async with desk.pools["ask"]:
                if desk.mode == "protected":
                    sections = await asyncio.wait_for(desk.retriever.search(question.text), desk.search_timeout)
                else:
                    sections = await desk.retriever.search(question.text)
                answer = await desk.llm.complete(question.text + " " + sections[0])
        except Overloaded as error:
            return shed(error)
        except TimeoutError:
            return JSONResponse({"error": "policy search is down, booking still works"}, status_code=503)
        return {"answer": answer, "sources": sections}

    @app.post("/ingest")
    async def ingest(document: Document):
        if desk.mode == "naive":
            await desk.index_document(document)          # the write runs inside the request
            return {"indexed": document.name}
        try:
            desk.inbox.put_nowait(document)               # CQRS: accept the command, do it later
        except asyncio.QueueFull:
            return JSONResponse({"error": "ingest queue full"}, status_code=429, headers={"Retry-After": "5"})
        return JSONResponse({"queued": document.name, "position": desk.inbox.qsize()}, status_code=202)

    @app.post("/faults/rag")
    async def rag_fault(down: bool = True):
        desk.retriever.down = down
        return {"rag_down": down, "at": time.time()}

    return app


app = create_app()
