# ep22: YatraDesk's API image (ep28 adds the capstone's files; the same image runs either app). Our own, MIT like the rest of the repo: no LangSmith Agent Server, no licence key.
# Two stages: the first has pip and builds a virtualenv, the second copies only that venv and our code.

FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements-app.txt .
RUN /opt/venv/bin/pip install -r requirements-app.txt

FROM python:3.12-slim
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 YATRA_MODE=protected PORT=8000
# a user with no password, no shell and no home of its own: the app never runs as root
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin yatra
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=root:root app.py bulkhead.py service.py booking_flow.py trip_graph.py ledger.py memory.py tools.py \
     llm.py budget.py agent_plain.py ./
# ep28: the capstone's layers (`uvicorn desk_app:app`): guard, cache, flag + canary, gateway, traces
COPY --chown=root:root desk_app.py guardrails.py kb.py llm_cache.py docs_parse.py llm_evals.py prompts.py release.py \
     observability.py gateway.py ./
COPY --chown=root:root data/seed.json data/answer_golden.json data/
COPY --chown=root:root data/policies data/policies
# the page the desk serves at / (HTML, CSS, JS, two font files)
COPY --chown=root:root static static
USER yatra
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["sh", "-c", "exec uvicorn service:app --host 0.0.0.0 --port ${PORT} --timeout-graceful-shutdown 20"]
