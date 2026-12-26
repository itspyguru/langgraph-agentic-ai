# ep28: deploying the capstone to Cloud Run (steps only)

Nothing here has been run. The course builds and proves the capstone locally with
`docker compose --profile capstone up -d --build`; these are the steps for a viewer who wants it on Google Cloud.
They create billable resources (Cloud SQL and Memorystore cost money even when idle). Placeholders are in capitals.

## What maps to what

| local (compose.yaml) | on Google Cloud |
|---|---|
| `yatradesk-api:ep28` image | Artifact Registry, `REGION-docker.pkg.dev/PROJECT/yatradesk/api:ep28` |
| `desk` service (uvicorn desk_app:app) | a Cloud Run service, port 8000 |
| `postgres` (pgvector/pgvector:pg17) | Cloud SQL for PostgreSQL 17, with the `vector` extension |
| `redis` (redis:8.6.10-alpine) | Memorystore for Redis (Basic tier is enough for a demo), reached over the VPC |
| `.env` (OPENROUTER_API_KEY, LANGFUSE_*) | Secret Manager, mounted as environment variables |
| `127.0.0.1` port bindings | Cloud Run ingress (`all`, or `internal-and-cloud-load-balancing` behind a load balancer) |

## Steps

```bash
PROJECT=YOUR_PROJECT REGION=asia-south1
gcloud config set project $PROJECT
gcloud services enable run.googleapis.com artifactregistry.googleapis.com sqladmin.googleapis.com \
    redis.googleapis.com secretmanager.googleapis.com

# 1. the image (the same Dockerfile; Cloud Run wants linux/amd64)
gcloud artifacts repositories create yatradesk --repository-format=docker --location=$REGION
gcloud auth configure-docker $REGION-docker.pkg.dev
docker build --platform linux/amd64 -t $REGION-docker.pkg.dev/$PROJECT/yatradesk/api:ep28 .
docker push $REGION-docker.pkg.dev/$PROJECT/yatradesk/api:ep28

# 2. secrets (typed in, never in a file you commit)
printf '%s' "$OPENROUTER_API_KEY" | gcloud secrets create openrouter-key --data-file=-
printf '%s' "$LANGFUSE_PUBLIC_KEY" | gcloud secrets create langfuse-public --data-file=-
printf '%s' "$LANGFUSE_SECRET_KEY" | gcloud secrets create langfuse-secret --data-file=-

# 3. Postgres: Cloud SQL, then `CREATE EXTENSION vector;` once (ep22's schema is created by the app at start)
gcloud sql instances create yatradesk-pg --database-version=POSTGRES_17 --tier=db-f1-micro --region=$REGION
gcloud sql databases create yatradesk --instance=yatradesk-pg
gcloud sql users create yatra --instance=yatradesk-pg --password=CHOOSE_ONE
printf '%s' "postgresql://yatra:CHOOSE_ONE@/yatradesk?host=/cloudsql/$PROJECT:$REGION:yatradesk-pg" | \
    gcloud secrets create database-url --data-file=-

# 4. Redis: Memorystore lives on a VPC, so Cloud Run needs Direct VPC egress to reach it
gcloud redis instances create yatradesk-redis --size=1 --region=$REGION --redis-version=redis_7_2
REDIS_HOST=$(gcloud redis instances describe yatradesk-redis --region=$REGION --format='value(host)')

# 5. the service
gcloud run deploy yatradesk-desk \
    --image $REGION-docker.pkg.dev/$PROJECT/yatradesk/api:ep28 --region $REGION \
    --command uvicorn --args desk_app:app,--host,0.0.0.0,--port,8000,--timeout-graceful-shutdown,20 \
    --port 8000 --cpu 2 --memory 768Mi --concurrency 80 --min-instances 1 --max-instances 4 \
    --add-cloudsql-instances $PROJECT:$REGION:yatradesk-pg \
    --network default --subnet default --vpc-egress private-ranges-only \
    --set-env-vars REDIS_URL=redis://$REDIS_HOST:6379/0,YATRA_MODE=protected,YATRA_MOCK=0,YATRA_STOP_AT=2.50,LANGFUSE_HOST=https://cloud.langfuse.com \
    --set-secrets OPENROUTER_API_KEY=openrouter-key:latest,LANGFUSE_PUBLIC_KEY=langfuse-public:latest,LANGFUSE_SECRET_KEY=langfuse-secret:latest,DATABASE_URL=database-url:latest \
    --no-allow-unauthenticated

# 6. try it (an identity token, because the service is not public)
URL=$(gcloud run services describe yatradesk-desk --region $REGION --format='value(status.url)')
curl -H "Authorization: Bearer $(gcloud auth print-identity-token)" -H 'content-type: application/json' \
    -d '{"text": "What is the TDAC?", "user": "U-0001"}' $URL/desk/ask

# 7. tear it all down when the demo is over
gcloud run services delete yatradesk-desk --region $REGION
gcloud redis instances delete yatradesk-redis --region $REGION
gcloud sql instances delete yatradesk-pg
```

## What changes on Cloud Run (and what does not)

- **The canary is shared, the metrics are not.** The flag, the per-version counters and the answer cache live in
  Redis, so every instance agrees on who is on the canary and the watcher sees all traffic. `/desk/metrics` is
  per instance (in memory); with more than one instance, read latency and cost from Langfuse or Cloud Monitoring.
- **The bulkhead is per instance.** 32 slots and a queue of 64 per instance; `--concurrency 80` keeps Cloud Run from
  sending more than one instance can hold, and `--max-instances` caps the bill. A 429 from our bulkhead and a 429
  from Cloud Run (no instance free) look the same to a client: both carry Retry-After.
- **SIGTERM.** Cloud Run gives 10 s after SIGTERM by default; ep22's graceful shutdown waits up to 20 s, so either
  lower `--timeout-graceful-shutdown` or keep requests short.
- **Langfuse Cloud** works the same as locally: with the three keys set, every `/desk/ask` is a trace and
  `/desk/feedback` a score. Without them, spans are only counted.
- **The read-only filesystem** carries over: the image writes nothing outside `/tmp`.
